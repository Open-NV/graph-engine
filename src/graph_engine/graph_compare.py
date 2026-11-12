"""Independently authored expected graphs and bounded business-state comparisons."""

import hashlib
import json
from collections import Counter

from .compiler import canonical
from .expressions import ValueFault, property_value
from .fixture_input import resolve_id
from .preview import key, node_key


class Expectations:
    def __init__(self, compiled, context, owner, document):
        self.compiled, self.context, self.owner, self.document = compiled, context, owner, document
        self.model = json.loads(compiled.model_json)
        self.nodes = {node.id: node for node in compiled.nodes}

    def resolve(self, name, section):
        return resolve_id(name, section, self.model, self.owner, self.document, ())

    def selector(self, value):
        node_id = self.resolve(value["node"], "nodes")
        node = self.nodes[node_id]
        source = value.get("source")
        if node.identity.strategy == "source_record":
            if (
                source not in self.model["sources"]
                or source not in self.context["source_instances"]
            ):
                self.document.fail(
                    "EXPECTED_SOURCE",
                    (),
                    "Source-record selectors require a declared fixture source",
                )
            instance = self.context["source_instances"][source]
        else:
            if source is not None:
                self.document.fail(
                    "EXPECTED_SOURCE", (), "Composite selectors cannot override source"
                )
            instance = None
        try:
            identity_key = node_key(
                node, value["identity"], self.context["graph_scope_id"], instance
            )
        except ValueFault:
            self.document.fail(
                "EXPECTED_IDENTITY", (), "Selector identity does not match declared components"
            )
        return identity_key, node_id

    def property(self, node_id, name, value, section="nodes"):
        descriptors = self.model[section][node_id]["properties"]
        if name not in descriptors:
            self.document.fail("EXPECTED_PROPERTY", (), "Expected property is not declared")
        try:
            normalized = property_value(value, descriptors[name])
            if canonical(normalized) != canonical(value):
                raise ValueFault("Noncanonical expectation")
        except ValueFault:
            self.document.fail(
                "EXPECTED_PROPERTY",
                (),
                "Expected property must have its declared canonical type/value",
            )
        return value

    def graph(self, document):
        original = self.document
        self.document = document
        nodes, edges, refs, keys = [], [], {}, set()
        try:
            for value in document.data["nodes"]:
                identity_key, node_id = self.selector(value)
                if value["ref"] in refs or identity_key in keys:
                    document.fail(
                        "EXPECTED_DUPLICATE",
                        (),
                        "Expected refs and entity identities must be unique",
                    )
                refs[value["ref"]] = (identity_key, node_id)
                keys.add(identity_key)
                if sorted(value["labels"]) != list(self.nodes[node_id].labels):
                    document.fail(
                        "EXPECTED_LABELS", (), "Expected labels must match the declared type"
                    )
                properties = {
                    name: self.property(node_id, name, item)
                    for name, item in value["properties"].items()
                }
                nodes.append(
                    {
                        "key": identity_key,
                        "node": node_id,
                        "labels": sorted(value["labels"]),
                        "properties": properties,
                    }
                )
            keys.clear()
            for value in document.data["relationships"]:
                edge_id = self.resolve(value["relationship"], "relationships")
                definition = self.model["relationships"][edge_id]
                if value["from"] not in refs or value["to"] not in refs:
                    document.fail(
                        "EXPECTED_ENDPOINT",
                        (),
                        "Expected edge endpoints must reference expected nodes",
                    )
                start, end = refs[value["from"]], refs[value["to"]]
                if (start[1], end[1]) != (definition["from"], definition["to"]):
                    document.fail(
                        "EXPECTED_ENDPOINT",
                        (),
                        "Expected edge endpoint types do not match definition",
                    )
                fields = definition["identity"].get("fields", [])
                identity = value["identity"]
                if set(identity) != set(fields) or any(
                    not isinstance(identity[name], str) or not identity[name].strip()
                    for name in fields
                ):
                    document.fail(
                        "EXPECTED_IDENTITY",
                        (),
                        "Edge discriminator fields must match the definition",
                    )
                try:
                    identity_key = key(
                        [
                            "ngm-rel-v1",
                            self.context["graph_scope_id"],
                            edge_id,
                            start[0],
                            end[0],
                            *[identity[name] for name in fields],
                        ]
                    )
                except ValueFault:
                    document.fail("EXPECTED_IDENTITY", (), "Edge identity must be valid UTF-8")
                if identity_key in keys:
                    document.fail(
                        "EXPECTED_DUPLICATE", (), "Expected edge identities must be unique"
                    )
                keys.add(identity_key)
                properties = {
                    name: self.property(edge_id, name, item, "relationships")
                    for name, item in value["properties"].items()
                }
                edges.append(
                    {
                        "key": identity_key,
                        "relationship": edge_id,
                        "type": definition["type"],
                        "from": start[0],
                        "to": end[0],
                        "properties": properties,
                    }
                )
            return {"nodes": nodes, "relationships": edges}
        finally:
            self.document = original


def compare_graphs(expected, actual, match="exact"):
    details, count = [], 0
    ignored = {"nodes": 0, "relationships": 0, "properties": 0}

    def difference(section, identity_key, field, expected_value, actual_value):
        nonlocal count
        count += 1
        if len(details) >= 100:
            return

        def display(value):
            text = canonical(value)
            return (
                value
                if len(text) <= 512
                else {
                    "sha256": hashlib.sha256(text.encode()).hexdigest(),
                    "preview": text[:160],
                    "characters": len(text),
                }
            )

        details.append(
            {
                "kind": section,
                "key": identity_key,
                "field": field
                if len(field) <= 256
                else field[:160] + "...sha256=" + hashlib.sha256(field.encode()).hexdigest(),
                "expected": display(expected_value),
                "actual": display(actual_value),
            }
        )

    for section, fields in (
        ("nodes", ("node", "labels")),
        ("relationships", ("relationship", "type", "from", "to")),
    ):
        expected_by_key = {entity["key"]: entity for entity in expected[section]}
        actual_by_key = {entity["key"]: entity for entity in actual[section]}
        for identity_key, multiplicity in Counter(
            entity["key"] for entity in actual[section]
        ).items():
            if multiplicity != 1:
                difference(section, identity_key, "multiplicity", 1, multiplicity)
        for identity_key in sorted(expected_by_key.keys() - actual_by_key.keys()):
            difference(section, identity_key, "missing", expected_by_key[identity_key], None)
        extra = actual_by_key.keys() - expected_by_key.keys()
        if match == "exact":
            for identity_key in sorted(extra):
                difference(section, identity_key, "unexpected", None, actual_by_key[identity_key])
        else:
            ignored[section] += len(extra)
        for identity_key in sorted(expected_by_key.keys() & actual_by_key.keys()):
            left, right = expected_by_key[identity_key], actual_by_key[identity_key]
            for field in fields:
                if canonical(left[field]) != canonical(right[field]):
                    difference(section, identity_key, field, left[field], right[field])
            for name in sorted(left["properties"].keys() | right["properties"].keys()):
                if name not in left["properties"] and match == "subgraph":
                    ignored["properties"] += 1
                    continue
                if (
                    name not in left["properties"]
                    or name not in right["properties"]
                    or canonical(left["properties"].get(name))
                    != canonical(right["properties"].get(name))
                ):
                    difference(
                        section,
                        identity_key,
                        "properties/" + name,
                        left["properties"].get(name),
                        right["properties"].get(name),
                    )
    return {
        "match": match,
        "difference_count": count,
        "differences": details,
        "truncated": count > len(details),
        "ignored": ignored,
    }
