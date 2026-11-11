"""Bundled schemas and explicitly typed module references; never fetch remote schemas."""

import copy
import json
from functools import lru_cache
from importlib.resources import files

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

KINDS = {
    "GraphModelLock": "graphmodel-lock-v1alpha1.schema.json",
    "GraphModel": "graphmodel-v1alpha1.schema.json",
    "GraphDataset": "graphdataset-v1alpha1.schema.json",
    "GraphTestSuite": "graphtest-suite-v1alpha1.schema.json",
    "ExpectedGraph": "expected-graph-v1alpha1.schema.json",
    "GraphProject": "graphproject-v1alpha1.schema.json",
    "GraphModule": "graphmodule-v1alpha1.schema.json",
}
SECTIONS = ("datasets", "nodes", "relationships", "mappings", "views")
LOCAL_ID = r"^[a-z][a-z0-9_]*(?![\s\S])"
REFERENCE_ID = r"^(?:[a-z][a-z0-9_]*::)?[a-z][a-z0-9_]*(?![\s\S])"


def _exact_identifier_patterns(schema):
    """A terminal dollar allows a final newline; module identifiers require the true end."""
    if isinstance(schema, dict):
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and pattern.startswith("^") and pattern.endswith("$"):
            schema["pattern"] = pattern[:-1] + r"(?![\s\S])"
        for value in schema.values():
            _exact_identifier_patterns(value)
    elif isinstance(schema, list):
        for value in schema:
            _exact_identifier_patterns(value)


@lru_cache
def _bundled():
    schemas = {
        kind: json.loads(files("graph_engine.resources").joinpath("schemas", filename).read_text())
        for kind, filename in KINDS.items()
    }
    # Registry's default retrieval refuses unknown resources; no URL/file resolver is installed.
    registry = Registry().with_resources(
        (schema.get("$id", f"urn:ngm:bundled:{kind}"), Resource.from_contents(schema))
        for kind, schema in schemas.items()
    )
    return schemas, registry


def validator(kind: str) -> Draft202012Validator:
    schemas, registry = _bundled()
    return Draft202012Validator(schemas[kind], registry=registry)


@lru_cache
def fragment_validator(section: str) -> Draft202012Validator:
    """Reuse the flat descriptors, widening only known definition-reference fields."""
    definitions = copy.deepcopy(_bundled()[0]["GraphModel"]["$defs"])
    _exact_identifier_patterns(definitions)
    reference = {"type": "string", "pattern": REFERENCE_ID}
    for definition, field in (
        ("relationship", "from"),
        ("relationship", "to"),
        ("node_emit", "node"),
        ("rel_emit", "relationship"),
        ("mapping", "dataset"),
    ):
        definitions[definition]["properties"][field] = reference
    definitions["endpoint"]["oneOf"][1]["properties"]["node"] = reference
    for field in ("nodes", "relationships"):
        definitions["view"]["properties"][field]["items"] = reference
    definitions["property_extension"] = {
        "type": "object",
        "required": ["target", "properties"],
        "properties": {
            "target": reference,
            "properties": {"$ref": "#/$defs/properties", "minProperties": 1},
        },
        "additionalProperties": False,
    }
    definition = {
        "datasets": "dataset",
        "nodes": "node",
        "relationships": "relationship",
        "mappings": "mapping",
        "views": "view",
        "property_extensions": "property_extension",
    }[section]
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "propertyNames": {"pattern": LOCAL_ID},
        "additionalProperties": {"$ref": f"#/$defs/{definition}"},
        "$defs": definitions,
    }
    return Draft202012Validator(schema, registry=_bundled()[1])
