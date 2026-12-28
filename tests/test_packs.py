"""Upgrade two installed pack revisions against a locked workspace with local extensions."""

import json
import shutil
from pathlib import Path

import pytest
import yaml
from test_project import edit, hashes
from test_project import project as project

from graph_engine import packs
from graph_engine.cli import main
from graph_engine.module_lock import check_locked, resolve_modules
from graph_engine.project_files import ProjectError


@pytest.fixture
def revisions(project, tmp_path, monkeypatch):
    site = tmp_path / "site"
    pack = site / "opennv_nautobot_models"
    shutil.copytree(project / "modules/core_inventory", pack / "core")
    info = site / "opennv_nautobot_models-0.1.0a1.dist-info"
    info.mkdir()

    def install(version):
        (info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {packs.PACK}\nVersion: {version}\n"
        )
        (info / "RECORD").write_text(
            "".join(f"{p.relative_to(site).as_posix()},,\n" for p in pack.rglob("*") if p.is_file())
        )

    monkeypatch.syspath_prepend(str(site))
    install("0.1.0a1")
    path = project / "project.yaml"
    data = yaml.safe_load(path.read_text())
    data["modules"][0] = dict(
        id="core_inventory",
        distribution=packs.PACK,
        resource="opennv_nautobot_models/core/module.yaml",
        version="==0.1.0a1",
    )
    path.write_text("# Keep my comments\n" + yaml.safe_dump(data, sort_keys=False))
    cache = tmp_path / "cache"
    resolve_modules(path, cache, project / "model-lock.yaml")
    install("0.1.0a2")
    return path, pack, cache, install


def test_plan_apply_and_repeat(revisions, capsys):
    path, pack, cache, _ = revisions
    edit(pack, "core/nodes.yaml", lambda d: d["device"].update(description="Updated description"))
    before = hashes(path.parent)
    cmd = ["modules", "upgrade", "--project", str(path), "--cache", str(cache)]
    assert main(cmd + ["--plan"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["definitions_diff"]["nodes"]["changed"] == ["core_inventory::device"]
    assert plan["offline_suites"] == ["tests/suite.yaml"]
    assert hashes(path.parent) == before
    assert main(cmd + ["--apply"]) == 0
    applied = json.loads(capsys.readouterr().out)
    assert applied["applied"] and check_locked(path, cache).content_digest == plan["content_digest"]
    assert path.read_text().startswith("# Keep my comments")
    assert hashes(Path(applied["backup"])) == {n: before[n] for n in [packs.PROJECT, packs.LOCK]}
    after = hashes(path.parent)
    assert all(after[n] == v for n, v in before.items() if n not in [packs.PROJECT, packs.LOCK])
    assert not packs.upgrade(path, cache, True)["changed"]
    assert hashes(path.parent) == after


@pytest.mark.parametrize("problem", ["identity", "dirty", "downgrade", "io", "suite"])
def test_rejected_upgrade_preserves_authored_files(revisions, monkeypatch, problem):
    path, pack, cache, install = revisions
    match = ProjectError
    if problem == "identity":
        edit(pack, "core/nodes.yaml", lambda d: d["device"]["identity"].update(namespace="changed"))
    elif problem == "dirty":
        (path.parent / "overview.md").write_text("unlocked changes")
    elif problem == "downgrade":
        install("0.1.0.dev1")
    elif problem == "suite":
        monkeypatch.setattr(packs, "run_suite", lambda *a, **kw: {"valid": False})
    else:
        path.chmod(0o600)
        original_mode = path.stat().st_mode
        replace = packs.os.replace

        def break_lock(a, b):
            if b.name == packs.LOCK:
                raise OSError("interrupted lock replacement")
            replace(a, b)

        monkeypatch.setattr(packs.os, "replace", break_lock)
        match = OSError
    before = hashes(path.parent)
    with pytest.raises(match):
        packs.upgrade(path, cache, True)
    after = hashes(path.parent)
    assert all(after[n] == v for n, v in before.items())
    if problem == "io":
        assert path.stat().st_mode == original_mode


def test_init_is_exclusive_and_rejects_missing_template(revisions, tmp_path):
    path, pack, _, _ = revisions
    before = hashes(path.parent)
    assert main(["init", "--pack", "nautobot", "--output", str(path.parent)]) == 1
    assert hashes(path.parent) == before
    with pytest.raises(ProjectError) as exc:
        packs.initialize(tmp_path / "new")
    assert exc.value.diagnostic["code"] == "RESOURCE_NOT_LISTED"
    assert not (tmp_path / "new").exists()
