"""Bounded, deterministic offline graph intents and row-to-entity provenance."""

import hashlib
import json
from dataclasses import dataclass

from .compiler import canonical
from .expressions import MISSING, ValueFault, evaluate, lookup, property_value

REMOVE = object()
MAX_ROWS = 10_000
MAX_EXPANSIONS = 1_000
MAX_EMISSIONS = 50_000
MAX_WORK = 100_000
MAX_OUTPUT_BYTES = 16 * 1024 * 1024


class PreviewError(ValueError):
    def __init__(self, code, message, *, phase="transform", **context):
        self.diagnostic = {"phase": phase, "code": code, "message": message, **context}
        super().__init__(message)


def key(parts):
    try:
        return hashlib.sha256(
            json.dumps(parts, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
                "utf-8"
            )
        ).hexdigest()
    except UnicodeEncodeError as exc:
        raise ValueFault("Identity must be valid UTF-8") from exc


def node_key(node, identity, scope, source_instance=None):
    fields = ("id",) if node.identity.strategy == "source_record" else node.identity.fields
    if set(identity) != set(fields) or any(
        not isinstance(identity[name], str) or not identity[name].strip() for name in fields
    ):
        raise ValueFault("Identity requires exactly the declared nonempty string components")
    if node.identity.strategy == "source_record":
        if not isinstance(source_instance, str) or not source_instance.strip():
            raise ValueFault("Source instance ID is required")
        parts = [
            "ngm-node-v1",
            scope,
            "source_record",
            source_instance,
            node.identity.namespace,
            identity["id"],
        ]
    else:
        parts = [
            "ngm-node-v1",
            scope,
            "composite",
            node.identity.namespace,
            *[identity[name] for name in fields],
        ]
    return key(parts)


@dataclass(frozen=True)
class PreviewResult:
    graph_json: str
    provenance_json: str
    suppressed_json: str

    def report(self):
        graph = json.loads(self.graph_json)
        return {
            "valid": True,
            "phase": "preview",
            "release_ready": False,
            **graph,
            "graph_digest": key(["ngm-preview-graph-v1", graph]),
            "provenance": json.loads(self.provenance_json),
            "suppressed": json.loads(self.suppressed_json),
        }


def preview(compiled, datasets, context):
    model = json.loads(compiled.model_json)
    sources = context.get("source_instances", {})
    scope = context.get("graph_scope_id")
    if not isinstance(scope, str) or not scope.strip() or not isinstance(sources, dict):
        raise PreviewError(
            "CONTEXT_INVALID",
            "Graph scope and source-instance mapping are required",
            phase="response",
        )
    try:
        scope.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise PreviewError(
            "CONTEXT_INVALID", "Graph scope must be valid UTF-8", phase="response"
        ) from exc
    required = set(model["datasets"])
    if set(datasets) != required:
        raise PreviewError(
            "DATASET_SELECTION", "Supply exactly the model's declared datasets", phase="response"
        )
    if any(not isinstance(rows, list) for rows in datasets.values()):
        raise PreviewError(
            "RECORDS_INVALID", "Datasets must contain arrays of object records", phase="response"
        )
    if sum(len(rows) for rows in datasets.values()) > MAX_ROWS:
        raise PreviewError(
            "PREVIEW_LIMIT", "Preview exceeds 10,000 source records", phase="response"
        )
    types = {node.id: node for node in compiled.nodes}
    reltypes = {edge.id: edge for edge in compiled.relationships}
    locations = json.loads(compiled.source_map_json)
    nodes, edges, creators, provenance, suppressed = {}, {}, set(), {}, []
    emissions = 0
    work = 0
    output_bytes = 0

    def account(entity, values, trace, fail):
        nonlocal output_bytes
        estimate = {
            "entity": entity,
            "properties": {k: None if v is REMOVE else v for k, v in values.items()},
            "origin": trace,
        }
        output_bytes += len(canonical(estimate).encode("utf-8")) + 512
        if output_bytes > MAX_OUTPUT_BYTES:
            fail(
                "PREVIEW_LIMIT",
                "Preview exceeds the 16 MiB aggregate intent/provenance byte budget",
            )

    def merge(store, entity, values, origin, fail):
        existing = store.setdefault(entity["key"], {**entity, "values": {}})
        if existing.get("node") != entity.get("node"):
            fail("IDENTITY_CONFLICT", "Identity refers to distinct node definitions")
        for name, value in values.items():
            old = existing["values"].get(name, MISSING)
            if old is not MISSING and (type(old) is not type(value) or old != value):
                fail("PROPERTY_CONFLICT", "Repeated property values disagree after normalization")
            existing["values"][name] = value
        provenance.setdefault(entity["key"], []).append(origin)

    for plan in compiled.mappings:
        mapping = json.loads(plan.instructions_json)
        source = model["datasets"][plan.dataset]["source"]
        for row_index, row in enumerate(datasets[plan.dataset]):
            location = locations[f"mappings/{plan.id}"]
            origin = {"mapping": plan.id, "dataset": plan.dataset, "row": row_index}

            def fail(code, message, path="", at=()):
                raise PreviewError(
                    code,
                    message,
                    **origin,
                    path=path,
                    file=location["file"],
                    yaml_path=location["path"] + "/" + "/".join(at),
                    line=location["line"],
                    column=location["column"],
                )

            work += 1
            if work > MAX_WORK:
                fail("PREVIEW_LIMIT", "Preview exceeds 100,000 record/expansion work units")

            if not isinstance(row, dict):
                fail("RECORD_INVALID", "Each source record must be an object")
            contexts = [({"row": row}, ())]
            for expansion in mapping.get("for_each", []):
                expanded = []
                for bindings, indices in contexts:
                    try:
                        items = lookup(bindings, expansion["path"])
                    except ValueFault:
                        fail(
                            "EXPANSION_INVALID",
                            "Expansion path traverses a non-object",
                            expansion["path"],
                        )
                    if not isinstance(items, list):
                        fail(
                            "EXPANSION_INVALID",
                            "Expansion requires a present array",
                            expansion["path"],
                        )
                    if len(expanded) + len(items) > MAX_EXPANSIONS:
                        fail("PREVIEW_LIMIT", "Record exceeds 1,000 expanded rows")
                    work += 1 + len(items)
                    if work > MAX_WORK:
                        fail("PREVIEW_LIMIT", "Preview exceeds 100,000 record/expansion work units")
                    expanded.extend(
                        ({**bindings, expansion["as"]: value}, (*indices, index))
                        for index, value in enumerate(items)
                    )
                contexts = expanded
            for bindings, indices in contexts:

                def expr(expression, at):
                    try:
                        return evaluate(expression, bindings)
                    except ValueFault:
                        fail(
                            "TRANSFORM_INVALID",
                            "Expression value/type is invalid",
                            expression.get("path", ""),
                            at,
                        )

                def identity(expressions, at):
                    result = {}
                    for name, expression in expressions.items():
                        value = expr(expression, (*at, name))
                        if value is MISSING or value is None or value == "":
                            fail(
                                "IDENTITY_MISSING",
                                "Identity component is missing, null or empty",
                                expression.get("path", ""),
                                (*at, name),
                            )
                        if not isinstance(value, str) or not value.strip():
                            fail(
                                "IDENTITY_INVALID",
                                "Identity component must be a nonempty string",
                                expression.get("path", ""),
                                (*at, name),
                            )
                        try:
                            value.encode("utf-8")
                        except UnicodeEncodeError:
                            fail(
                                "IDENTITY_INVALID",
                                "Identity must be valid UTF-8",
                                expression.get("path", ""),
                                (*at, name),
                            )
                        result[name] = value
                    return result

                def node_identity(node_id, emission, at):
                    values = identity(emission["identity"], (*at, "identity"))
                    alias = emission.get("source", source)
                    instance = (
                        sources.get(alias)
                        if types[node_id].identity.strategy == "source_record"
                        else None
                    )
                    try:
                        entity_key = node_key(types[node_id], values, scope, instance)
                    except ValueFault:
                        fail(
                            "CONTEXT_INVALID",
                            "Source instance binding is missing or invalid",
                            at=at,
                        )
                    return {
                        "key": entity_key,
                        "node": node_id,
                        "identity": values,
                        "source_instance": instance,
                        "labels": list(types[node_id].labels),
                    }

                def properties(emission, descriptors, at):
                    result = {}
                    for name, expression in emission["properties"].items():
                        value = expr(expression, (*at, "properties", name))
                        descriptor = descriptors[name]
                        if value is MISSING or value is None:
                            policy = (
                                descriptor.get("on_missing", "preserve")
                                if value is MISSING
                                else descriptor.get("on_null", "remove")
                            )
                            if policy == "error":
                                fail(
                                    "PROPERTY_MISSING" if value is MISSING else "PROPERTY_NULL",
                                    "Property policy rejects absent value",
                                    expression.get("path", ""),
                                    (*at, "properties", name),
                                )
                            if policy == "remove":
                                result[name] = REMOVE
                            continue
                        try:
                            result[name] = property_value(value, descriptor)
                        except ValueFault:
                            fail(
                                "PROPERTY_TYPE",
                                "Property value does not match its declared type",
                                expression.get("path", ""),
                                (*at, "properties", name),
                            )
                    return result

                def present(emission, at):
                    if "when_present" not in emission:
                        return True
                    value = expr(emission["when_present"], (*at, "when_present"))
                    return value is not MISSING and value is not None

                local = {}
                for section in ("nodes", "relationships"):
                    for alias, emission in sorted(mapping[section].items()):
                        at = (section, alias)
                        emissions += 1
                        if emissions > MAX_EMISSIONS:
                            fail("PREVIEW_LIMIT", "Preview exceeds 50,000 attempted emissions")
                        trace = {
                            **origin,
                            "expansion": list(indices),
                            "emission": alias,
                            "kind": section,
                        }
                        if not present(emission, at):
                            account({}, {}, trace, fail)
                            suppressed.append(
                                {**trace, "reason": "when_present is missing or null"}
                            )
                            continue
                        if section == "nodes":
                            node_id = emission["node"]
                            entity = node_identity(node_id, emission, at)
                            local[alias] = entity["key"]
                            if types[node_id].owner == plan.owner:
                                creators.add(entity["key"])
                            values = properties(emission, model["nodes"][node_id]["properties"], at)
                            account(entity, values, trace, fail)
                            merge(nodes, entity, values, trace, fail)
                        else:
                            edge_id = emission["relationship"]
                            endpoints = []
                            for side in ("from", "to"):
                                endpoint = emission[side]
                                endpoint_key = (
                                    local.get(endpoint["local"])
                                    if "local" in endpoint
                                    else node_identity(endpoint["node"], endpoint, (*at, side))[
                                        "key"
                                    ]
                                )
                                if endpoint_key is None:
                                    fail(
                                        "REFERENCE_UNRESOLVED",
                                        "Endpoint emission was suppressed",
                                        at=(*at, side),
                                    )
                                endpoints.append(endpoint_key)
                            values = identity(emission.get("identity", {}), (*at, "identity"))
                            discriminator = [
                                values[name] for name in reltypes[edge_id].identity.fields
                            ]
                            entity = {
                                "key": key(
                                    ["ngm-rel-v1", scope, edge_id, *endpoints, *discriminator]
                                ),
                                "relationship": edge_id,
                                "type": reltypes[edge_id].type,
                                "from": endpoints[0],
                                "to": endpoints[1],
                                "identity": values,
                            }
                            values = properties(
                                emission, model["relationships"][edge_id]["properties"], at
                            )
                            account(entity, values, trace, fail)
                            merge(edges, entity, values, trace, fail)

    def final_error(code, message, entity):
        trace = provenance[entity["key"]][0]
        location = locations[f"mappings/{trace['mapping']}"]
        raise PreviewError(
            code,
            message,
            **{k: trace[k] for k in ("mapping", "dataset", "row")},
            file=location["file"],
            line=location["line"],
            column=location["column"],
            yaml_path=location["path"] + f"/{trace['kind']}/{trace['emission']}",
        )

    for entity in nodes.values():
        if entity["key"] not in creators:
            final_error(
                "REFERENCE_UNRESOLVED", "Property augmentation has no owner-emitted node", entity
            )
    for store, section in ((nodes, "nodes"), (edges, "relationships")):
        for entity in store.values():
            definition = entity.get("node", entity.get("relationship"))
            for name, descriptor in model[section][definition]["properties"].items():
                if descriptor.get("required") and entity["values"].get(name, REMOVE) is REMOVE:
                    final_error(
                        "PROPERTY_REQUIRED", "Required property is absent after aggregation", entity
                    )
            if section == "relationships":
                for side in ("from", "to"):
                    target = nodes.get(entity[side])
                    if target is None or target["node"] != model[section][definition][side]:
                        final_error(
                            "REFERENCE_UNRESOLVED", "Relationship endpoint was not emitted", entity
                        )
    for edge_id, definition in model["relationships"].items():
        if definition["fact"] == "derived":
            continue
        for side, direction in (("from", "outgoing"), ("to", "incoming")):
            counts = {}
            for edge in edges.values():
                if edge["relationship"] == edge_id:
                    counts[edge[side]] = counts.get(edge[side], 0) + 1
            bounds = definition["cardinality"][direction]
            for entity in nodes.values():
                if entity["node"] != definition[side]:
                    continue
                count = counts.get(entity["key"], 0)
                if count < bounds["min"] or (bounds["max"] is not None and count > bounds["max"]):
                    final_error(
                        "CARDINALITY_VIOLATION",
                        "Emitted graph violates declared cardinality",
                        entity,
                    )

    def finish(store):
        result = []
        for entity in sorted(store.values(), key=lambda value: value["key"]):
            values = entity.pop("values")
            entity["properties"] = {
                name: value for name, value in sorted(values.items()) if value is not REMOVE
            }
            entity["remove"] = sorted(name for name, value in values.items() if value is REMOVE)
            result.append(entity)
        return result

    return PreviewResult(
        canonical({"nodes": finish(nodes), "relationships": finish(edges)}),
        canonical(provenance),
        canonical(suppressed),
    )
