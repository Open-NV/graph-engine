"""Offline workspace creation and explicit upgrades for the Nautobot data pack."""

import csv
import os
import re
import shutil
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

import yaml
from packaging.utils import canonicalize_name
from packaging.version import Version

from . import __version__
from .compiler import compile_model
from .module_lock import cache_root, locked_loader, resolve_modules
from .project import Loader, structural, version
from .project_files import Document, ProjectError, Reader, Root
from .schemas import SECTIONS, validator
from .suite_runner import run_suite
from .validation import StrictLoader

PACK = "opennv-nautobot-models"
PREFIX = "opennv_nautobot_models/"
PROJECT = "project.yaml"
LOCK = "model-lock.yaml"


def fail(code, message):
    raise ProjectError(code, message, PROJECT)


def installed():
    try:
        package = metadata.distribution(PACK)
        root = Root(
            Path(package.locate_file("")).resolve(strict=True),
            allowed=frozenset(str(entry) for entry in package.files or []),
        )
        return root, Version(package.version)
    except metadata.PackageNotFoundError:
        fail("DISTRIBUTION_MISSING", "Install opennv-nautobot-models with pip first")
    except (OSError, TypeError, ValueError, KeyError, csv.Error, RuntimeError):
        fail("DISTRIBUTION_METADATA_INVALID", "Cannot read the installed Nautobot pack")


def stock(entry):
    return canonicalize_name(entry.get("distribution", "")) == PACK


def populate(directory, example):
    root, target = installed()
    reader = Reader()
    origin = Document({}, PROJECT, {(): (1, 1)})
    template = PREFIX + ("example/project.yaml" if example else "standard.yaml")
    doc = reader.document(root, template, origin, ())
    structural(doc, validator("GraphProject"))
    modules = doc.data["modules"]
    local = [m for m in modules if not stock(m)]
    expected = [{"id": "company", "path": "company/module.yaml"}] if example else []
    if local != expected or len(modules) <= len(local) or doc.data.get("lockfile") != LOCK:
        fail("PACK_TEMPLATE", "Unexpected module selection or lock path")
    if any(m["version"] != f"=={target}" for m in modules if stock(m)):
        fail("PACK_TEMPLATE", "Project pins do not match the installed pack")
    (directory / PROJECT).write_bytes(reader.read(root, template, origin, ()))
    (directory / "modules").mkdir()
    (directory / ".gitignore").write_text(".graph-engine/\n.env\n", encoding="utf8")
    if example:
        # A RECORD is untrusted. Only materialize simple data files under these two roots.
        prefix = PREFIX + "example/"
        for name in sorted(root.allowed):
            if name.startswith(prefix):
                relative = name[len(prefix) :]
                if re.fullmatch(
                    r"(?:company/(?:queries/)?|tests/)[a-z0-9_]+\.(?:yaml|graphql|json)", relative
                ):
                    data = reader.read(root, name, origin, ())
                    destination = directory / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with destination.open("xb") as stream:
                        stream.write(data)
    return target


def validate(path, cache):
    proposal = path.parent / LOCK
    resolve_modules(path, cache, proposal)
    compiled = compile_model(path, locked=True, cache=cache)
    suites = Loader(path).document.data.get("testing", {}).get("suites", [])
    ran = []
    for suite in suites:
        doc = Reader().document(Root(path.parent), suite, Document({}, PROJECT, {(): (1, 1)}), ())
        if not any("offline" in case["profiles"] for case in doc.data["cases"]):
            continue
        ran.append(suite)
        report = run_suite(path, suite, locked=True, cache=cache)
        if not report["valid"] or report["model_content_digest"] != compiled.content_digest:
            fail("PACK_TEST_FAILED", "Offline suite failed: " + suite)
    return {
        "definitions": compiled.report()["definitions"],
        "offline_suites": ran,
        "content_digest": compiled.content_digest,
        "release_ready": False,
    }


def initialize(output, example=False):
    directory = output.absolute()
    directory.mkdir(mode=0o700)
    try:
        directory = directory.resolve(strict=True)
        target = populate(directory, example)
        report = validate(directory / PROJECT, directory / ".graph-engine/cache")
    except BaseException:
        shutil.rmtree(directory)
        raise
    return {
        "valid": True,
        "phase": "init",
        "project": str(directory / PROJECT),
        "version": str(target),
        **report,
    }


def repin(raw, data, version):
    """Replace only the pin scalar spans. Preserve authored comments and formatting."""
    text = raw.decode("utf8")
    tree = yaml.compose(text, Loader=StrictLoader)
    entries = next(node.value for key, node in tree.value if key.value == "modules")
    edits = []
    for module, node in zip(data["modules"], entries, strict=True):
        if not stock(module):
            continue
        pin = next(v for k, v in node.value if k.value == "version")
        if pin.style in (">", "|"):
            fail("PACK_LAYOUT", "Use single-line exact version pins")
        edits.append((pin.start_mark.index, pin.end_mark.index))
    if not edits:
        fail("PACK_NOT_SELECTED", "No Nautobot distribution modules selected")
    for start, end in reversed(edits):
        text = text[:start] + f'"=={version}"' + text[end:]
    return text.encode()


def differences(before, after):
    result = {}
    for section in SECTIONS:
        a, b = before[section], after[section]
        result[section] = {
            "added": sorted(b.keys() - a.keys()),
            "removed": sorted(a.keys() - b.keys()),
            "changed": sorted(k for k in a.keys() & b.keys() if a[k] != b[k]),
        }
    return result


def verify_compatible(old, new):
    for section in ("nodes", "relationships"):
        for key, definition in old[section].items():
            replacement = new[section].get(key, {})
            fields = (
                ("identity", "labels") if section == "nodes" else ("identity", "from", "to", "type")
            )
            if any(definition[k] != replacement.get(k) for k in fields):
                fail("PACK_MIGRATION_REQUIRED", f"Removed or incompatible definition: {key}")
            for name, prop in definition["properties"].items():
                if replacement["properties"].get(name, {}).get("type") != prop.get("type"):
                    fail("PACK_MIGRATION_REQUIRED", f"Removed or retyped property: {key}.{name}")


def commit(base, staged, originals):
    state = base / ".graph-engine"
    state.mkdir(mode=0o700, exist_ok=True)
    cache_root(state)
    backup = Path(mkdtemp(dir=state, prefix="before-upgrade-"))
    for name, raw in originals.items():
        (backup / name).write_bytes(raw)
    for name, raw in originals.items():
        if Reader().read(Root(base), name, Document({}, name, {(): (1, 1)}), ()) != raw:
            fail("PACK_STALE", "Workspace changed while preparing the upgrade")
    for name in originals:
        (staged / name).chmod((base / name).stat().st_mode & 0o777)
    # Reserve the original inode before swapping either file. Rollback then
    # needs no new file allocation and preserves original permissions and ACLs.
    rollback = backup / "rollback"
    os.link(base / PROJECT, rollback, follow_symlinks=False)
    os.replace(staged / PROJECT, base / PROJECT)
    try:
        os.replace(staged / LOCK, base / LOCK)
    except BaseException:
        os.replace(rollback, base / PROJECT)
        raise
    rollback.unlink()
    return str(backup)


def upgrade(project, cache, apply):
    if project.name != PROJECT:
        fail("PACK_LAYOUT", "Upgrade requires project.yaml and model-lock.yaml")
    source = Loader(project)
    base = source.root.base
    if source.document.data.get("lockfile", LOCK) != LOCK:
        fail("PACK_LAYOUT", "Upgrade requires model-lock.yaml")
    originals = {
        n: source.reader.read(source.root, n, source.document, ()) for n in (PROJECT, LOCK)
    }
    lock = source.reader.document(source.root, LOCK, source.document, ())
    structural(lock, validator("GraphModelLock"))
    _, target = installed()
    previous = lock.data["resolver_version"]
    if version(previous, lock, ("resolver_version",)) > Version(__version__):
        fail("PACK_VERSION", "Cannot downgrade the engine during a pack upgrade")
    loader, old = locked_loader(project, cache, upgrade=True)
    modules = [m for m in old.modules if stock(m["origin"])]
    if not modules:
        fail("PACK_NOT_SELECTED", "No installed Nautobot selection in the lock")
    current = version(modules[0]["origin"]["version"], lock, ())
    if any(Version(m["origin"]["version"]) != current for m in modules) or target < current:
        fail(
            "PACK_VERSION",
            "Mixed versions or downgrade. Restore the previous environment and lock together.",
        )
    changed = current != target or previous != __version__
    result = {
        "valid": True,
        "phase": "upgrade",
        "from": str(current),
        "to": str(target),
        "engine_from": previous,
        "engine_to": __version__,
        "changed": changed,
        "applied": False,
        "release_ready": False,
    }
    if not changed:
        return result
    with TemporaryDirectory(dir=base if apply else None) as tmp:
        stage = Path(tmp).resolve()
        # Only copy files already verified against the local project and accepted lock.
        for name, raw in loader.reader.snapshots.values():
            if name.startswith("distribution:") or name == PROJECT:
                continue
            if name == LOCK:
                fail("PACK_LAYOUT", "Lock cannot also be a project input")
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(raw)
        manifest = stage / PROJECT
        manifest.write_bytes(repin(originals[PROJECT], source.document.data, target))
        new = Loader(manifest).load()
        prefix = f"distribution:{PACK}/"

        def other(p):
            return {
                f["path"]: f["sha256"]
                for f in p.files
                if f["path"] != PROJECT and not f["path"].startswith(prefix)
            }

        if other(old) != other(new) or [m for m in old.modules if not stock(m["origin"])] != [
            m for m in new.modules if not stock(m["origin"])
        ]:
            fail("PACK_UNRELATED_CHANGE", "Other module versions must remain pinned")
        verify_compatible(old.model, new.model)
        result["definitions_diff"] = differences(old.model, new.model)
        result.update(validate(manifest, cache if apply else stage / ".graph-engine/cache"))
        if result["content_digest"] != new.content_digest:
            fail("PACK_STALE", "Candidate changed during validation")
        if apply:
            _, fresh = locked_loader(project, cache, upgrade=True)
            if fresh.content_digest != old.content_digest:
                fail("PACK_STALE", "Workspace changed during validation")
            result["backup"] = commit(base, stage, originals)
            result["applied"] = True
    return result
