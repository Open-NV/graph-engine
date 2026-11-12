"""Version preservation, artifact integrity, inert narratives and evidence binding."""

import builtins
import hashlib
import json

import pytest
from test_model_docs import Tags
from test_project import edit, hashes
from test_project import project as project

pytest.importorskip("markdown")

from graph_engine.cli import main
from graph_engine.project_files import ProjectError
from graph_engine.site_builder import build_site
from graph_engine.site_checks import verify_site
from graph_engine.suite_runner import run_suite


def build(project, parent, version="v1"):
    return build_site(project / "project.yaml", parent, version, "tests/suite.yaml")


def test_versioned_site_is_reproducible_preserves_sources_and_previous_versions(project, tmp_path):
    before = hashes(project)
    first = build(project, tmp_path, "v1")
    snapshot = hashes(tmp_path / "v1")
    second = build(project, tmp_path, "v2")
    assert verify_site(first["output"])["valid"] and verify_site(second["output"])["valid"]
    assert hashes(tmp_path / "v1") == snapshot and hashes(project) == before
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path, "v1")
    assert caught.value.diagnostic["code"] == "DOC_OUTPUT_EXISTS"
    other = tmp_path / "another"
    other.mkdir()
    build(project, other, "v1")
    assert hashes(other / "v1") == snapshot


def test_published_evidence_excludes_raw_rows_and_diagnostics(project, tmp_path):
    result = build(project, tmp_path)
    root = tmp_path / "v1"
    evidence = json.loads((root / "evidence.json").read_bytes())
    assert evidence["semantic_digest"] == result["semantic_digest"]
    assert evidence["cases"][0]["counts"] == {"nodes": 4, "relationships": 3}
    assert b'"diagnostics"' not in (root / "evidence.json").read_bytes()
    assert b"aa:bb:cc:dd:ee:ff" not in (root / "evidence.json").read_bytes()
    assert not (root / "tests/mac.json").exists()
    assert not any(path.name == "full.graph.json" for path in root.rglob("*"))
    assert not evidence["release_ready"]


def test_safe_markdown_narratives_links_and_external_link_reporting(project, tmp_path, monkeypatch):
    (project / "overview.md").write_text(
        '# Overview\n\n[Node source](modules/core_inventory/nodes.yaml#L1)\n\n[External](https://example.invalid/reference)\n\n<script>alert("x")</script>\n<img src="https://example.invalid/tracker" onerror="attack()">\n'
    )
    monkeypatch.setattr("socket.socket", lambda *_: pytest.fail("Network"))
    report = build(project, tmp_path)
    assert report["checks"]["external_links_not_fetched"] == 1
    for path in (tmp_path / "v1/narratives").glob("*.html"):
        tags = Tags(path.read_bytes())
        assert "script" not in tags.tags and "img" not in tags.tags
        assert not any(name.startswith("on") for name, _ in tags.attributes)
    assert verify_site(tmp_path / "v1")["valid"]


@pytest.mark.parametrize(
    "link",
    [
        "missing.md",
        "javascript:alert(1)",
        "//evil.invalid/x",
        "data:text/html,evil",
        "https://user:secret@example.invalid/",
    ],
)
def test_bad_links_fail_before_publication(project, tmp_path, link):
    (project / "overview.md").write_text(f"[Bad]({link})")
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == "DOC_LINK_INVALID"
    assert not (tmp_path / "v1").exists()


def test_broken_fragment_is_detected(project, tmp_path):
    (project / "overview.md").write_text("[Missing heading](#does-not-exist)")
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == "DOC_LINK_INVALID"


def test_failed_suite_never_publishes_a_site(project, tmp_path):
    edit(
        project,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"]["assertions"][0].update(equals=99),
    )
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == "DOC_TEST_FAILED"
    assert not (tmp_path / "v1").exists()


def test_stale_evidence_cannot_be_attached(project, tmp_path, monkeypatch):
    report = run_suite(project / "project.yaml", "tests/suite.yaml")
    report["model_content_digest"] = "0" * 64
    monkeypatch.setattr("graph_engine.site_builder.run_suite", lambda *args, **kwargs: report)
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == "DOC_EVIDENCE_STALE"


@pytest.mark.parametrize("action", ["tamper", "extra", "symlink", "metadata"])
def test_verification_rejects_corruption_and_unlisted_content(project, tmp_path, action):
    build(project, tmp_path)
    root = tmp_path / "v1"
    if action == "tamper":
        (root / "reference.html").write_text("changed")
    elif action == "extra":
        (root / "capture.json").write_text("private")
    elif action == "symlink":
        (root / "other").symlink_to(project, target_is_directory=True)
    else:
        path = root / "manifest.json"
        data = json.loads(path.read_bytes())
        data["semantic_digest"] = "0" * 64
        path.write_text(json.dumps(data))
    with pytest.raises(ProjectError):
        verify_site(root)


def test_missing_extra_is_actionable_and_does_not_write(project, tmp_path, monkeypatch):
    original = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == "markdown":
            raise ModuleNotFoundError("markdown", name="markdown")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == "DOCS_EXTRA_REQUIRED"
    assert not (tmp_path / "v1").exists()


def test_cli_build_verify_and_version_validation(project, tmp_path, capsys):
    assert (
        main(
            [
                "docs",
                "build",
                "--model",
                str(project / "project.yaml"),
                "--output",
                str(tmp_path),
                "--version",
                "v1",
                "--suite",
                "tests/suite.yaml",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["valid"]
    assert main(["docs", "verify", str(tmp_path / "v1")]) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
    with pytest.raises(ProjectError):
        build(project, tmp_path, "../escape")


def test_forged_active_markup_fails_even_with_updated_hash(project, tmp_path):
    build(project, tmp_path)
    root = tmp_path / "v1"
    page = root / "index.html"
    page.write_bytes(page.read_bytes() + b"<script>alert(1)</script>")
    manifest = json.loads((root / "manifest.json").read_bytes())
    entry = next(value for value in manifest["files"] if value["path"] == "index.html")
    entry.update(sha256=hashlib.sha256(page.read_bytes()).hexdigest(), bytes=page.stat().st_size)
    (root / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ProjectError) as caught:
        verify_site(root)
    assert caught.value.diagnostic["code"] == "DOC_MARKUP_INVALID"


def test_malformed_metadata_stays_a_structured_error(project, tmp_path):
    build(project, tmp_path)
    root = tmp_path / "v1"
    (root / "site-info.json").write_text("[]")
    path = root / "manifest.json"
    manifest = json.loads(path.read_bytes())
    entry = next(item for item in manifest["files"] if item["path"] == "site-info.json")
    entry.update(sha256=hashlib.sha256(b"[]").hexdigest(), bytes=2)
    path.write_text(json.dumps(manifest))
    with pytest.raises(ProjectError):
        verify_site(root)
