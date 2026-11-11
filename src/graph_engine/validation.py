"""Bounded, offline structural validation; no compilation or source access."""

import json
from importlib.resources import files
from itertools import islice
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

MAX_BYTES = 1_048_576
MAX_DEPTH = 64
MAX_SEQUENCE_ITEMS = 512
MAX_MAPPING_ENTRIES = 1024
MAX_EVENTS = 20_000
MAX_DIAGNOSTICS = 100
KINDS = {
    "GraphModel": "graphmodel-v1alpha1.schema.json",
    "GraphDataset": "graphdataset-v1alpha1.schema.json",
    "GraphTestSuite": "graphtest-suite-v1alpha1.schema.json",
    "ExpectedGraph": "expected-graph-v1alpha1.schema.json",
}


class DocumentError(ValueError):
    """An input cannot be processed as a supported bounded document."""


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise DocumentError("Mapping keys must be strings")
            if key in mapping:
                raise DocumentError(f"Duplicate key at line {key_node.start_mark.line + 1}")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def _json_mapping(pairs):
    mapping = {}
    for key, value in pairs:
        if key in mapping:
            raise DocumentError("Duplicate JSON object key")
        mapping[key] = value
    return mapping


def parse_document(raw: bytes):
    if len(raw) > MAX_BYTES:
        raise DocumentError("Document exceeds the 1 MiB input limit")
    try:
        text = raw.decode("utf-8")
        containers = []
        node_events = (yaml.ScalarEvent, yaml.MappingStartEvent, yaml.SequenceStartEvent)
        for event_count, event in enumerate(yaml.parse(text, Loader=StrictLoader), start=1):
            if event_count > MAX_EVENTS:
                raise DocumentError("Document exceeds the 20,000 parser-event limit")
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
                raise DocumentError("YAML anchors and aliases are unsupported")
            if containers and isinstance(event, node_events):
                container = containers[-1]
                container[0] += 1
                if container[0] > container[1]:
                    raise DocumentError(container[2])
            if isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                if isinstance(event, yaml.MappingStartEvent):
                    containers.append(
                        [0, MAX_MAPPING_ENTRIES * 2, "Mapping exceeds the 1,024-entry limit"]
                    )
                else:
                    containers.append(
                        [0, MAX_SEQUENCE_ITEMS, "Sequence exceeds the 512-item limit"]
                    )
                if len(containers) > MAX_DEPTH:
                    raise DocumentError("Document nesting exceeds 64 levels")
            elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                containers.pop()
        try:
            # JSON exponent numbers have different resolution from PyYAML scalars.
            document = json.loads(text, object_pairs_hook=_json_mapping)
        except json.JSONDecodeError:
            document = yaml.load(text, Loader=StrictLoader)
        # Reject values outside the JSON-compatible contract, including NaN and YAML dates.
        json.dumps(document, allow_nan=False)
        return document
    except (UnicodeError, yaml.YAMLError, TypeError, ValueError) as exc:
        if isinstance(exc, DocumentError):
            raise
        raise DocumentError("Invalid UTF-8 YAML/JSON document or unsupported value") from exc


def validate_document(path: Path) -> list[dict[str, str]]:
    with path.open("rb") as stream:
        document = parse_document(stream.read(MAX_BYTES + 1))
    kind = document.get("kind") if isinstance(document, dict) else None
    if not isinstance(kind, str) or kind not in KINDS:
        raise DocumentError("Unsupported document kind; modular manifests are not implemented")
    schema = json.loads(
        files("graph_engine.resources").joinpath("schemas", KINDS[kind]).read_text(encoding="utf-8")
    )
    errors = list(islice(Draft202012Validator(schema).iter_errors(document), MAX_DIAGNOSTICS + 1))
    diagnostics = [
        {
            "code": "SCHEMA_INVALID",
            "path": "/" + "/".join(map(str, error.absolute_path)),
            # Do not echo user-supplied values or entire input rows.
            "message": f"Constraint failed: {error.validator}",
        }
        for error in errors[:MAX_DIAGNOSTICS]
    ]
    if len(errors) > MAX_DIAGNOSTICS:
        diagnostics.append(
            {
                "code": "DIAGNOSTICS_TRUNCATED",
                "path": "/",
                "message": "More than 100 structural errors; fix reported errors and rerun",
            }
        )
    return diagnostics
