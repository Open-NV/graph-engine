"""Input boundaries and the packaged document contracts."""

import json
from importlib.resources import as_file, files

import pytest

from graph_engine.validation import (
    MAX_BYTES,
    MAX_DIAGNOSTICS,
    MAX_MAPPING_ENTRIES,
    MAX_SEQUENCE_ITEMS,
    DocumentError,
    parse_document,
    validate_document,
)


@pytest.mark.parametrize(
    "relative_path",
    [
        "model.yaml",
        "tests/suite.yaml",
        "tests/datasets/core/manifest.yaml",
        "tests/datasets/duplicate-row/manifest.yaml",
        "tests/datasets/missing-device/manifest.yaml",
        "tests/expected/core.graph.json",
    ],
)
def test_bundled_documents_satisfy_structural_contract(relative_path):
    resource = files("graph_engine.resources").joinpath("demo", "core", relative_path)
    with as_file(resource) as path:
        assert validate_document(path) == []


@pytest.mark.parametrize(
    "raw",
    [
        b"kind: GraphModel\nkind: GraphDataset\n",
        b"example: &repeat [1, 2]\ncopy: *repeat\n",
        b"example: .nan\n",
        b"example: .inf\n",
        b"example: 2026-01-01\n",
        b"1: example\n",
        b"!!python/object/apply:os.system ['false']",
        b"example: \xff",
        b"[" * 65 + b"0" + b"]" * 65,
        b"x" * (MAX_BYTES + 1),
    ],
)
def test_rejects_ambiguous_unsafe_or_unbounded_input(raw):
    with pytest.raises(DocumentError):
        parse_document(raw)


@pytest.mark.parametrize("kind", [None, [], {}, "GraphModelLock", "unknown"])
def test_invalid_kind_is_a_document_error(tmp_path, kind):
    path = tmp_path / "model.json"
    path.write_text(json.dumps({"kind": kind}))
    with pytest.raises(DocumentError, match="Unsupported document kind"):
        validate_document(path)


def test_validation_preserves_authored_bytes_and_omits_values(tmp_path):
    resource = files("graph_engine.resources").joinpath("demo", "core", "model.yaml")
    document = parse_document(resource.read_bytes())
    document["metadata"]["version"] = ["private-value-must-not-be-echoed"]
    path = tmp_path / "model.json"
    original = json.dumps(document).encode()
    path.write_bytes(original)
    errors = validate_document(path)
    assert any(error["path"] == "/metadata/version" for error in errors)
    assert "private-value-must-not-be-echoed" not in json.dumps(errors)
    assert path.read_bytes() == original


def test_nested_duplicate_keys_rejected():
    with pytest.raises(DocumentError, match="Duplicate key"):
        parse_document(b"properties:\n  name: first\n  name: second\n")


def test_json_numbers_and_quoted_values_keep_their_types():
    assert parse_document(b'{"number":1e3,"string":"1e3"}') == {
        "number": 1000,
        "string": "1e3",
    }


@pytest.mark.parametrize(
    "raw",
    [b'{"kind":"first","kind":"second"}', b'{"number":NaN}', b'{"number":1e400}'],
)
def test_json_path_retains_duplicate_and_nonfinite_rejection(raw):
    with pytest.raises(DocumentError):
        parse_document(raw)


def test_large_shallow_unique_items_rejected_before_schema_evaluation(tmp_path):
    model = parse_document(
        files("graph_engine.resources").joinpath("demo", "core", "model.yaml").read_bytes()
    )
    model["mappings"]["interface_rows"]["for_each"] = [
        {"path": f"row.v{i}", "as": f"v{i}"} for i in range(10_000)
    ]
    raw = json.dumps(model, separators=(",", ":")).encode()
    assert len(raw) < MAX_BYTES
    path = tmp_path / "wide-model.json"
    path.write_bytes(raw)
    with pytest.raises(DocumentError, match="Sequence exceeds"):
        validate_document(path)


def test_sequence_boundary_and_mapping_budget():
    assert len(parse_document(json.dumps([0] * MAX_SEQUENCE_ITEMS).encode())) == MAX_SEQUENCE_ITEMS
    with pytest.raises(DocumentError, match="Mapping exceeds"):
        parse_document(json.dumps({str(i): 0 for i in range(MAX_MAPPING_ENTRIES + 1)}).encode())


def test_total_event_budget_limits_many_small_collections():
    raw = json.dumps({str(i): list(range(64)) for i in range(500)}).encode()
    with pytest.raises(DocumentError, match="parser-event limit"):
        parse_document(raw)


def test_diagnostic_accumulation_is_capped_and_explicit(tmp_path):
    model = parse_document(
        files("graph_engine.resources").joinpath("demo", "core", "model.yaml").read_bytes()
    )
    model["schema"]["nodes"] = {
        f"bad{i}": {"labels": [i], "identity": {}, "properties": {}} for i in range(150)
    }
    path = tmp_path / "invalid-model.json"
    path.write_text(json.dumps(model))
    diagnostics = validate_document(path)
    assert len(diagnostics) == MAX_DIAGNOSTICS + 1
    assert diagnostics[-1]["code"] == "DIAGNOSTICS_TRUNCATED"
