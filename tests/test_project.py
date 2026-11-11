"""Modular composition, source ownership, failure diagnostics, and preservation."""

import copy
import csv
import hashlib
import json
import os
import shutil
import sys
from importlib.resources import files

import pytest
import yaml

from graph_engine.cli import main
from graph_engine.project import load_project
from graph_engine.project_files import ProjectError
from graph_engine.schemas import KINDS, fragment_validator, validator
from graph_engine.validation import validate_document


@pytest.fixture
def project(tmp_path):
    source = files("graph_engine.resources").joinpath("demo", "modular")
    shutil.copytree(str(source), tmp_path / "project")
    return tmp_path / "project"


def edit(project, relative, mutate):
    path = project / relative
    data = yaml.safe_load(path.read_text())
    mutate(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def hashes(project):
    return {
        str(path.relative_to(project)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in project.rglob("*")
        if path.is_file()
    }


def expect_error(project, code):
    before = hashes(project)
    with pytest.raises(ProjectError) as caught:
        load_project(project / "project.yaml")
    assert caught.value.diagnostic["code"] == code, caught.value.diagnostic
    assert hashes(project) == before
    assert caught.value.diagnostic["line"] >= 1
    assert caught.value.diagnostic["column"] >= 1
    return caught.value.diagnostic


def test_composes_core_and_custom_mac_without_writing_sources(project):
    before = hashes(project)
    result = load_project(project / "project.yaml")
    assert hashes(project) == before
    assert result.report()["definitions"] == {
        "datasets": 2,
        "nodes": 3,
        "relationships": 2,
        "mappings": 2,
        "views": 2,
    }
    assert set(result.model["nodes"]) == {
        "core_inventory::device",
        "core_inventory::interface",
        "acme_mac::mac_address",
    }
    relationship = result.model["relationships"]["acme_mac::has_mac"]
    assert (relationship["from"], relationship["to"]) == (
        "core_inventory::interface",
        "acme_mac::mac_address",
    )
    assert result.model["property_owners"]["core_inventory::interface"] == {
        "name": "core_inventory",
        "acme_mac_inventory_id": "acme_mac",
    }
    assert (
        result.model["nodes"]["core_inventory::interface"]["identity"]["namespace"]
        == "dcim.interface"
    )
    assert not result.report()["locked"] and not result.report()["release_ready"]
    assert result.source_map["nodes/acme_mac::mac_address"]["file"] == "modules/acme_mac/nodes.yaml"
    assert not any(str(project) in row["path"] for row in result.files)
    assert not (project / "model-lock.yaml").exists()


def test_reordering_and_relocating_modules_preserves_model_and_source_bytes(project, tmp_path):
    first = load_project(project / "project.yaml")
    nodes = project / "modules/core_inventory/nodes.yaml"
    definitions = yaml.safe_load(nodes.read_text())
    nodes.write_text(yaml.safe_dump({"interface": definitions["interface"]}))
    (nodes.parent / "device.yaml").write_text(yaml.safe_dump({"device": definitions["device"]}))
    edit(
        project,
        "modules/core_inventory/module.yaml",
        lambda d: d["files"].update(nodes=["nodes.yaml", "device.yaml"]),
    )
    edit(project, "project.yaml", lambda d: d["modules"].reverse())
    second = load_project(project / "project.yaml")
    assert second.model == first.model
    assert second.model_digest == first.model_digest
    assert second.content_digest != first.content_digest
    other = tmp_path / "elsewhere"
    shutil.copytree(project, other)
    assert load_project(other / "project.yaml").content_digest == second.content_digest


@pytest.mark.parametrize(
    "relative,mutate,code",
    [
        ("project.yaml", lambda d: d.update(unknown=True), "SCHEMA_INVALID"),
        ("project.yaml", lambda d: d.update(apiVersion="graphmodel-project/v99"), "SCHEMA_INVALID"),
        (
            "project.yaml",
            lambda d: d["modules"].append(copy.deepcopy(d["modules"][0])),
            "MODULE_DUPLICATE",
        ),
        ("project.yaml", lambda d: d["requires"].update(engine=">=99"), "ENGINE_VERSION_CONFLICT"),
        ("project.yaml", lambda d: d["requires"].update(engine="*"), "VERSION_RANGE_INVALID"),
        (
            "project.yaml",
            lambda d: d["requires"].update(engine="===custom"),
            "VERSION_RANGE_INVALID",
        ),
        (
            "modules/acme_mac/module.yaml",
            lambda d: d["metadata"].update(id="wrong"),
            "MODULE_ID_MISMATCH",
        ),
        (
            "modules/acme_mac/module.yaml",
            lambda d: d["metadata"].update(version="invalid"),
            "VERSION_INVALID",
        ),
        (
            "modules/acme_mac/module.yaml",
            lambda d: d["requires"]["modules"].update(missing=">=0.1"),
            "MODULE_MISSING",
        ),
        (
            "modules/acme_mac/module.yaml",
            lambda d: d["requires"]["modules"].update(core_inventory=">=1"),
            "MODULE_VERSION_CONFLICT",
        ),
        (
            "modules/core_inventory/module.yaml",
            lambda d: d["requires"]["modules"].update(acme_mac=">=0.1"),
            "MODULE_CYCLE",
        ),
        (
            "modules/core_inventory/module.yaml",
            lambda d: d["exports"].update(nodes=["absent"]),
            "EXPORT_UNRESOLVED",
        ),
        (
            "modules/acme_mac/module.yaml",
            lambda d: d["requires"].update(sources=[]),
            "SOURCE_UNDECLARED",
        ),
        (
            "modules/acme_mac/module.yaml",
            lambda d: d["requires"]["modules"].clear(),
            "MODULE_DEPENDENCY_UNDECLARED",
        ),
        (
            "modules/core_inventory/module.yaml",
            lambda d: (d["exports"].update(nodes=["device"]), d.pop("extension_points")),
            "MODULE_NOT_EXPORTED",
        ),
        (
            "modules/core_inventory/module.yaml",
            lambda d: d.pop("extension_points"),
            "EXTENSION_NOT_ALLOWED",
        ),
        (
            "modules/acme_mac/property_extensions.yaml",
            lambda d: d["interface_inventory"]["properties"]["acme_mac_inventory_id"].update(
                required=True
            ),
            "EXTENSION_NOT_ALLOWED",
        ),
        (
            "modules/acme_mac/property_extensions.yaml",
            lambda d: d["interface_inventory"]["properties"].update(
                unprefixed={"type": "string", "description": "invalid"}
            ),
            "EXTENSION_NOT_ALLOWED",
        ),
        (
            "modules/acme_mac/nodes.yaml",
            lambda d: d["mac_address"]["identity"].update(namespace="dcim.interface"),
            "IDENTITY_NAMESPACE_CONFLICT",
        ),
        (
            "modules/acme_mac/relationships.yaml",
            lambda d: d["has_mac"].update(to="missing"),
            "REFERENCE_UNRESOLVED",
        ),
        (
            "modules/acme_mac/relationships.yaml",
            lambda d: d["has_mac"]["cardinality"]["incoming"].update(min=3, max=1),
            "CARDINALITY_INVALID",
        ),
        (
            "modules/acme_mac/relationships.yaml",
            lambda d: d["has_mac"].update(fact="derived"),
            "DERIVED_WRITER_UNSUPPORTED",
        ),
        (
            "modules/acme_mac/views.yaml",
            lambda d: d["addresses"].update(nodes=["mac_address"]),
            "VIEW_ENDPOINT_MISSING",
        ),
        ("modules/acme_mac/views.yaml", lambda d: d["addresses"].update(max_nodes=1), "VIEW_LIMIT"),
        (
            "modules/acme_mac/views.yaml",
            lambda d: d["addresses"]["nodes"].append("acme_mac::mac_address"),
            "VIEW_DUPLICATE",
        ),
        (
            "modules/acme_mac/datasets.yaml",
            lambda d: d["mac_assignments"]["variables"].update(limit=1),
            "PAGINATION_CONFLICT",
        ),
        (
            "modules/core_inventory/nodes.yaml",
            lambda d: d["interface"]["properties"]["name"].update(on_null="remove"),
            "PROPERTY_POLICY_CONFLICT",
        ),
    ],
)
def test_invalid_project_contracts(project, relative, mutate, code):
    edit(project, relative, mutate)
    diagnostic = expect_error(project, code)
    assert diagnostic["file"].endswith(".yaml")


@pytest.mark.parametrize(
    "mutate,code",
    [
        (lambda d: d["assignment_rows"].update(dataset="missing"), "REFERENCE_UNRESOLVED"),
        (
            lambda d: d["assignment_rows"]["nodes"]["mac"]["identity"].update(
                extra={"literal": "x"}
            ),
            "IDENTITY_SHAPE",
        ),
        (
            lambda d: d["assignment_rows"]["nodes"]["mac"].update(source="nautobot"),
            "SOURCE_OVERRIDE_INVALID",
        ),
        (
            lambda d: d["assignment_rows"]["nodes"]["mac"]["properties"].update(
                extra={"literal": "x"}
            ),
            "PROPERTY_UNDECLARED",
        ),
        (
            lambda d: d["assignment_rows"]["nodes"]["interface_metadata"]["properties"].update(
                name={"literal": "bad"}
            ),
            "PROPERTY_OWNER_CONFLICT",
        ),
        (
            lambda d: d["assignment_rows"]["relationships"]["assignment"]["from"].update(
                local="missing"
            ),
            "ENDPOINT_UNRESOLVED",
        ),
        (
            lambda d: d["assignment_rows"]["relationships"]["assignment"]["from"].update(
                local="mac"
            ),
            "ENDPOINT_TYPE_MISMATCH",
        ),
        (
            lambda d: d["assignment_rows"]["nodes"]["mac"]["properties"]["address"].update(
                path="unknown.address"
            ),
            "EXPRESSION_ROOT_UNRESOLVED",
        ),
        (
            lambda d: d["assignment_rows"].update(for_each=[{"path": "row.items", "as": "row"}]),
            "EXPANSION_ALIAS_CONFLICT",
        ),
        (
            lambda d: d["assignment_rows"]["nodes"]["mac"].update(
                when_present={"path": "row.address"}
            ),
            "OPTIONAL_ENDPOINT_UNGUARDED",
        ),
        (
            lambda d: d.update(second=copy.deepcopy(d["assignment_rows"])),
            "PROPERTY_WRITER_CONFLICT",
        ),
    ],
)
def test_mapping_semantic_errors(project, mutate, code):
    edit(project, "modules/acme_mac/mappings.yaml", mutate)
    expect_error(project, code)


def test_reference_qualification_does_not_rewrite_literals_or_query_text(project):
    literal = "core_inventory::interface"
    edit(
        project,
        "modules/acme_mac/mappings.yaml",
        lambda d: d["assignment_rows"]["nodes"]["interface_metadata"]["properties"].update(
            acme_mac_inventory_id={"literal": literal}
        ),
    )
    path = project / "modules/acme_mac/queries/mac_assignments.graphql"
    path.write_text(path.read_text() + f"# literal {literal}\n")
    before = hashes(project)
    result = load_project(project / "project.yaml")
    assert (
        result.model["mappings"]["acme_mac::assignment_rows"]["nodes"]["interface_metadata"][
            "properties"
        ]["acme_mac_inventory_id"]["literal"]
        == literal
    )
    assert hashes(project) == before


def test_duplicate_definitions_across_files_and_precise_location(project):
    core = project / "modules/core_inventory"
    (core / "duplicate.yaml").write_bytes((core / "nodes.yaml").read_bytes())
    edit(
        project,
        "modules/core_inventory/module.yaml",
        lambda d: d["files"]["nodes"].append("duplicate.yaml"),
    )
    diagnostic = expect_error(project, "DEFINITION_DUPLICATE")
    assert diagnostic["path"] in {"/device", "/interface"}
    assert diagnostic["line"] > 1


def test_diamond_dependencies_resolve_one_shared_module(project):
    for name in ("left", "right"):
        folder = project / "modules" / name
        folder.mkdir()
        manifest = {
            "apiVersion": "graphmodel-module/v1alpha1",
            "kind": "GraphModule",
            "metadata": {"id": name, "version": "1.0.0", "description": "diamond branch"},
            "requires": {
                "engine": ">=0.1.0a0,<0.2",
                "modules": {"core_inventory": ">=0.1,<1"},
                "sources": [],
            },
            "exports": {},
            "files": {},
        }
        (folder / "module.yaml").write_text(yaml.safe_dump(manifest))
        edit(
            project,
            "project.yaml",
            lambda d, name=name: d["modules"].append(
                {"id": name, "path": f"modules/{name}/module.yaml"}
            ),
        )
    edit(
        project,
        "modules/acme_mac/module.yaml",
        lambda d: d["requires"]["modules"].update(left=">=1", right=">=1"),
    )
    result = load_project(project / "project.yaml")
    assert len(result.modules) == 4
    assert len(result.model["nodes"]) == 3


def test_nested_dataset_hash_and_path_checks(project):
    raw = project / "modules/core_inventory/fixtures/interfaces.json"
    raw.write_text('{"modified":true}')
    expect_error(project, "DATASET_HASH_MISMATCH")


@pytest.fixture
def captured_schema(project):
    path = project / "modules/core_inventory/fixtures/schema.json"
    path.write_bytes(b'{"schema":"synthetic"}')
    edit(
        project,
        "modules/core_inventory/tests/datasets/core/manifest.yaml",
        lambda d: d["datasets"]["interfaces"].update(
            source_schema_status="captured",
            source_schema_file="fixtures/schema.json",
            source_schema_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        ),
    )
    return path


def test_captured_schema_is_in_the_recorded_closure(project, captured_schema):
    before = hashes(project)
    result = load_project(project / "project.yaml")
    recorded = {entry["path"]: entry["sha256"] for entry in result.files}
    assert (
        recorded["modules/core_inventory/fixtures/schema.json"]
        == hashlib.sha256(captured_schema.read_bytes()).hexdigest()
    )
    assert hashes(project) == before


def test_captured_schema_hash_is_verified(project, captured_schema):
    captured_schema.write_bytes(b'{"schema":"changed"}')
    diagnostic = expect_error(project, "DATASET_HASH_MISMATCH")
    assert diagnostic["path"] == "/datasets/interfaces/source_schema_sha256"


@pytest.mark.parametrize(
    "path,code",
    [("fixtures/missing.json", "FILE_UNAVAILABLE"), ("../../../outside.json", "PATH_INVALID")],
)
def test_captured_schema_paths_are_checked(project, captured_schema, path, code):
    edit(
        project,
        "modules/core_inventory/tests/datasets/core/manifest.yaml",
        lambda d: d["datasets"]["interfaces"].update(source_schema_file=path),
    )
    diagnostic = expect_error(project, code)
    assert diagnostic["path"] == "/datasets/interfaces/source_schema_file"


def test_unhashed_schema_bytes_change_content_digest(project, captured_schema):
    edit(
        project,
        "modules/core_inventory/tests/datasets/core/manifest.yaml",
        lambda d: d["datasets"]["interfaces"].pop("source_schema_sha256"),
    )
    before = load_project(project / "project.yaml")
    captured_schema.write_bytes(b'{"schema":"changed"}')
    after = load_project(project / "project.yaml")
    assert before.content_digest != after.content_digest
    assert before.model_digest == after.model_digest


@pytest.fixture
def oversized_version():
    previous = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(4300)
    try:
        yield "1" * 4301
    finally:
        sys.set_int_max_str_digits(previous)


@pytest.mark.parametrize("module", [False, True])
def test_oversized_versions_return_diagnostics(project, oversized_version, module):
    path = "modules/core_inventory/module.yaml" if module else "project.yaml"
    edit(project, path, lambda d: d["metadata"].update(version=oversized_version))
    expect_error(project, "VERSION_INVALID")


def test_oversized_version_ranges_return_diagnostics(project, oversized_version):
    edit(project, "project.yaml", lambda d: d["requires"].update(engine=f">={oversized_version}"))
    expect_error(project, "VERSION_RANGE_INVALID")


def test_cli_reports_success_failure_and_explicit_locked_refusal(project, capsys):
    assert main(["project", "check", "--project", str(project / "project.yaml")]) == 0
    assert json.loads(capsys.readouterr().out)["phase"] == "composition"
    assert main(["project", "check", "--locked", "--project", str(project / "absent")]) == 2
    assert (
        json.loads(capsys.readouterr().out)["diagnostics"][0]["code"]
        == "LOCK_VALIDATION_UNSUPPORTED"
    )
    edit(
        project, "modules/acme_mac/relationships.yaml", lambda d: d["has_mac"].update(to="missing")
    )
    assert main(["project", "check", "--project", str(project / "project.yaml")]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["diagnostics"][0]["file"] == "modules/acme_mac/relationships.yaml"
    assert report["diagnostics"][0]["path"] == "/has_mac/to"
    assert report["diagnostics"][0]["line"] > 1


def test_structural_schemas_are_valid_and_flat_checks_remain_structural(project):
    for kind in KINDS:
        schema = validator(kind)
        schema.check_schema(schema.schema)
    for section in (
        "nodes",
        "relationships",
        "datasets",
        "mappings",
        "views",
        "property_extensions",
    ):
        schema = fragment_validator(section)
        schema.check_schema(schema.schema)
    assert validate_document(project / "project.yaml") == []
    assert validate_document(project / "modules/acme_mac/module.yaml") == []


def test_no_network_during_modular_check(project, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("offline validation attempted network access")

    monkeypatch.setattr("socket.socket", forbidden)
    assert load_project(project / "project.yaml").report()["valid"]


@pytest.fixture
def installed_pack(project, tmp_path, monkeypatch):
    site = tmp_path / "site"
    package = site / "graph_engine_test_pack"
    shutil.copytree(project / "modules/core_inventory", package / "core")
    (package / "__init__.py").write_text(
        "raise RuntimeError('Model pack code must never be imported')\n"
    )
    metadata = site / "graph_engine_test_pack-1.2.3.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: graph-engine-test-pack\nVersion: 1.2.3\n"
    )
    listed = [path.relative_to(site).as_posix() for path in site.rglob("*") if path.is_file()]
    (metadata / "RECORD").write_text("".join(f"{name},,\n" for name in listed))
    monkeypatch.syspath_prepend(str(site))

    def select(data):
        data["modules"][0] = {
            "id": "core_inventory",
            "distribution": "graph-engine-test-pack",
            "version": ">=1.2,<2",
            "resource": "graph_engine_test_pack/core/module.yaml",
        }

    edit(project, "project.yaml", select)
    return site, metadata


def test_installed_pack_uses_declared_distribution_files_without_import(project, installed_pack):
    before = hashes(project)
    result = load_project(project / "project.yaml")
    assert "graph_engine_test_pack" not in sys.modules
    assert hashes(project) == before
    assert result.modules[1]["origin"]["kind"] == "distribution"
    assert any(
        entry["path"].startswith("distribution:graph-engine-test-pack/") for entry in result.files
    )


def test_installed_resource_must_be_listed_by_selected_distribution(project, installed_pack):
    site, metadata = installed_pack
    record = metadata / "RECORD"
    record.write_text(
        "".join(
            line
            for line in record.read_text().splitlines(keepends=True)
            if "/nodes.yaml" not in line
        )
    )
    expect_error(project, "RESOURCE_NOT_LISTED")


def test_oversized_installed_version_returns_diagnostic(project, installed_pack, oversized_version):
    _, metadata = installed_pack
    (metadata / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: graph-engine-test-pack\nVersion: {oversized_version}\n"
    )
    expect_error(project, "VERSION_INVALID")


def test_malformed_installed_record_returns_diagnostic(project, installed_pack):
    _, metadata = installed_pack
    (metadata / "RECORD").write_text("x" * (csv.field_size_limit() + 1) + ",,\n")
    expect_error(project, "DISTRIBUTION_METADATA_INVALID")


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("version", ">=9", "DISTRIBUTION_VERSION_CONFLICT"),
        ("distribution", "graph-engine-no-such-test-pack", "DISTRIBUTION_MISSING"),
        ("resource", "../outside/module.yaml", "PATH_INVALID"),
    ],
)
def test_installed_pack_rejections(project, installed_pack, field, value, code):
    edit(project, "project.yaml", lambda d: d["modules"][0].update({field: value}))
    expect_error(project, code)


@pytest.mark.parametrize(
    "unsafe",
    [
        "../outside.yaml",
        "/tmp/outside.yaml",
        "C:\\outside.yaml",
        "https://example.invalid/a.yaml",
        "nodes/*.yaml",
        "./nodes.yaml",
        "nested//nodes.yaml",
    ],
)
def test_fragment_paths_cannot_escape_or_expand(project, unsafe):
    edit(project, "modules/acme_mac/module.yaml", lambda d: d["files"].update(nodes=[unsafe]))
    expect_error(project, "PATH_INVALID")


@pytest.mark.parametrize("kind", ["file", "directory"])
def test_symlinks_to_outside_or_inside_roots_are_rejected(project, tmp_path, kind):
    module = project / "modules/acme_mac"
    if kind == "file":
        target = module / "nodes.yaml"
        original = tmp_path / "nodes.yaml"
        target.rename(original)
        target.symlink_to(original)
    else:
        (module / "redirect").symlink_to(module, target_is_directory=True)
        edit(
            project,
            "modules/acme_mac/module.yaml",
            lambda d: d["files"].update(nodes=["redirect/nodes.yaml"]),
        )
    expect_error(project, "FILE_UNAVAILABLE")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO test needs POSIX")
def test_nonregular_file_is_rejected_without_blocking(project):
    path = project / "modules/acme_mac/nodes.yaml"
    path.unlink()
    os.mkfifo(path)
    expect_error(project, "FILE_UNAVAILABLE")


def test_nested_assets_are_confined_to_owning_module(project):
    edit(
        project,
        "modules/core_inventory/tests/datasets/core/manifest.yaml",
        lambda d: d["datasets"]["interfaces"]["files"][0].update(path="../../../secret.json"),
    )
    expect_error(project, "PATH_INVALID")


def test_case_sensitive_file_names_on_all_platforms(project):
    edit(project, "modules/acme_mac/module.yaml", lambda d: d["files"].update(nodes=["NODES.yaml"]))
    expect_error(project, "FILE_UNAVAILABLE")


@pytest.mark.parametrize(
    "budget,value", [("MAX_FILES", 2), ("MAX_TOTAL_BYTES", 1000), ("MAX_DOCUMENT_NODES", 5)]
)
def test_aggregate_resource_budgets_fail_before_composition(project, monkeypatch, budget, value):
    monkeypatch.setattr(f"graph_engine.project_files.{budget}", value)
    expect_error(project, "PROJECT_LIMIT")


def test_oversized_asset_is_rejected(project):
    (project / "overview.md").write_bytes(b"x" * (1_048_576 + 1))
    expect_error(project, "PROJECT_LIMIT")


def test_yaml_aliases_duplicate_keys_and_custom_tags_are_rejected(project):
    path = project / "modules/acme_mac/nodes.yaml"
    for text in (
        "first: &a {}\nsecond: *a\n",
        "item: 1\nitem: 2\n",
        "item: !!python/object/apply:os.system ['false']\n",
    ):
        path.write_text(text)
        expect_error(project, "DOCUMENT_INVALID")


def test_unknown_fragment_property_is_rejected_with_its_file(project):
    edit(
        project,
        "modules/acme_mac/nodes.yaml",
        lambda d: d["mac_address"].update(extra="not permitted"),
    )
    diagnostic = expect_error(project, "SCHEMA_INVALID")
    assert diagnostic["file"] == "modules/acme_mac/nodes.yaml"
    assert diagnostic["path"] == "/mac_address"


def test_lock_is_preserved_and_never_silently_used_for_draft(project):
    (project / "model-lock.yaml").write_text("not a valid lock\n")
    before = hashes(project)
    result = load_project(project / "project.yaml")
    assert "lock_cache" in result.report()["not_checked"]
    assert hashes(project) == before


def test_exported_dataset_reference_resolves_without_rewriting_source(project):
    edit(
        project,
        "modules/core_inventory/module.yaml",
        lambda d: d["exports"].update(datasets=["interfaces"]),
    )
    edit(
        project,
        "modules/acme_mac/mappings.yaml",
        lambda d: d["assignment_rows"].update(dataset="core_inventory::interfaces"),
    )
    before = hashes(project)
    result = load_project(project / "project.yaml")
    assert (
        result.model["mappings"]["acme_mac::assignment_rows"]["dataset"]
        == "core_inventory::interfaces"
    )
    assert hashes(project) == before


def test_required_property_cannot_be_replaced_by_extension(project):
    edit(
        project,
        "modules/core_inventory/nodes.yaml",
        lambda d: d["interface"]["properties"].update(
            acme_mac_inventory_id={"type": "string", "description": "Already owned"}
        ),
    )
    expect_error(project, "PROPERTY_OWNER_CONFLICT")


def test_definition_budget_is_enforced(project, monkeypatch):
    monkeypatch.setattr("graph_engine.project.MAX_DEFINITIONS", 1)
    expect_error(project, "PROJECT_LIMIT")


def test_installed_distribution_requires_file_manifest(project, installed_pack):
    site, metadata = installed_pack
    (metadata / "RECORD").unlink()
    expect_error(project, "DISTRIBUTION_MANIFEST_MISSING")


def test_installed_distribution_invalid_version_is_a_diagnostic(project, installed_pack):
    site, metadata = installed_pack
    path = metadata / "METADATA"
    path.write_text(path.read_text().replace("Version: 1.2.3", "Version: invalid"))
    expect_error(project, "VERSION_INVALID")


@pytest.mark.parametrize(
    "relative,mutate",
    [
        ("modules/acme_mac/nodes.yaml", lambda d: d["mac_address"].update(labels=["MACAddress\n"])),
        ("modules/acme_mac/module.yaml", lambda d: d["metadata"].update(id="acme_mac\n")),
    ],
)
def test_modular_identifiers_cannot_end_in_a_newline(project, relative, mutate):
    edit(project, relative, mutate)
    expect_error(project, "SCHEMA_INVALID")
