"""Explicit offline cache publication and exact lock replay. No package installation."""

import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

from . import __version__
from .project import Loader, _digest, structural
from .project_files import Document, ProjectError, Reader, Root, relative_path
from .schemas import validator


def fail(code, message, file="model-lock.yaml"):
    raise ProjectError(code, message, file)


def cache_root(path, create=False):
    """Cache is private caller-owned storage; reject links/reparse points at every level."""
    path = Path(path).absolute()
    try:
        for component in [*reversed(path.parents), path]:
            if create and not component.exists() and not component.is_symlink():
                component.mkdir(mode=0o700)
            info = component.lstat()
            if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise OSError()
        return Root(path)
    except OSError as exc:
        raise ProjectError(
            "CACHE_UNAVAILABLE", "Cache directory is missing or unsafe", path.name
        ) from exc


def publish(path, raw, code):
    """Publish a complete file exclusively; never replace a destination, even a symlink."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(0o444)
        os.link(temporary, path)
    except OSError as exc:
        raise ProjectError(
            code, "Cannot publish output; destination must be new and writable", path.name
        ) from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_blob(reader, root, digest, origin):
    raw = reader.read(root, f"blobs/{digest}", origin, ())
    if hashlib.sha256(raw).hexdigest() != digest:
        origin.fail("CACHE_CORRUPT", (), "Cached content differs from its address")
    return raw


def resolve_modules(project, cache, output=None):
    """Validate current sources, populate content-addressed blobs, and propose a new lock."""
    loader = Loader(project)
    result = loader.load()
    root = cache_root(cache, create=True)
    blobs = root.base / "blobs"
    cache_root(blobs, create=True)
    origin = Document({}, "cache", {(): (1, 1)})
    verifier = Reader()
    for _, raw in loader.reader.snapshots.values():
        digest = hashlib.sha256(raw).hexdigest()
        destination = blobs / digest
        try:
            publish(destination, raw, "CACHE_PUBLISH_FAILED")
        except ProjectError:
            # An existing entry (including a concurrent winner) must verify; never repair silently.
            read_blob(verifier, root, digest, origin)
        read_blob(verifier, root, digest, origin)
    manifest = result.files
    lock = {
        "apiVersion": "graphmodel-lock/v1alpha1",
        "kind": "GraphModelLock",
        "resolver_version": __version__,
        "project_sha256": hashlib.sha256(
            loader.reader.read(loader.root, loader.document.file, loader.document, ())
        ).hexdigest(),
        "modules": result.modules,
        "files": manifest,
        "content_digest": result.content_digest,
        "model_digest": result.model_digest,
        "module_digests": {},
    }
    for module_id, module in loader.modules.items():
        prefix = module.root.name("marker").removesuffix("marker")
        lock["module_digests"][module_id] = _digest(
            [entry for entry in manifest if entry["path"].startswith(prefix)]
        )
    raw = (json.dumps(lock, sort_keys=True, indent=2) + "\n").encode()
    # Apply the same bounded parsing/schema rules that consumers use, before publishing.
    from .validation import MAX_BYTES, parse_document

    if len(raw) > MAX_BYTES:
        fail("LOCK_LIMIT", "Generated lock exceeds the document size limit")
    structural(
        Document(parse_document(raw), "proposed-lock", {(): (1, 1)}), validator("GraphModelLock")
    )
    destination = (
        Path(output)
        if output is not None
        else loader.root.base
        / (loader.document.data.get("lockfile", "model-lock.yaml") + ".proposed")
    )
    try:
        parent = destination.absolute().parent
        cache_root(parent)
        publish(parent / destination.name, raw, "LOCK_EXISTS_OR_UNWRITABLE")
    except OSError as exc:
        raise ProjectError(
            "LOCK_OUTPUT_INVALID", "Cannot write proposed lock", destination.name
        ) from exc
    return {
        "valid": True,
        "lockfile": str(destination),
        "modules": result.modules,
        "content_digest": result.content_digest,
        "release_ready": False,
    }


class CachedReader(Reader):
    def __init__(self, entries, root, document):
        super().__init__()
        self.entries = {entry["path"]: entry["sha256"] for entry in entries}
        self.cache = root
        self.origin = document
        self.blobs = Reader()

    def read_bytes(self, root, full):
        name = root.label + full.as_posix()
        if name not in self.entries:
            self.origin.fail("LOCK_CLOSURE_MISMATCH", (), "Referenced file is absent from lock")
        return read_blob(self.blobs, self.cache, self.entries[name], self.origin)


def locked_loader(project, cache, lockfile=None, *, upgrade=False):
    loader = Loader(project)
    lock_reader = Reader()
    selected = lockfile or loader.document.data.get("lockfile", "model-lock.yaml")
    document = lock_reader.document(loader.root, str(selected), loader.document, ("lockfile",))
    structural(document, validator("GraphModelLock"))
    lock = document.data
    if not upgrade and lock["resolver_version"] != __version__:
        document.fail(
            "LOCK_ENGINE_MISMATCH",
            ("resolver_version",),
            "Resolve explicitly with this engine version",
        )
    paths = [entry["path"] for entry in lock["files"]]
    ids = [entry["id"] for entry in lock["modules"]]
    if len(set(paths)) != len(paths) or len(set(ids)) != len(ids):
        document.fail("LOCK_DUPLICATE", (), "Lock paths and module IDs must be unique")
    raw = next(iter(loader.reader.snapshots.values()))[1]
    if hashlib.sha256(raw).hexdigest() != lock["project_sha256"]:
        document.fail("LOCK_PROJECT_STALE", (), "Project manifest differs from lock")
    root = cache_root(cache)
    reader = CachedReader(lock["files"], root, document)
    live = Reader()
    for entry in lock["files"]:
        # All project/local-module files remain authored inputs. Installed packs replay cached bytes.
        if not entry["path"].startswith("distribution:"):
            try:
                # A module-root path plus an asset path can each contain 512 characters.
                path = relative_path(entry["path"], max_length=1024)
            except ValueError as exc:
                document.fail("PATH_INVALID", (), str(exc))
            current = live.read(loader.root.child(path.parent), path.name, document, ())
            if hashlib.sha256(current).hexdigest() != entry["sha256"]:
                document.fail(
                    "LOCK_LOCAL_STALE", (), "Local file differs from lock: " + entry["path"]
                )
        read_blob(reader.blobs, root, entry["sha256"], document)
    reader.read(loader.root, loader.document.file, document, ())
    loader.reader = reader
    loader.module_origins = {module["id"]: module["origin"] for module in lock["modules"]}
    if set(loader.module_origins) != {entry["id"] for entry in loader.document.data["modules"]}:
        document.fail("LOCK_MODULE_MISMATCH", (), "Lock module selection differs from project")
    result = loader.load()
    expected = {
        "modules": result.modules,
        "files": result.files,
        "content_digest": result.content_digest,
        "model_digest": result.model_digest,
    }
    for field, value in expected.items():
        if lock[field] != value:
            document.fail(
                "LOCK_CLOSURE_MISMATCH", (field,), "Lock differs from recomposed cached closure"
            )
    for module_id, module in loader.modules.items():
        prefix = module.root.name("marker").removesuffix("marker")
        actual = _digest([entry for entry in result.files if entry["path"].startswith(prefix)])
        if lock["module_digests"].get(module_id) != actual:
            document.fail(
                "LOCK_MODULE_MISMATCH", ("module_digests", module_id), "Module digest differs"
            )
    if set(lock["module_digests"]) != set(loader.modules):
        document.fail(
            "LOCK_MODULE_MISMATCH", ("module_digests",), "Unexpected module digest entries"
        )
    result.locked = True
    return loader, result


def check_locked(project, cache, lockfile=None):
    return locked_loader(project, cache, lockfile)[1]
