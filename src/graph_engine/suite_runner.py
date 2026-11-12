"""Read-only offline suites. Harness failures can never satisfy domain expectations."""

import json
from collections import defaultdict
from dataclasses import dataclass

from .compiler import canonical, compile_model
from .fixture_input import FixtureReader, fixture_root, load_dataset
from .graph_compare import Expectations, compare_graphs
from .preview import PreviewError, preview
from .project import structural
from .project_files import Document, ProjectError
from .schemas import validator

MAX_CASES = 64
MAX_ASSERTIONS = 1_000
MAX_SUITE_ROWS = 50_000
MAX_COMPARISON_CELLS = 100_000
MAX_TRAVERSAL_WORK = 100_000
MAX_SUITE_INPUT_BYTES = 64 * 1024 * 1024


@dataclass
class Budget:
    rows: int = 0
    cells: int = 0
    traversal: int = 0
    input_bytes: int = 0

    def spend(self, field, amount, maximum, document):
        value = getattr(self, field) + amount
        setattr(self, field, value)
        if value > maximum:
            document.fail("SUITE_LIMIT", (), f"Suite exceeds its {field} work budget")


def assertion_plan(expectations, assertion, profile="offline"):
    """Resolve and type-check selectors before domain execution, including negative assertions."""
    kind = assertion["kind"]
    document = expectations.document
    plan = dict(assertion)
    if kind == "idempotence" and profile == "neo4j":
        if assertion["applications"] > 5:
            document.fail("SUITE_LIMIT", (), "Idempotence assertions permit at most five applies")
        return plan
    if kind in {"query_result", "idempotence"}:
        document.fail(
            "ASSERTION_PROFILE",
            (),
            "This assertion is unsupported by the selected profile (raw Cypher is not implemented)",
        )
    if kind in {"node_count", "relationship_count"}:
        field, section = (
            ("node", "nodes") if kind == "node_count" else ("relationship", "relationships")
        )
        plan[field] = expectations.resolve(assertion[field], section)
    elif kind == "property_equals":
        plan["entity"], node_id = expectations.selector(assertion["entity"])
        descriptor = expectations.model["nodes"][node_id]["properties"].get(assertion["property"])
        if descriptor is None:
            document.fail("EXPECTED_PROPERTY", (), "Assertion property is not declared")
        if assertion["equals"] is None:
            if descriptor.get("required"):
                document.fail(
                    "EXPECTED_PROPERTY", (), "Required properties cannot be asserted absent"
                )
        else:
            expectations.property(node_id, assertion["property"], assertion["equals"])
    else:
        plan["from"], start_type = expectations.selector(assertion["from"])
        plan["to"], end_type = expectations.selector(assertion["to"])
        if kind == "relationship_exists":
            edge_id = expectations.resolve(assertion["relationship"], "relationships")
            definition = expectations.model["relationships"][edge_id]
            if (start_type, end_type) != (definition["from"], definition["to"]):
                document.fail(
                    "ASSERTION_ENDPOINT",
                    (),
                    "Assertion endpoints do not match the relationship type",
                )
            plan["relationship"] = edge_id
        else:
            if len(assertion["via"]) > 32:
                document.fail("SUITE_LIMIT", (), "Path assertions permit at most 32 typed steps")
            steps = []
            for step in assertion["via"]:
                edge_id = expectations.resolve(step["relationship"], "relationships")
                definition = expectations.model["relationships"][edge_id]
                source, target = ("from", "to") if step["direction"] == "out" else ("to", "from")
                if start_type != definition[source]:
                    document.fail(
                        "ASSERTION_PATH_TYPE", (), "Path step does not follow the current node type"
                    )
                start_type = definition[target]
                steps.append({"relationship": edge_id, "direction": step["direction"]})
            if start_type != end_type:
                document.fail("ASSERTION_PATH_TYPE", (), "Typed path ends at a different node type")
            plan["via"] = steps
    return plan


def check_assertion(plan, budget, document, indexes):
    nodes, counts, adjacency = indexes
    kind = plan["kind"]
    if kind == "node_count":
        return counts[("node", plan["node"])] == plan["equals"]
    if kind == "relationship_count":
        return counts[("relationship", plan["relationship"])] == plan["equals"]
    if kind == "property_equals":
        entity = nodes.get(plan["entity"])
        if entity is None:
            return False
        properties = entity["properties"]
        return (
            plan["property"] not in properties
            if plan["equals"] is None
            else plan["property"] in properties
            and canonical(properties[plan["property"]]) == canonical(plan["equals"])
        )
    # Negative existence claims must not pass vacuously because a selected node is missing.
    if plan["from"] not in nodes or plan["to"] not in nodes:
        return False
    if kind == "relationship_exists":
        exists = plan["to"] in adjacency[(plan["relationship"], "out", plan["from"])]
    else:
        frontier = {plan["from"]}
        for step in plan["via"]:
            next_frontier = set()
            for identity_key in frontier:
                targets = adjacency[(step["relationship"], step["direction"], identity_key)]
                budget.spend("traversal", 1 + len(targets), MAX_TRAVERSAL_WORK, document)
                next_frontier.update(targets)
            frontier = next_frontier
        exists = plan["to"] in frontier
    return exists == plan["exists"]


def diagnostic_matches(expected, actual, expectations):
    if len(expected) != 1:
        return False  # Preview currently stops at the first deterministic domain failure.
    selected = dict(expected[0])
    if "mapping" in selected:
        selected["mapping"] = expectations.resolve(selected["mapping"], "mappings")
    return all(actual.get(field) == value for field, value in selected.items())


def run_suite(
    model_path, suite, *, module=None, locked=False, cache=None, lockfile=None, profile="offline"
):
    if profile not in {"offline", "neo4j"}:
        raise ProjectError(
            "PROFILE_UNSUPPORTED", "Select offline or disposable Neo4j execution", str(suite)
        )
    compiled = compile_model(model_path, locked=locked, cache=cache, lockfile=lockfile)
    reader = FixtureReader(compiled)
    root = fixture_root(compiled, model_path, module)
    document = reader.document(root, str(suite), Document({}, str(suite), {(): (1, 1)}), ())
    structural(document, validator("GraphTestSuite"))
    pointer = document.data["model"]
    reader.read(root, pointer, document, ("model",))
    if root.name(pointer) != dict(compiled.entrypoints)[module or "@project"]:
        document.fail(
            "SUITE_MODEL_MISMATCH",
            ("model",),
            "Suite model must identify the selected model/module manifest",
        )
    model_document = reader.document(root, pointer, document, ("model",))
    required_profiles = model_document.data.get("testing", {}).get("required_profiles", [])
    cases = document.data["cases"]
    if len(cases) > MAX_CASES:
        document.fail("SUITE_LIMIT", ("cases",), "Suite exceeds 64 cases")
    if len({case["id"] for case in cases}) != len(cases):
        document.fail("CASE_DUPLICATE", ("cases",), "Case IDs must be unique")
    if not any(profile in case["profiles"] for case in cases):
        document.fail("SUITE_NO_CASES", (), "Suite has no applicable selected-profile cases")
    if sum(len(case["expect"].get("assertions", [])) for case in cases) > MAX_ASSERTIONS:
        document.fail("SUITE_LIMIT", (), "Suite exceeds 1,000 assertions")
    budget = Budget()
    results = []
    report_bytes = 0

    def record(result):
        nonlocal report_bytes
        report_bytes += len(canonical(result).encode())
        if report_bytes > 16 * 1024 * 1024:
            document.fail("SUITE_LIMIT", (), "Suite case reports exceed 16 MiB")
        results.append(result)

    unexecuted = set(required_profiles) - {profile}
    targets_started = 0
    halted = False
    for case_index, case in enumerate(cases):
        prefix = ("cases", case_index)
        case_origin = Document(
            case,
            document.file,
            {
                key[len(prefix) :]: value
                for key, value in document.locations.items()
                if key[: len(prefix)] == prefix
            },
            prefix,
        )
        unexecuted.update(set(case["profiles"]) - {profile})
        if halted:
            record(
                {
                    "id": case["id"],
                    "status": "not_run",
                    "reason": "Suite halted after a harness error",
                }
            )
            continue
        if profile not in case["profiles"]:
            record({"id": case["id"], "status": "not_run", "reason": "Profile not selected"})
            continue
        try:
            if case["dataset"] not in document.data["datasets"]:
                document.fail(
                    "TEST_DATASET_UNRESOLVED", (), "Case references an undeclared dataset manifest"
                )
            fixture = load_dataset(
                compiled,
                model_path,
                document.data["datasets"][case["dataset"]],
                module,
                reader=reader,
                root=root,
                max_consumed_bytes=MAX_SUITE_INPUT_BYTES - budget.input_bytes,
                max_records=MAX_SUITE_ROWS - budget.rows,
            )
            budget.input_bytes += fixture.consumed_bytes
            rows, context = json.loads(fixture.rows_json), json.loads(fixture.context_json)
            budget.spend(
                "rows", sum(len(value) for value in rows.values()), MAX_SUITE_ROWS, document
            )
            expectations = Expectations(compiled, context, module, case_origin)
            expected = case["expect"]
            plans, expected_graph = [], None
            if expected["outcome"] == "success":
                expected_document = reader.document(root, expected["graph"]["path"], document, ())
                structural(expected_document, validator("ExpectedGraph"))
                expected_graph = expectations.graph(expected_document)
                plans = [
                    assertion_plan(expectations, assertion, profile)
                    for assertion in expected["assertions"]
                ]
            else:
                for diagnostic in expected["diagnostics"]:
                    if diagnostic["phase"] not in {"response", "transform"}:
                        document.fail(
                            "CASE_PHASE_UNSUPPORTED",
                            (),
                            "Offline cases can expect response or transform domain failures only",
                        )
                    if "mapping" in diagnostic:
                        expectations.resolve(diagnostic["mapping"], "mappings")
            try:
                intents = preview(compiled, rows, context)
                actual = intents.report()
            except PreviewError as exc:
                matches = expected["outcome"] == "diagnostic" and diagnostic_matches(
                    expected["diagnostics"], exc.diagnostic, expectations
                )
                record(
                    {
                        "id": case["id"],
                        "status": "passed" if matches else "failed",
                        "diagnostics": [exc.diagnostic],
                    }
                )
                continue
            if expected["outcome"] == "diagnostic":
                record(
                    {
                        "id": case["id"],
                        "status": "failed",
                        "reason": "Expected domain diagnostic was not raised",
                    }
                )
                continue
            database = None
            if profile == "neo4j":
                from .neo4j_target import DisposableNeo4j
                from .neo4j_writer import Neo4jWriter

                applications = max(
                    [2] + [plan["applications"] for plan in plans if plan["kind"] == "idempotence"]
                )
                with DisposableNeo4j() as target:
                    targets_started += 1
                    writer = Neo4jWriter(target)
                    first_digest = None
                    receipts = []
                    stable = True
                    for _ in range(applications):
                        persisted = writer.apply(compiled, intents, context)
                        first_digest = first_digest or persisted["graph_digest"]
                        stable = stable and persisted["graph_digest"] == first_digest
                        receipts.append(persisted["receipt"]["id"])
                    actual = {**persisted["graph"], "graph_digest": persisted["graph_digest"]}
                    database = {
                        "target": target.name,
                        "applications": applications,
                        "idempotent": stable,
                        "receipts": receipts,
                        "atomic": True,
                        "versions": target.versions,
                    }
                database["cleanup"] = "completed"
            cells = sum(
                1 + len(entity["properties"])
                for graph in (expected_graph, actual)
                for section in ("nodes", "relationships")
                for entity in graph[section]
            )
            budget.spend("cells", cells, MAX_COMPARISON_CELLS, document)
            comparison = compare_graphs(expected_graph, actual, expected["graph"]["match"])
            nodes = {entity["key"]: entity for entity in actual["nodes"]}
            counts, adjacency = defaultdict(int), defaultdict(set)
            for entity in actual["nodes"]:
                counts[("node", entity["node"])] += 1
            for edge in actual["relationships"]:
                counts[("relationship", edge["relationship"])] += 1
                adjacency[(edge["relationship"], "out", edge["from"])].add(edge["to"])
                adjacency[(edge["relationship"], "in", edge["to"])].add(edge["from"])
            assertions = [
                {
                    "index": index,
                    "kind": plan["kind"],
                    "passed": database["idempotent"]
                    if plan["kind"] == "idempotence"
                    else check_assertion(plan, budget, document, (nodes, counts, adjacency)),
                }
                for index, plan in enumerate(plans)
            ]
            passed = (
                (database is None or database["idempotent"])
                and comparison["difference_count"] == 0
                and all(value["passed"] for value in assertions)
            )
            record(
                {
                    "id": case["id"],
                    "status": "passed" if passed else "failed",
                    "comparison": comparison,
                    "assertions": assertions,
                    "graph_digest": actual["graph_digest"],
                    "counts": {
                        "nodes": len(actual["nodes"]),
                        "relationships": len(actual["relationships"]),
                    },
                    **({"database": database} if database is not None else {}),
                }
            )
        except ProjectError as exc:
            record({"id": case["id"], "status": "error", "diagnostics": [exc.diagnostic]})
            halted = True
        except Exception:
            # Unexpected harness faults are never compared with expected domain errors.
            record(
                {
                    "id": case["id"],
                    "status": "error",
                    "diagnostics": [
                        {"code": "HARNESS_INTERNAL", "message": "Unexpected offline runner failure"}
                    ],
                }
            )
            halted = True
    has_error = any(case["status"] == "error" for case in results)
    failed = any(case["status"] == "failed" for case in results)
    return {
        "valid": not has_error and not failed,
        "phase": "test",
        "profile": profile,
        "status": "error" if has_error else "failed" if failed else "passed",
        "release_ready": False,
        "locked": compiled.locked,
        "semantic_digest": compiled.semantic_digest,
        "model_content_digest": compiled.content_digest,
        "unexecuted_profiles": sorted(unexecuted),
        "required_profiles": required_profiles,
        "cases": results,
        **(
            {
                "targets_started": targets_started,
                "database_validated": targets_started > 0 and not has_error and not failed,
            }
            if profile == "neo4j"
            else {}
        ),
        "files": reader.file_manifest(),
    }
