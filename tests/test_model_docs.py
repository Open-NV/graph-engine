"""Source-driven diagrams/references, safe links, deterministic output and ownership."""

import hashlib
import json
import posixpath
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

import pytest
from test_compiler_preview import flat as flat
from test_project import edit, hashes
from test_project import project as project

from graph_engine.cli import main
from graph_engine.compiler import compile_model
from graph_engine.diagram import render_diagram
from graph_engine.model_docs import generate_model_docs, model_doc_files
from graph_engine.module_lock import resolve_modules
from graph_engine.project_files import ProjectError


class Tags(HTMLParser):
    def __init__(self, raw):
        super().__init__()
        self.ids, self.links, self.tags, self.attributes = set(), [], [], []
        self.feed(raw.decode())

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes.extend(attrs)
        for name, value in attrs:
            if name == "id":
                self.ids.add(value)
            if name in {"href", "src"}:
                self.links.append(value)


def assert_links(files):
    pages = {name: Tags(raw) for name, raw in files.items() if name.endswith(".html")}
    for name, raw in files.items():
        if name.endswith(".svg"):
            root = ET.fromstring(raw)
            links = [item.attrib["href"] for item in root.iter() if "href" in item.attrib]
        elif name.endswith(".html"):
            links = pages[name].links
        else:
            continue
        for link in links:
            parsed = urlsplit(link)
            assert not parsed.scheme and not parsed.netloc
            target = (
                posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(parsed.path)))
                if parsed.path
                else name
            )
            assert target in files, (name, link)
            if parsed.fragment and target in pages:
                assert parsed.fragment in pages[target].ids, (name, link)


def test_complete_reference_and_links_are_deterministic_and_read_only(project):
    before = hashes(project)
    compiled = compile_model(project / "project.yaml")
    files = model_doc_files(compiled)
    assert files == model_doc_files(compile_model(project / "project.yaml"))
    assert_links(files)
    catalog = json.loads(files["catalog.json"])
    assert len(catalog["model"]["nodes"]) == 3
    assert len(catalog["model"]["relationships"]) == 2
    reference = files["reference.html"].decode()
    for name in (
        "core_inventory::device",
        "acme_mac::mac_address",
        "acme_mac_inventory_id",
        "acme_mac::assignment_rows",
    ):
        assert name in reference
    assert "_ngm_" not in catalog["model"]["nodes"]
    assert not any(name.endswith((".jsonl", ".yaml")) or "mac.json" in name for name in files)
    assert hashes(project) == before


def test_relationship_change_updates_svg_mermaid_and_reference(project):
    original = model_doc_files(compile_model(project / "project.yaml"))
    edit(
        project,
        "modules/acme_mac/relationships.yaml",
        lambda d: d["has_mac"].update(type="ASSIGNED_ADDRESS"),
    )
    changed = model_doc_files(compile_model(project / "project.yaml"))
    for name in ("diagrams/overview.svg", "diagrams/overview.mmd", "reference.html"):
        assert original[name] != changed[name]
        assert "ASSIGNED_ADDRESS" in changed[name].decode()


def test_configured_view_and_direction_are_preserved(project):
    edit(project, "modules/acme_mac/views.yaml", lambda d: d["addresses"].update(direction="TB"))
    files = model_doc_files(compile_model(project / "project.yaml"), "acme_mac::addresses")
    mermaid = [raw.decode() for name, raw in files.items() if name.endswith(".mmd")]
    assert len(mermaid) == 1 and mermaid[0].startswith("flowchart TB")
    assert "core_inventory::device" not in mermaid[0]
    assert (
        "core_inventory::device" in files["reference.html"].decode()
    )  # full catalog remains visible
    assert_links(files)


def test_unpopulated_definition_is_marked(flat):
    def change(data):
        data["schema"]["nodes"]["declared_only"] = {
            "labels": ["Documented"],
            "domain": "demo",
            "description": "Declared only",
            "identity": {"strategy": "composite", "namespace": "documentation", "fields": ["id"]},
            "properties": {},
        }

    edit(flat, "model.yaml", change)
    files = model_doc_files(compile_model(flat / "model.yaml"))
    assert "declared only (unpopulated)" in files["reference.html"].decode()


def test_untrusted_text_never_becomes_markup_or_remote_resources(project):
    payload = '<script>alert("x")</script><img src="https://evil.invalid" onerror="run()">'
    edit(
        project,
        "modules/acme_mac/nodes.yaml",
        lambda d: d["mac_address"].update(description=payload),
    )
    edit(project, "modules/acme_mac/views.yaml", lambda d: d["addresses"].update(title=payload))
    files = model_doc_files(compile_model(project / "project.yaml"))
    assert_links(files)
    for name, raw in files.items():
        if name.endswith(".html"):
            tags = Tags(raw)
            assert "script" not in tags.tags
            assert not any(attribute.startswith("on") for attribute, _ in tags.attributes)
        if name.endswith(".svg"):
            root = ET.fromstring(raw)
            assert not any(
                item.tag.endswith(("script", "image", "foreignObject")) for item in root.iter()
            )
    assert "&lt;script&gt;" in files["reference.html"].decode()


def test_cycles_self_links_and_long_labels_render_valid_svg():
    names = ["a" * 100, "b"]
    model = {"nodes": {name: {"labels": ["Node"]} for name in names}, "relationships": {}}
    for index, (start, end) in enumerate([(names[0], "b"), ("b", names[0]), ("b", "b")]):
        model["relationships"][str(index)] = {"type": "LINK", "from": start, "to": end}
    for direction in ("LR", "TB"):
        svg, mermaid = render_diagram(model, names, model["relationships"], direction)
        assert ET.fromstring(svg).tag.endswith("svg")
        assert svg.count('marker-end="url(#arrow)"') == 3
        assert "..." in svg and "flowchart " + direction in mermaid


def test_density_and_size_limits_are_explicit():
    model = {
        "nodes": {"a": {"labels": ["A"]}},
        "relationships": {str(i): {"type": "LOOP", "from": "a", "to": "a"} for i in range(9)},
    }
    with pytest.raises(ProjectError) as caught:
        render_diagram(model, model["nodes"], model["relationships"])
    assert caught.value.diagnostic["code"] == "DIAGRAM_DENSITY"


def test_locked_docs_and_output_manifest(project, tmp_path):
    cache = tmp_path / "cache"
    resolve_modules(project / "project.yaml", cache)
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    compiled = compile_model(project / "project.yaml", locked=True, cache=cache)
    before = hashes(project)
    destination = tmp_path / "generated"
    generate_model_docs(compiled, destination)
    manifest = json.loads((destination / "manifest.json").read_bytes())
    assert manifest["locked"] and manifest["audience"] == "private"
    for item in manifest["files"]:
        assert (
            hashlib.sha256((destination / item["path"]).read_bytes()).hexdigest() == item["sha256"]
        )
    existing = hashes(destination)
    with pytest.raises(ProjectError) as caught:
        generate_model_docs(compiled, destination)
    assert caught.value.diagnostic["code"] == "DOC_OUTPUT_EXISTS"
    assert hashes(destination) == existing and hashes(project) == before


def test_invalid_view_creates_no_output(project, tmp_path):
    destination = tmp_path / "missing"
    with pytest.raises(ProjectError):
        generate_model_docs(compile_model(project / "project.yaml"), destination, "missing")
    assert not destination.exists()


def test_cli_generates_offline_without_qt(project, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("socket.socket", lambda *_: pytest.fail("Network"))
    assert (
        main(
            [
                "model-docs",
                "--model",
                str(project / "project.yaml"),
                "--output",
                str(tmp_path / "docs"),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["valid"]


def test_extended_property_links_to_its_authored_source(project):
    compiled = compile_model(project / "project.yaml")
    location = json.loads(compiled.source_map_json)[
        "properties/nodes/core_inventory::interface/acme_mac_inventory_id"
    ]
    assert location["file"] == "modules/acme_mac/property_extensions.yaml"
    files = model_doc_files(compiled)
    assert any(
        b"Source: modules/acme_mac/property_extensions.yaml" in raw
        for name, raw in files.items()
        if name.startswith("sources/")
    )
    assert "property_extensions.yaml" in files["reference.html"].decode()
    assert_links(files)


def test_top_to_bottom_cycle_routes_outside_cards():
    import re

    names = ["a", "b", "c"]
    model = {"nodes": {name: {"labels": ["Node"]} for name in names}, "relationships": {}}
    for index, (start, end) in enumerate([("a", "b"), ("b", "c"), ("c", "a")]):
        model["relationships"][str(index)] = {"type": "LINK", "from": start, "to": end}
    svg, _ = render_diagram(model, names, model["relationships"], "TB")
    root = ET.fromstring(svg)
    edges = [item for item in root.iter() if "marker-end" in item.attrib]
    assert len(edges) == 3
    for edge in edges:
        values = list(map(int, re.findall(r"-?\d+", edge.attrib["d"])))
        assert values[3] > values[1] and values[5] > values[7]  # controls bend below endpoint ports
    labels = [item for item in root.iter() if item.tag.endswith("text") and item.text == "LINK"]
    assert len({(item.attrib["x"], item.attrib["y"]) for item in labels}) == 3


def test_dense_overview_is_omitted_without_blocking_focused_view(project):
    def add(data):
        original = data["has_mac"]
        for index in range(8):
            data["parallel_" + str(index)] = {
                **json.loads(json.dumps(original)),
                "type": "PARALLEL_" + str(index),
            }

    edit(project, "modules/acme_mac/relationships.yaml", add)
    files = model_doc_files(compile_model(project / "project.yaml"))
    manifest = json.loads(files["manifest.json"])
    assert manifest["omitted_views"][0]["view"] == "overview"
    assert "diagrams/overview.svg" not in files
    assert any(name.endswith(".svg") for name in files)
