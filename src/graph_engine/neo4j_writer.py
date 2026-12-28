"""Bounded atomic upserts and business-state readback on runner-created targets."""

import json
import re
import uuid
from collections import Counter
from datetime import date, datetime

from .compiler import canonical
from .expressions import ValueFault, property_value
from .neo4j_target import DisposableNeo4j, driver_api, fault
from .preview import PreviewResult, key, node_key
from .project_files import ProjectError

MAX_NODES = 2_000
MAX_RELATIONSHIPS = 5_000
MAX_BYTES = 8 * 1024 * 1024
BATCH_SIZE = 100


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value):
        fault("NEO4J_IDENTIFIER_INVALID", "Only compiler-validated graph identifiers are supported")
    return "`" + value + "`"


def native(value, descriptor):
    kind = descriptor["type"]
    if kind == "list":
        return [native(item, {"type": descriptor["items"]}) for item in value]
    if kind == "date":
        return date.fromisoformat(value)
    if kind == "datetime":
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


def normalized(value, descriptor):
    if descriptor["type"] == "list":
        return [normalized(item, {"type": descriptor["items"]}) for item in value]
    if descriptor["type"] in {"date", "datetime"}:
        value = str(value)
    return property_value(value, descriptor)


def validate_projection(model, graph):
    """Validate the complete retained projection, not just the latest incoming patch."""
    nodes = {node["key"]: node for node in graph["nodes"]}
    if len(nodes) != len(graph["nodes"]) or len({r["key"] for r in graph["relationships"]}) != len(
        graph["relationships"]
    ):
        fault("NEO4J_CONFORMANCE", "Persisted entity keys are not unique")
    for section, selector in (("nodes", "node"), ("relationships", "relationship")):
        for entity in graph[section]:
            definition = model[section].get(entity[selector])
            if definition is None:
                fault("NEO4J_CONFORMANCE", "Persisted entity has an unknown definition")
            if section == "nodes" and sorted(entity["labels"]) != sorted(definition["labels"]):
                fault("NEO4J_CONFORMANCE", "Persisted node labels disagree with the model")
            if section == "relationships":
                if entity["type"] != definition["type"] or any(
                    entity[side] not in nodes or nodes[entity[side]]["node"] != definition[side]
                    for side in ("from", "to")
                ):
                    fault("NEO4J_CONFORMANCE", "Persisted relationship endpoints/type disagree")
            for name, descriptor in definition["properties"].items():
                if name not in entity["properties"]:
                    if descriptor.get("required"):
                        fault("NEO4J_CONFORMANCE", "Persisted required property is absent")
                elif canonical(property_value(entity["properties"][name], descriptor)) != canonical(
                    entity["properties"][name]
                ):
                    fault("NEO4J_CONFORMANCE", "Persisted property is not canonical")
    for name, definition in model["relationships"].items():
        if definition["fact"] == "derived":
            continue
        for side, direction in (("from", "outgoing"), ("to", "incoming")):
            counts = Counter(
                edge[side] for edge in graph["relationships"] if edge["relationship"] == name
            )
            bounds = definition["cardinality"][direction]
            for node in nodes.values():
                if node["node"] == definition[side] and (
                    counts[node["key"]] < bounds["min"]
                    or bounds.get("max") is not None
                    and counts[node["key"]] > bounds["max"]
                ):
                    fault(
                        "NEO4J_CARDINALITY", "Retained graph would violate relationship cardinality"
                    )


def write_plan(compiled, intents, context):
    """Recheck intent identities/types/removal ownership before any database operation."""
    try:
        if not isinstance(intents, PreviewResult) or len(intents.graph_json.encode()) > MAX_BYTES:
            fault("NEO4J_LIMIT", "Writer requires bounded preview intents (at most 8 MiB)")
        graph, model = json.loads(intents.graph_json), json.loads(compiled.model_json)
        scope = context["graph_scope_id"]
        if not isinstance(scope, str) or not scope.strip() or len(scope.encode()) > 1024:
            fault("NEO4J_INTENT_INVALID", "Writer scope must be a nonempty bounded UTF-8 string")
        if (
            set(graph) != {"nodes", "relationships"}
            or len(graph["nodes"]) > MAX_NODES
            or len(graph["relationships"]) > MAX_RELATIONSHIPS
        ):
            fault(
                "NEO4J_LIMIT", "Atomic writer supports at most 2,000 nodes and 5,000 relationships"
            )
        nodes = {node.id: node for node in compiled.nodes}
        for section, selector in (("nodes", "node"), ("relationships", "relationship")):
            for entity in graph[section]:
                definition = model[section][entity[selector]]
                if set(entity["properties"]) & set(entity["remove"]):
                    fault("NEO4J_INTENT_INVALID", "Properties cannot be both set and removed")
                for name in set(entity["properties"]) | set(entity["remove"]):
                    if name.startswith("_ngm_") or name not in definition["properties"]:
                        fault(
                            "NEO4J_INTENT_INVALID", "Writer properties must be declared and owned"
                        )
                    if name in entity["remove"] and definition["properties"][name].get("required"):
                        fault("NEO4J_INTENT_INVALID", "Required properties cannot be removed")
                if section == "nodes":
                    for label in entity["labels"]:
                        identifier(label)
                    expected = node_key(
                        nodes[entity["node"]], entity["identity"], scope, entity["source_instance"]
                    )
                    if (
                        entity["source_instance"] is not None
                        and entity["source_instance"] not in context["source_instances"].values()
                    ):
                        fault(
                            "NEO4J_INTENT_INVALID",
                            "Node source instance is outside the fixture context",
                        )
                else:
                    identifier(entity["type"])
                    fields = definition["identity"].get("fields", [])
                    if set(entity["identity"]) != set(fields) or any(
                        not isinstance(v, str) or not v.strip() for v in entity["identity"].values()
                    ):
                        fault("NEO4J_INTENT_INVALID", "Relationship identity is invalid")
                    expected = key(
                        [
                            "ngm-rel-v1",
                            scope,
                            entity["relationship"],
                            entity["from"],
                            entity["to"],
                            *[entity["identity"][f] for f in fields],
                        ]
                    )
                if entity["key"] != expected:
                    fault("NEO4J_INTENT_INVALID", "Intent identity does not match its scope/type")
        validate_projection(model, graph)
        return graph, model, scope
    except ProjectError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError):
        fault("NEO4J_INTENT_INVALID", "Preview intent structure or value is invalid")


class Neo4jWriter:
    def __init__(self, target):
        if not isinstance(target, DisposableNeo4j) or not target.active:
            fault("NEO4J_TARGET_FORBIDDEN", "Writer accepts only an active runner-created target")
        self.target = target

    def _constraints(self, compiled):
        required = {
            "ngm_entity_key": ("NODE", ["_NGMEntity"], ["_ngm_key"]),
            "ngm_scope_key": ("NODE", ["_NGMScope"], ["scope"]),
            "ngm_apply_key": ("NODE", ["_NGMApply"], ["id"]),
        }
        statements = [
            "CREATE CONSTRAINT ngm_entity_key IF NOT EXISTS FOR (n:_NGMEntity) REQUIRE n._ngm_key IS UNIQUE",
            "CREATE CONSTRAINT ngm_scope_key IF NOT EXISTS FOR (n:_NGMScope) REQUIRE n.scope IS UNIQUE",
            "CREATE CONSTRAINT ngm_apply_key IF NOT EXISTS FOR (n:_NGMApply) REQUIRE n.id IS UNIQUE",
        ]
        for reltype in sorted({edge.type for edge in compiled.relationships}):
            name = "ngm_rel_" + key([reltype])
            required[name] = ("RELATIONSHIP", [reltype], ["_ngm_key"])
            statements.append(
                f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR ()-[r:{identifier(reltype)}]-() REQUIRE r._ngm_key IS UNIQUE"
            )
        with self.target.driver.session(database="neo4j") as session:
            for statement in statements:
                session.run(statement).consume()
            actual = {
                row["name"]: row
                for row in session.run(
                    "SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties RETURN *"
                )
            }
            for name, (entity, labels, properties) in required.items():
                item = actual.get(name)
                if (
                    item is None
                    or item["type"] not in {"UNIQUENESS", "RELATIONSHIP_UNIQUENESS"}
                    or (item["entityType"], item["labelsOrTypes"], item["properties"])
                    != (entity, labels, properties)
                ):
                    fault(
                        "NEO4J_SCHEMA_CONFLICT",
                        "Managed constraint differs from the expected definition",
                    )

    def _readback(self, tx, model, scope):
        graph = {"nodes": [], "relationships": []}
        labels = {label for value in model["nodes"].values() for label in value["labels"]}
        total = 0
        queries = (
            (
                "nodes",
                "node",
                MAX_NODES,
                "MATCH (n:_NGMEntity {_ngm_scope:$scope}) RETURN n._ngm_key AS key, n._ngm_definition AS definition, labels(n) AS labels, properties(n) AS properties LIMIT $limit",
            ),
            (
                "relationships",
                "relationship",
                MAX_RELATIONSHIPS,
                "MATCH (a)-[r {_ngm_scope:$scope}]->(b) RETURN r._ngm_key AS key, r._ngm_definition AS definition, type(r) AS type, a._ngm_key AS start, b._ngm_key AS end, properties(r) AS properties LIMIT $limit",
            ),
        )
        for section, selector, maximum, query in queries:
            for row in tx.run(query, scope=scope, limit=maximum + 1):
                definition = model[section].get(row["definition"])
                if definition is None:
                    fault("NEO4J_CONFORMANCE", "Scope contains an unknown managed definition")
                entity = {
                    "key": row["key"],
                    selector: row["definition"],
                    "properties": {
                        name: normalized(value, definition["properties"][name])
                        # Neo4j may return a different map order after an update.
                        for name, value in sorted(row["properties"].items())
                        if name in definition["properties"]
                    },
                }
                if section == "nodes":
                    entity["labels"] = sorted(set(row["labels"]) & labels)
                else:
                    entity.update(type=row["type"], **{"from": row["start"], "to": row["end"]})
                graph[section].append(entity)
                total += len(canonical(entity).encode())
                if len(graph[section]) > maximum or total > MAX_BYTES:
                    fault("NEO4J_LIMIT", "Persisted projection exceeds the bounded writer budget")
            graph[section].sort(key=lambda entity: entity["key"])
        validate_projection(model, graph)
        return graph

    def _write_batches(self, tx, graph, model, scope, run_id):
        for section, selector in (("nodes", "node"), ("relationships", "relationship")):
            for definition_id in sorted({entity[selector] for entity in graph[section]}):
                definition = model[section][definition_id]
                entities = [
                    entity for entity in graph[section] if entity[selector] == definition_id
                ]
                if section == "nodes":
                    labels = ":".join(identifier(value) for value in definition["labels"])
                    query = f"UNWIND $rows AS row MERGE (n:_NGMEntity {{_ngm_key:row.key}}) ON CREATE SET n._ngm_created_run=$run SET n:{labels} SET n += row.properties RETURN count(n) AS count"
                else:
                    query = f"UNWIND $rows AS row MATCH (a:_NGMEntity {{_ngm_scope:$scope, _ngm_key:row.start}}), (b:_NGMEntity {{_ngm_scope:$scope, _ngm_key:row.end}}) MERGE (a)-[n:{identifier(definition['type'])} {{_ngm_key:row.key}}]->(b) ON CREATE SET n._ngm_created_run=$run SET n += row.properties RETURN count(n) AS count"
                for start in range(0, len(entities), BATCH_SIZE):
                    rows = []
                    for entity in entities[start : start + BATCH_SIZE]:
                        properties = {
                            name: native(value, definition["properties"][name])
                            for name, value in entity["properties"].items()
                        }
                        properties.update({name: None for name in entity["remove"]})
                        properties.update(
                            _ngm_scope=scope,
                            _ngm_definition=definition_id,
                            _ngm_last_seen_run=run_id,
                            _ngm_identity=canonical(entity["identity"]),
                            _ngm_intent_hash=key([entity]),
                        )
                        if section == "nodes":
                            properties.update(
                                _ngm_source_instance=entity["source_instance"],
                                _ngm_namespace=definition["identity"]["namespace"],
                            )
                        rows.append(
                            {
                                "key": entity["key"],
                                "properties": properties,
                                "start": entity.get("from"),
                                "end": entity.get("to"),
                            }
                        )
                    count = tx.run(query, rows=rows, scope=scope, run=run_id).single(strict=True)[
                        "count"
                    ]
                    if count != len(rows):
                        fault(
                            "NEO4J_ENDPOINT_MISSING",
                            "A write did not match every expected endpoint",
                        )

    def apply(self, compiled, intents, context, *, operation_id=None):
        graph, model, scope = write_plan(compiled, intents, context)
        if not self.target.active:
            fault("NEO4J_TARGET_FORBIDDEN", "Disposable target has already closed")
        operation = uuid.uuid4().hex if operation_id is None else operation_id
        if not isinstance(operation, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", operation):
            fault("NEO4J_OPERATION_INVALID", "Operation ID must be a bounded portable identifier")
        receipt_id, payload = key([scope, operation]), key([compiled.semantic_digest, graph])
        api = driver_api()

        @api.unit_of_work(timeout=30)
        def transaction(tx):
            control = tx.run(
                "MERGE (c:_NGMScope {scope:$scope}) ON CREATE SET c.model=$model SET c.fence=coalesce(c.fence,0)+1 RETURN c.model AS model",
                scope=scope,
                model=compiled.semantic_digest,
            ).single(strict=True)
            if control["model"] != compiled.semantic_digest:
                fault(
                    "NEO4J_MODEL_CHANGED",
                    "Changing the model in an existing scope requires migration",
                )
            # The scope control write holds a lock through the complete atomic apply/readback.
            receipt = tx.run(
                "MATCH (r:_NGMApply {id:$id}) RETURN r.payload AS payload", id=receipt_id
            ).single()
            replayed = receipt is not None
            if replayed:
                if receipt["payload"] != payload:
                    fault(
                        "NEO4J_RECEIPT_CONFLICT",
                        "Operation ID was previously used for different intents",
                    )
            else:
                for section, selector in (("nodes", "node"), ("relationships", "relationship")):
                    pattern = "(n:_NGMEntity)" if section == "nodes" else "()-[n]->()"
                    expected = {entity["key"]: entity[selector] for entity in graph[section]}
                    for row in tx.run(
                        f"MATCH {pattern} WHERE n._ngm_key IN $keys RETURN n._ngm_key AS key, n._ngm_scope AS scope, n._ngm_definition AS definition",
                        keys=list(expected),
                    ):
                        if row["scope"] != scope or row["definition"] != expected[row["key"]]:
                            fault(
                                "NEO4J_OWNERSHIP_CONFLICT",
                                "Existing key belongs to a different scope/definition",
                            )
                self._write_batches(tx, graph, model, scope, operation)
            persisted = self._readback(tx, model, scope)
            digest = key(["ngm-persisted-graph-v1", persisted])
            if not replayed:
                tx.run(
                    "CREATE (r:_NGMApply {id:$id, scope:$scope, payload:$payload, graph_digest:$digest})",
                    id=receipt_id,
                    scope=scope,
                    payload=payload,
                    digest=digest,
                ).consume()
            return {
                "graph": persisted,
                "graph_digest": digest,
                "receipt": {"id": receipt_id, "replayed": replayed},
                "atomic": True,
            }

        try:
            self._constraints(compiled)
            with self.target.driver.session(database="neo4j") as session:
                return session.execute_write(transaction)
        except ProjectError:
            raise
        except (api.exceptions.Neo4jError, api.exceptions.DriverError, ValueFault):
            fault(
                "NEO4J_WRITE_FAILED",
                "Atomic database apply/readback failed; diagnostic output suppressed",
            )
