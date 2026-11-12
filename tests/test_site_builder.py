"""Version preservation, artifact integrity, inert narratives and evidence binding."""

import builtins
import copy
import hashlib
import json

import pytest
import yaml
from test_model_docs import Tags
from test_project import edit, hashes
from test_project import project as project

pytest.importorskip("markdown")

from graph_engine.cli import main
from graph_engine.doc_output import page
from graph_engine.project_files import ProjectError
from graph_engine.site_builder import SafeMarkdown, build_site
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
    page.write_bytes(page.read_bytes().replace(b"</body>", b"<script>alert(1)</script></body>"))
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


@pytest.mark.parametrize(
    "source,code",
    [
        ("|" + "x|" * 512 + "\n|" + "---|" * 512 + "\n" + "|x|\n" * 512, "DOC_LIMIT"),
        (
            "[long]: https://example.invalid/" + "x" * 1000 + "\n[long] " * 1000,
            "DOC_NARRATIVE_FORMAT",
        ),
        ("> " * 65 + "nested", "DOC_LIMIT"),
        (" " * 257 + "nested", "DOC_LIMIT"),
        ("x" * 10_001, "DOC_LIMIT"),
        ("x\n" * 10_001, "DOC_LIMIT"),
    ],
)
def test_expansive_narratives_fail_before_markdown_runs(
    project, tmp_path, monkeypatch, source, code
):
    import markdown

    (project / "overview.md").write_text(source)
    original = markdown.markdown

    def guarded(value, *args, **kwargs):
        if value == source:
            pytest.fail("Rejected narrative entered renderer")
        return original(value, *args, **kwargs)

    monkeypatch.setattr("markdown.markdown", guarded)
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == code
    assert not (tmp_path / "v1").exists()


def test_safe_tables_inline_links_and_headings_remain_supported(project, tmp_path):
    (project / "overview.md").write_text(
        "# Overview\n\n[Heading](#overview)\n\n| A | B |\n| --- | --- |\n| a | b |\n\n[TOC]\n\n[TOC]\n"
    )
    build(project, tmp_path)
    assert verify_site(tmp_path / "v1")["valid"]
    narrative = next(
        path
        for path in (tmp_path / "v1/narratives").glob("*.html")
        if b"<table>" in path.read_bytes()
    )
    raw = narrative.read_text()
    assert "<td>a</td>" in raw and raw.count("[TOC]") == 2


def test_sanitizer_bounds_accumulated_escaped_output(monkeypatch):
    monkeypatch.setattr("graph_engine.site_builder.MAX_NARRATIVE_BYTES", 32)
    parser = SafeMarkdown(lambda value: value)
    parser.feed("&amp;" * 6)
    with pytest.raises(ProjectError) as caught:
        parser.feed("&amp;")
    assert caught.value.diagnostic["code"] == "DOC_LIMIT"


@pytest.mark.parametrize(
    "payload",
    [
        b'fill="URL(https://example.invalid/paint.svg#pattern)"',
        b'fill="URL(#does-not-exist)"',
        b'fill="u\\72l(https://example.invalid/paint.svg)"',
        b'marker-end="URL(#arrow)"',
        b'marker-end="url(#does-not-exist)"',
        b'<?xml-stylesheet type="text/css" href="https://example.invalid/style.css"?>',
    ],
)
def test_svg_resource_bypasses_fail_even_with_updated_hash(project, tmp_path, payload):
    build(project, tmp_path)
    root = tmp_path / "v1"
    path = next((root / "diagrams").glob("*.svg"))
    raw = path.read_bytes()
    if payload.startswith(b"<?"):
        raw = payload + raw
    elif payload.startswith(b"marker-end"):
        raw = raw.replace(b'marker-end="url(#arrow)"', payload)
    else:
        raw = raw.replace(b'fill="#ffffff"', payload)
    assert raw != path.read_bytes()
    path.write_bytes(raw)
    manifest = json.loads((root / "manifest.json").read_bytes())
    entry = next(
        value for value in manifest["files"] if value["path"] == path.relative_to(root).as_posix()
    )
    entry.update(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
    (root / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ProjectError) as caught:
        verify_site(root)
    assert caught.value.diagnostic["code"] in {"DOC_MARKUP_INVALID", "DOC_LINK_INVALID"}


def test_over_budget_aggregate_catalog_fails_before_publication(project, tmp_path):
    template = yaml.safe_load((project / "modules/core_inventory/nodes.yaml").read_text())["device"]
    for group in range(2):
        definitions = {}
        for index in range(260):
            name = f"extra_{group}_{index}"
            definition = copy.deepcopy(template)
            definition["identity"]["namespace"] = name
            definitions[name] = definition
        (project / f"modules/core_inventory/extra{group}.yaml").write_text(
            yaml.safe_dump(definitions)
        )
    edit(
        project,
        "modules/core_inventory/module.yaml",
        lambda data: data["files"].update(nodes=["nodes.yaml", "extra0.yaml", "extra1.yaml"]),
    )
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == "DOC_MANIFEST_INVALID"
    assert not (tmp_path / "v1").exists()


def test_final_receipt_reader_budget_is_applied_before_publication(project, tmp_path, monkeypatch):
    from graph_engine.model_docs import model_doc_files

    def many_files(*args, **kwargs):
        files = model_doc_files(*args, **kwargs)
        files.update(
            {
                f"sources/file-{i:064x}.html": page("Extra source", "<p>Synthetic</p>")
                for i in range(520)
            }
        )
        return files

    monkeypatch.setattr("graph_engine.site_builder.model_doc_files", many_files)
    with pytest.raises(ProjectError) as caught:
        build(project, tmp_path)
    assert caught.value.diagnostic["code"] == "DOC_MANIFEST_INVALID"
    assert not (tmp_path / "v1").exists()


@pytest.mark.parametrize(
    "name", ["active.htm", "active.xhtml", "active.HTML", "active.SVG", "active.html"]
)
def test_rehashed_linked_unsupported_artifacts_are_rejected(project, tmp_path, name):
    build(project, tmp_path)
    root = tmp_path / "v1"
    raw = b'<script>alert("active")</script>'
    (root / name).write_bytes(raw)
    path = root / "index.html"
    path.write_bytes(
        path.read_bytes().replace(
            b"</body>", f'<a href="{name}">Added artifact</a></body>'.encode()
        )
    )
    manifest = json.loads((root / "manifest.json").read_bytes())
    entry = next(value for value in manifest["files"] if value["path"] == "index.html")
    entry.update(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), bytes=path.stat().st_size)
    manifest["files"].append(
        {"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    )
    manifest["checks"]["internal_links"] += 1
    (root / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ProjectError) as caught:
        verify_site(root)
    assert caught.value.diagnostic["code"] == "DOC_MARKUP_INVALID"


@pytest.mark.parametrize("kind", ["mermaid", "json"])
def test_allowed_text_formats_are_validated_even_with_updated_hash(project, tmp_path, kind):
    build(project, tmp_path)
    root = tmp_path / "v1"
    path = next((root / "diagrams").glob("*.mmd")) if kind == "mermaid" else root / "catalog.json"
    raw = (
        b"flowchart LR\n%%{init: {}}%%\n"
        if kind == "mermaid"
        else b'<script>alert("active")</script>'
    )
    path.write_bytes(raw)
    manifest = json.loads((root / "manifest.json").read_bytes())
    entry = next(
        value for value in manifest["files"] if value["path"] == path.relative_to(root).as_posix()
    )
    entry.update(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
    (root / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ProjectError) as caught:
        verify_site(root)
    assert caught.value.diagnostic["code"] in {"DOC_MARKUP_INVALID", "DOC_MANIFEST_INVALID"}


@pytest.mark.parametrize(
    "change",
    [
        "self_closing_style",
        "style_without_csp",
        "no_csp",
        "relaxed_csp",
        "duplicate_attribute",
        "body_meta",
        "unbalanced",
        "self_closing_div",
    ],
)
def test_rehashed_html_parser_discrepancies_and_policy_changes_are_rejected(
    project, tmp_path, change
):
    import re

    build(project, tmp_path)
    root = tmp_path / "v1"
    path = root / "index.html"
    raw = path.read_bytes()
    csp = re.search(rb'<meta http-equiv="Content-Security-Policy"[^>]*>', raw)[0]
    if change in {"self_closing_style", "style_without_csp"}:
        raw = raw.replace(
            b"</head>",
            b"<style/>@import url(https://example.invalid/style.css);</style></head>",
        )
        if change == "style_without_csp":
            raw = raw.replace(csp, b"")
    elif change == "no_csp":
        raw = raw.replace(csp, b"")
    elif change == "relaxed_csp":
        raw = raw.replace(csp, csp.replace(b"default-src", b"default-src *; old-default-src"))
    elif change == "duplicate_attribute":
        raw = raw.replace(csp, csp.replace(b"<meta ", b'<meta http-equiv="refresh" '))
    elif change == "body_meta":
        raw = raw.replace(csp, b"").replace(b"<body>", b"<body>" + csp)
    elif change == "unbalanced":
        raw = raw.replace(b"</body>", b"")
    else:
        raw = raw.replace(b"</body>", b"<div/></body>")
    path.write_bytes(raw)
    manifest = json.loads((root / "manifest.json").read_bytes())
    entry = next(value for value in manifest["files"] if value["path"] == "index.html")
    entry.update(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
    (root / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ProjectError) as caught:
        verify_site(root)
    assert caught.value.diagnostic["code"] == "DOC_MARKUP_INVALID"
