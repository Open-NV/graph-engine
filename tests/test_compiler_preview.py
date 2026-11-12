"""Independent identity/normalization expectations and offline graph behavior."""

import copy
import hashlib
import json
import shutil
from dataclasses import FrozenInstanceError
from importlib.resources import files

import pytest
from test_project import edit, hashes
from test_project import project as project

from graph_engine.cli import main
from graph_engine.compiler import compile_model
from graph_engine.expressions import MISSING, ValueFault, evaluate, property_value, transform
from graph_engine.fixture_input import load_dataset
from graph_engine.module_lock import resolve_modules
from graph_engine.preview import PreviewError, preview
from graph_engine.project_files import ProjectError


@pytest.fixture
def flat(tmp_path):
    path = tmp_path / "flat"
    shutil.copytree(str(files("graph_engine.resources").joinpath("demo", "core")), path)
    return path


def stored(flat, name="core"):
    compiled = compile_model(flat / "model.yaml")
    fixture = load_dataset(compiled, flat / "model.yaml", f"tests/datasets/{name}/manifest.yaml")
    return compiled, json.loads(fixture.rows_json), json.loads(fixture.context_json)


def test_core_preview_deduplicates_and_preserves_all_authored_files(flat):
    before = hashes(flat)
    compiled, rows, context = stored(flat)
    normal = preview(compiled, rows, context).report()
    compiled2, duplicate, context2 = stored(flat, "duplicate-row")
    repeated = preview(compiled2, duplicate, context2).report()
    reordered = preview(
        compiled, {name: list(reversed(value)) for name, value in rows.items()}, context
    ).report()
    assert len(normal["nodes"]) == 3 and len(normal["relationships"]) == 2
    assert normal["graph_digest"] == repeated["graph_digest"] == reordered["graph_digest"]
    expected = hashlib.sha256(
        json.dumps(
            [
                "ngm-node-v1",
                "fixture-infrastructure",
                "source_record",
                "fixture-nautobot",
                "dcim.device",
                "00000000-0000-4000-8000-000000000001",
            ],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    assert next(n for n in normal["nodes"] if n["node"] == "model::device")["key"] == expected
    assert len(repeated["provenance"][expected]) == 3
    assert hashes(flat) == before
    with pytest.raises(FrozenInstanceError):
        compiled.locked = True
    assert compiled.report()["source_map"]["nodes/model::device"]["path"] == "/schema/nodes/device"


def test_missing_identity_has_precise_source_and_row_context(flat):
    compiled, rows, context = stored(flat, "missing-device")
    with pytest.raises(PreviewError) as caught:
        preview(compiled, rows, context)
    diagnostic = caught.value.diagnostic
    assert diagnostic["code"] == "IDENTITY_MISSING"
    assert diagnostic["path"] == "row.device.id"
    assert diagnostic["mapping"] == "model::interface_rows"
    assert diagnostic["yaml_path"] == "/mappings/interface_rows/nodes/device/identity/id"
    assert diagnostic["row"] == 0 and diagnostic["line"] > 1


def test_conflicting_duplicate_properties_fail(flat):
    compiled, rows, context = stored(flat)
    extra = copy.deepcopy(rows["model::interfaces"][0])
    extra["name"] = "different"
    rows["model::interfaces"].append(extra)
    with pytest.raises(PreviewError) as caught:
        preview(compiled, rows, context)
    assert caught.value.diagnostic["code"] == "PROPERTY_CONFLICT"


def test_optional_property_missing_preserves_and_null_removes(flat):
    edit(
        flat,
        "model.yaml",
        lambda d: d["schema"]["nodes"]["interface"]["properties"]["name"].update(required=False),
    )
    compiled, rows, context = stored(flat)
    del rows["model::interfaces"][0]["name"]
    rows["model::interfaces"][1]["name"] = None
    report = preview(compiled, rows, context).report()
    interfaces = [node for node in report["nodes"] if node["node"] == "model::interface"]
    assert all(node["properties"] == {} for node in interfaces)
    assert sorted(node["remove"] for node in interfaces) == [[], ["name"]]


def test_conditional_emissions_are_explained(flat):
    def change(data):
        mapping = data["mappings"]["interface_rows"]
        mapping["nodes"]["interface"]["when_present"] = {"path": "row.keep"}
        mapping["relationships"]["device_interface"]["when_present"] = {"path": "row.keep"}

    edit(flat, "model.yaml", change)
    compiled, rows, context = stored(flat)
    report = preview(compiled, rows, context).report()
    assert len(report["nodes"]) == 1 and not report["relationships"]
    assert len(report["suppressed"]) == 4


def test_cardinality_violation_is_detected(flat):
    compiled, rows, context = stored(flat)
    extra = copy.deepcopy(rows["model::interfaces"][0])
    extra["device"] = {"id": "another-device", "name": "another"}
    rows["model::interfaces"].append(extra)
    with pytest.raises(PreviewError) as caught:
        preview(compiled, rows, context)
    assert caught.value.diagnostic["code"] == "CARDINALITY_VIOLATION"


def test_scope_and_source_instance_isolate_identity(flat):
    compiled, rows, context = stored(flat)
    original = preview(compiled, rows, context).report()["nodes"]
    context["graph_scope_id"] = "other"
    other = preview(compiled, rows, context).report()["nodes"]
    assert {n["key"] for n in original}.isdisjoint(n["key"] for n in other)
    context["graph_scope_id"] = "fixture-infrastructure"
    context["source_instances"]["nautobot"] = "other-source"
    assert {n["key"] for n in original}.isdisjoint(
        n["key"] for n in preview(compiled, rows, context).report()["nodes"]
    )


@pytest.mark.parametrize(
    "op,value,expected",
    [
        ("trim", " X ", "X"),
        ("lower", "ABC", "abc"),
        ("upper", "abc", "ABC"),
        ("uuid", "00000000000040008000000000000001", "00000000-0000-4000-8000-000000000001"),
        ("mac", "AABB.CCDD.EEFF", "aa:bb:cc:dd:ee:ff"),
        ("mac", "AA-BB-CC-DD-EE-FF", "aa:bb:cc:dd:ee:ff"),
        ("ip_host", "2001:0db8::1/64", "2001:db8::1"),
        ("integer", "-42", -42),
        ("boolean", "FALSE", False),
        ("datetime_utc", "2026-01-02T03:00:00+03:00", "2026-01-02T00:00:00Z"),
    ],
)
def test_normalization_goldens(op, value, expected):
    assert transform(value, op) == expected


@pytest.mark.parametrize(
    "op,value",
    [
        ("integer", True),
        ("integer", 1.5),
        ("boolean", 1),
        ("mac", "aa:bb-cc:dd:ee:ff"),
        ("mac", "invalid"),
        ("ip_host", "999.0.0.1"),
        ("ip_host", "fe80::1%eth0"),
        ("datetime_utc", "2026-01-02T00:00:00"),
    ],
)
def test_invalid_normalization_rejected(op, value):
    with pytest.raises(ValueFault):
        transform(value, op)


def test_missing_null_and_strict_types_are_distinct():
    assert evaluate({"path": "row.absent", "transforms": [{"op": "lower"}]}, {"row": {}}) is MISSING
    assert (
        evaluate({"path": "row.value", "transforms": [{"op": "lower"}]}, {"row": {"value": None}})
        is None
    )
    for value, descriptor in [
        (True, {"type": "integer"}),
        ([1, None], {"type": "list", "items": "integer"}),
        (float("inf"), {"type": "float"}),
        ("2026-02-30", {"type": "date"}),
        (2**63, {"type": "integer"}),
        ("\ud800", {"type": "string"}),
    ]:
        with pytest.raises(ValueFault):
            property_value(value, descriptor)
    assert property_value(-0.0, {"type": "float"}) == 0.0


def test_modular_mac_augmentation_resolves_after_owner_emission(project):
    compiled = compile_model(project / "project.yaml")
    core = json.loads((project / "modules/core_inventory/fixtures/interfaces.json").read_text())[
        "data"
    ]["interfaces"]
    rows = {
        "core_inventory::interfaces": core,
        "acme_mac::mac_assignments": [
            {
                "interface": {"id": core[0]["id"]},
                "inventory_id": "synthetic",
                "address": "AABB.CCDD.EEFF",
            },
            {
                "interface": {"id": core[0]["id"]},
                "inventory_id": "synthetic",
                "address": "aa:bb:cc:dd:ee:ff",
            },
        ],
    }
    context = {"graph_scope_id": "demo", "source_instances": {"nautobot": "demo"}}
    report = preview(compiled, rows, context).report()
    assert len(report["nodes"]) == 4 and len(report["relationships"]) == 3
    mac = next(n for n in report["nodes"] if n["node"] == "acme_mac::mac_address")
    assert mac["identity"] == {"address": "aa:bb:cc:dd:ee:ff"}
    rows["core_inventory::interfaces"] = []
    with pytest.raises(PreviewError, match="augmentation"):
        preview(compiled, rows, context)


def test_expansion_and_work_limits(flat, monkeypatch):
    edit(
        flat,
        "model.yaml",
        lambda d: d["mappings"]["interface_rows"].update(
            for_each=[{"as": "item", "path": "row.items"}]
        ),
    )
    compiled, rows, context = stored(flat)
    rows["model::interfaces"][0]["items"] = list(range(1001))
    with pytest.raises(PreviewError) as caught:
        preview(compiled, rows, context)
    assert caught.value.diagnostic["code"] == "PREVIEW_LIMIT"
    monkeypatch.setattr("graph_engine.preview.MAX_WORK", 1)
    rows["model::interfaces"][0]["items"] = [1]
    with pytest.raises(PreviewError, match="work units"):
        preview(compiled, rows, context)


def test_static_transform_chain_and_flat_reference_diagnostics(flat):
    edit(
        flat,
        "model.yaml",
        lambda d: d["mappings"]["interface_rows"]["nodes"]["interface"]["properties"].update(
            name={"path": "row.name", "transforms": [{"op": "integer"}, {"op": "lower"}]}
        ),
    )
    with pytest.raises(ProjectError) as caught:
        compile_model(flat / "model.yaml")
    assert caught.value.diagnostic["code"] == "TRANSFORM_TYPE"
    assert caught.value.diagnostic["path"].startswith("/mappings/interface_rows")


def test_locked_compile_reuses_cache_read_only(project, tmp_path):
    resolve_modules(project / "project.yaml", tmp_path / "cache")
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    before = hashes(project)
    compiled = compile_model(project / "project.yaml", locked=True, cache=tmp_path / "cache")
    assert compiled.locked and hashes(project) == before


def test_fixture_integrity_is_a_harness_failure(flat):
    edit(
        flat,
        "tests/datasets/core/manifest.yaml",
        lambda d: d["datasets"]["interfaces"].update(query_sha256="0" * 64),
    )
    compiled = compile_model(flat / "model.yaml")
    with pytest.raises(ProjectError) as caught:
        load_dataset(compiled, flat / "model.yaml", "tests/datasets/core/manifest.yaml")
    assert caught.value.diagnostic["code"] == "FIXTURE_QUERY_MISMATCH"


def test_cli_preview_and_compile(flat, capsys):
    assert main(["compile", "--model", str(flat / "model.yaml")]) == 0
    assert json.loads(capsys.readouterr().out)["ir_version"] == "ngm-preview-ir/v1alpha1"
    assert (
        main(
            [
                "preview",
                "--model",
                str(flat / "model.yaml"),
                "--dataset",
                "tests/datasets/core/manifest.yaml",
            ]
        )
        == 0
    )
    assert len(json.loads(capsys.readouterr().out)["nodes"]) == 3


def test_query_digest_binds_bytes_independently_of_locator(flat):
    first = compile_model(flat / "model.yaml")
    query = flat / "queries/interfaces.graphql"
    moved = flat / "queries/renamed.graphql"
    query.rename(moved)
    edit(
        flat,
        "model.yaml",
        lambda d: d["datasets"]["interfaces"].update(query="queries/renamed.graphql"),
    )
    relocated = compile_model(flat / "model.yaml")
    assert first.semantic_digest == relocated.semantic_digest
    moved.write_text(moved.read_text() + "\n# changed query contract bytes\n")
    assert relocated.semantic_digest != compile_model(flat / "model.yaml").semantic_digest


def test_literal_fanout_is_bounded_before_graph_serialization(flat):
    edit(
        flat,
        "model.yaml",
        lambda d: d["mappings"]["interface_rows"]["nodes"]["interface"]["properties"].update(
            name={"literal": "x" * 65536}
        ),
    )
    compiled, rows, context = stored(flat)
    record = rows["model::interfaces"][0]
    rows["model::interfaces"] = [{**record, "id": str(index)} for index in range(300)]
    with pytest.raises(PreviewError, match="byte budget") as caught:
        preview(compiled, rows, context)
    assert caught.value.diagnostic["code"] == "PREVIEW_LIMIT"


@pytest.mark.parametrize("format", ["records_jsonl", "graphql_pages"])
def test_nonobject_stored_records_are_harness_errors(flat, format):
    raw = b"null\n" if format == "records_jsonl" else b'{"data":{"interfaces":[null]}}'
    (flat / "fixtures/bad.json").write_bytes(raw)
    edit(
        flat,
        "tests/datasets/core/manifest.yaml",
        lambda d: d["datasets"]["interfaces"].update(
            format=format,
            record_count=1,
            files=[{"path": "fixtures/bad.json", "sha256": hashlib.sha256(raw).hexdigest()}],
        ),
    )
    compiled = compile_model(flat / "model.yaml")
    with pytest.raises(ProjectError) as caught:
        load_dataset(compiled, flat / "model.yaml", "tests/datasets/core/manifest.yaml")
    assert caught.value.diagnostic["code"] == "FIXTURE_RECORD_SHAPE"


def test_repeated_fixture_file_bytes_are_bounded(flat):
    record = json.loads((flat / "fixtures/interfaces.json").read_text())["data"]["interfaces"][0]
    record["unused_padding"] = "x" * 600000
    raw = json.dumps({"data": {"interfaces": [record]}}).encode()
    (flat / "fixtures/repeated.json").write_bytes(raw)
    entry = {"path": "fixtures/repeated.json", "sha256": hashlib.sha256(raw).hexdigest()}
    edit(
        flat,
        "tests/datasets/core/manifest.yaml",
        lambda d: d["datasets"]["interfaces"].update(
            record_count=32, files=[dict(entry) for _ in range(32)]
        ),
    )
    compiled = compile_model(flat / "model.yaml")
    with pytest.raises(ProjectError, match="consumption"):
        load_dataset(compiled, flat / "model.yaml", "tests/datasets/core/manifest.yaml")


def test_final_conformance_errors_retain_yaml_origin(flat):
    compiled, rows, context = stored(flat)
    for row in rows["model::interfaces"]:
        del row["device"]["name"]
    with pytest.raises(PreviewError) as caught:
        preview(compiled, rows, context)
    diagnostic = caught.value.diagnostic
    assert diagnostic["code"] == "PROPERTY_REQUIRED"
    assert diagnostic["file"] == "model.yaml"
    assert diagnostic["yaml_path"] == "/mappings/interface_rows/nodes/device"
    assert diagnostic["line"] > 1


@pytest.mark.parametrize("override", ["node", "reference"])
def test_fixture_source_overrides_require_verified_bindings(flat, override):
    def change(data):
        data["sources"]["second"] = {"adapter": "nautobot_graphql"}
        mapping = data["mappings"]["interface_rows"]
        if override == "node":
            mapping["nodes"]["device"]["source"] = "second"
        else:
            mapping["relationships"]["device_interface"]["from"] = {
                "node": "device",
                "source": "second",
                "identity": {"id": {"path": "row.device.id"}},
            }

    edit(flat, "model.yaml", change)
    compiled = compile_model(flat / "model.yaml")
    with pytest.raises(ProjectError) as caught:
        load_dataset(compiled, flat / "model.yaml", "tests/datasets/core/manifest.yaml")
    assert caught.value.diagnostic["code"] == "FIXTURE_CONTEXT"
