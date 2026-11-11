"""Cache/lock regression tests exercise actual filesystem and installed pack boundaries."""

import json
import shutil

import pytest
from test_project import edit, hashes
from test_project import installed_pack as installed_pack
from test_project import project as project

from graph_engine.cli import main
from graph_engine.module_lock import check_locked, resolve_modules
from graph_engine.project import load_project
from graph_engine.project_files import ProjectError
from graph_engine.validation import validate_document


@pytest.fixture
def locked(project, tmp_path):
    cache = tmp_path / "cache"
    resolve_modules(project / "project.yaml", cache)
    proposed = project / "model-lock.yaml.proposed"
    proposed.rename(project / "model-lock.yaml")
    return cache


def change_lock(project, mutate):
    path = project / "model-lock.yaml"
    data = json.loads(path.read_text())
    mutate(data)
    path.chmod(0o600)
    path.write_text(json.dumps(data))


def error(project, cache, code):
    before = hashes(project)
    with pytest.raises(ProjectError) as caught:
        check_locked(project / "project.yaml", cache)
    assert caught.value.diagnostic["code"] == code
    assert hashes(project) == before


def test_local_round_trip_is_read_only(project, locked):
    before = hashes(project)
    draft = load_project(project / "project.yaml")
    result = check_locked(project / "project.yaml", locked)
    assert result.locked
    assert not result.report()["release_ready"]
    assert "lock_cache" not in result.report()["not_checked"]
    assert result.model_digest == draft.model_digest
    assert result.content_digest == draft.content_digest
    assert hashes(project) == before
    assert validate_document(project / "model-lock.yaml") == []


def test_resolution_is_deterministic_and_preserves_existing_lock(project, locked, tmp_path):
    before = hashes(project)
    output = tmp_path / "candidate.json"
    resolve_modules(project / "project.yaml", locked, output)
    assert output.read_bytes() == (project / "model-lock.yaml").read_bytes()
    with pytest.raises(ProjectError, match="destination must be new"):
        resolve_modules(project / "project.yaml", locked, project / "model-lock.yaml")
    assert hashes(project) == before


@pytest.mark.parametrize(
    "path",
    [
        "overview.md",
        "modules/acme_mac/nodes.yaml",
        "modules/core_inventory/fixtures/interfaces.json",
    ],
)
def test_changed_local_content_invalidates_lock(project, locked, path):
    with (project / path).open("a") as stream:
        stream.write("\n")
    error(project, locked, "LOCK_LOCAL_STALE")


def test_changed_project_invalidates_lock(project, locked):
    edit(project, "project.yaml", lambda d: d["metadata"].update(description="changed"))
    error(project, locked, "LOCK_PROJECT_STALE")


@pytest.mark.parametrize(
    "action,code",
    [
        ("missing", "FILE_UNAVAILABLE"),
        ("corrupt", "CACHE_CORRUPT"),
        ("symlink", "FILE_UNAVAILABLE"),
    ],
)
def test_bad_cache_never_falls_back(project, locked, tmp_path, action, code, monkeypatch):
    blob = next((locked / "blobs").iterdir())
    if action == "corrupt":
        blob.chmod(0o600)
        blob.write_bytes(b"corrupt")
    else:
        blob.unlink()
        if action == "symlink":
            target = tmp_path / "outside"
            target.write_bytes(b"outside")
            blob.symlink_to(target)
    monkeypatch.setattr("importlib.metadata.distribution", lambda *_: pytest.fail("discovery"))
    error(project, locked, code)


@pytest.mark.parametrize("field", ["content_digest", "model_digest", "project_sha256"])
def test_tampered_digests_are_rejected(project, locked, field):
    change_lock(project, lambda d: d.update({field: "0" * 64}))
    error(
        project,
        locked,
        "LOCK_PROJECT_STALE" if field == "project_sha256" else "LOCK_CLOSURE_MISMATCH",
    )


def test_lock_engine_version_is_exact(project, locked):
    change_lock(project, lambda d: d.update(resolver_version="999"))
    error(project, locked, "LOCK_ENGINE_MISMATCH")


def test_duplicate_lock_files_are_rejected(project, locked):
    change_lock(project, lambda d: d["files"].append(d["files"][0]))
    error(project, locked, "LOCK_DUPLICATE")


def test_unknown_lock_fields_are_rejected(project, locked):
    change_lock(project, lambda d: d.update(extra=True))
    error(project, locked, "SCHEMA_INVALID")


def test_module_digest_is_checked(project, locked):
    change_lock(project, lambda d: d["module_digests"].update(acme_mac="0" * 64))
    error(project, locked, "LOCK_MODULE_MISMATCH")


def test_installed_pack_replays_after_uninstall(project, installed_pack, tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    resolve_modules(project / "project.yaml", cache)
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    site, _ = installed_pack
    shutil.rmtree(site)
    monkeypatch.setattr("importlib.metadata.distribution", lambda *_: pytest.fail("discovery"))
    monkeypatch.setattr("socket.socket", lambda *_: pytest.fail("network"))
    before = hashes(project)
    assert check_locked(project / "project.yaml", cache).locked
    assert hashes(project) == before


def test_relocation_is_portable(project, locked, tmp_path):
    destination = tmp_path / "relocated"
    shutil.copytree(project, destination)
    cache = tmp_path / "relocated-cache"
    shutil.copytree(locked, cache)
    assert check_locked(destination / "project.yaml", cache).locked
    raw = (destination / "model-lock.yaml").read_text()
    assert str(tmp_path) not in raw


def test_identical_relative_paths_keep_local_and_distribution_namespaces(
    project, installed_pack, tmp_path
):
    target = project / "graph_engine_test_pack/core"
    shutil.copytree(project / "modules/acme_mac", target)
    edit(
        project,
        "project.yaml",
        lambda d: d["modules"][1].update(path="graph_engine_test_pack/core/module.yaml"),
    )
    cache = tmp_path / "cache"
    resolve_modules(project / "project.yaml", cache)
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    assert check_locked(project / "project.yaml", cache).locked


def test_long_module_root_and_asset_paths_round_trip(project, tmp_path):
    prefix = "/".join(["a" * 100] * 3)
    module = project / prefix
    shutil.copytree(project / "modules/acme_mac", module)
    asset = "/".join(["b" * 100] * 3) + "/overview.md"
    (module / asset).parent.mkdir(parents=True)
    (module / asset).write_text("synthetic documentation")
    edit(project, prefix + "/module.yaml", lambda d: d["documentation"].update(include=[asset]))
    edit(project, "project.yaml", lambda d: d["modules"][1].update(path=prefix + "/module.yaml"))
    cache = tmp_path / "cache"
    resolve_modules(project / "project.yaml", cache)
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    assert check_locked(project / "project.yaml", cache).locked


def test_resolution_refuses_corrupt_existing_blob(project, locked, tmp_path):
    blob = next((locked / "blobs").iterdir())
    blob.chmod(0o600)
    blob.write_bytes(b"corrupt")
    with pytest.raises(ProjectError) as caught:
        resolve_modules(project / "project.yaml", locked, tmp_path / "candidate")
    assert caught.value.diagnostic["code"] == "CACHE_CORRUPT"
    assert blob.read_bytes() == b"corrupt"


def test_symlink_cache_directory_is_rejected(project, tmp_path):
    cache = tmp_path / "cache"
    cache.symlink_to(project, target_is_directory=True)
    with pytest.raises(ProjectError) as caught:
        resolve_modules(project / "project.yaml", cache)
    assert caught.value.diagnostic["code"] == "CACHE_UNAVAILABLE"
    assert not (project / "blobs").exists()


def test_cli_resolve_and_locked_check(project, tmp_path, capsys):
    args = ["--project", str(project / "project.yaml"), "--cache", str(tmp_path / "cache")]
    assert main(["modules", "resolve", *args]) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    assert main(["project", "check", "--locked", *args]) == 0
    assert json.loads(capsys.readouterr().out)["locked"]
    (project / "model-lock.yaml").unlink()
    assert main(["project", "check", "--locked", *args]) == 1
    assert not json.loads(capsys.readouterr().out)["valid"]


def test_default_cli_cache_uses_resolved_project_anchor(project, tmp_path, capsys):
    alias = tmp_path / "project-alias"
    alias.symlink_to(project, target_is_directory=True)
    args = ["--project", str(alias / "project.yaml")]
    assert main(["modules", "resolve", *args]) == 0
    capsys.readouterr()
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    assert main(["project", "check", "--locked", *args]) == 0
    assert json.loads(capsys.readouterr().out)["locked"]
