"""Opt-in real Community tests; every database is created and removed by the runner."""

import copy
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_compiler_preview import flat as flat
from test_neo4j_writer import prepared
from test_project import edit, hashes
from test_project import project as project

from graph_engine.cli import main
from graph_engine.compiler import compile_model
from graph_engine.neo4j_target import DisposableNeo4j
from graph_engine.neo4j_writer import Neo4jWriter
from graph_engine.preview import preview
from graph_engine.project_files import ProjectError
from graph_engine.suite_runner import run_suite

pytestmark = pytest.mark.skipif(
    os.environ.get("GRAPH_ENGINE_NEO4J_TESTS") != "1",
    reason="Set GRAPH_ENGINE_NEO4J_TESTS=1 for local Docker tests",
)


@pytest.fixture(scope="module")
def target():
    with DisposableNeo4j() as target:
        yield target


def state(project):
    return prepared(project, "integration-" + uuid.uuid4().hex)


def query(target, statement, **parameters):
    with target.driver.session(database="neo4j") as session:
        return session.run(statement, **parameters).data()


def test_repeat_apply_and_receipt_replay_are_idempotent(project, target):
    compiled, rows, context = state(project)
    intents = preview(compiled, rows, context)
    writer = Neo4jWriter(target)
    first = writer.apply(compiled, intents, context, operation_id="first")
    replay = writer.apply(compiled, intents, context, operation_id="first")
    second = writer.apply(compiled, intents, context, operation_id="second")
    assert first["graph_digest"] == replay["graph_digest"] == second["graph_digest"]
    assert len(first["graph"]["nodes"]) == 4 and len(first["graph"]["relationships"]) == 3
    assert replay["receipt"]["replayed"] and not first["receipt"]["replayed"]
    assert (
        query(
            target,
            "MATCH (r:_NGMApply {scope:$scope}) RETURN count(r) AS count",
            scope=context["graph_scope_id"],
        )[0]["count"]
        == 2
    )


def test_owned_updates_missing_null_native_types_and_unmanaged_preservation(project, target):
    descriptors = {
        "note": {"type": "string"},
        "tags": {"type": "list", "items": "string"},
        "valid": {"type": "boolean"},
        "weight": {"type": "float"},
        "day": {"type": "date"},
        "at": {"type": "datetime"},
    }
    for name, descriptor in descriptors.items():
        descriptor["description"] = "Synthetic native property " + name
    edit(
        project,
        "modules/core_inventory/nodes.yaml",
        lambda d: d["interface"]["properties"].update(descriptors),
    )
    edit(
        project,
        "modules/core_inventory/mappings.yaml",
        lambda d: d["interface_rows"]["nodes"]["interface"]["properties"].update(
            {name: {"path": "row." + name} for name in descriptors}
        ),
    )
    compiled, rows, context = state(project)
    row = rows["core_inventory::interfaces"][0]
    row.update(
        note="quoted ' ` MATCH (n) DETACH DELETE n",
        tags=["a", "b"],
        valid=True,
        weight=1.25,
        day="2026-11-11",
        at="2026-11-11T12:00:00Z",
    )
    writer = Neo4jWriter(target)
    first = writer.apply(compiled, preview(compiled, rows, context), context)
    node = next(n for n in first["graph"]["nodes"] if n["properties"].get("note"))
    query(
        target,
        "MATCH (n:_NGMEntity {_ngm_key:$key}) SET n.external_note='keep', n:ExternalTag CREATE (:ExternalKeep {marker:$key})",
        key=node["key"],
    )
    row.pop("note")
    second = writer.apply(compiled, preview(compiled, rows, context), context)
    assert (
        next(n for n in second["graph"]["nodes"] if n["key"] == node["key"])["properties"]["note"]
        == node["properties"]["note"]
    )
    row["note"] = None
    third = writer.apply(compiled, preview(compiled, rows, context), context)
    assert (
        "note"
        not in next(n for n in third["graph"]["nodes"] if n["key"] == node["key"])["properties"]
    )
    stored = query(
        target,
        "MATCH (n:_NGMEntity {_ngm_key:$key}), (e:ExternalKeep {marker:$key}) RETURN n.external_note AS note, labels(n) AS labels, n.day AS day, n.at AS at, count(e) AS external",
        key=node["key"],
    )[0]
    assert (
        stored["note"] == "keep" and "ExternalTag" in stored["labels"] and stored["external"] == 1
    )
    assert type(stored["day"]).__name__ == "Date" and type(stored["at"]).__name__ == "DateTime"


def test_failure_after_upserts_rolls_back_entities_control_and_receipt(
    project, target, monkeypatch
):
    compiled, rows, context = state(project)
    writer = Neo4jWriter(target)
    original = writer._write_batches

    def fail_after_writes(*args):
        original(*args)
        raise ProjectError("INJECTED_FAILURE", "Synthetic transaction failure", "test")

    monkeypatch.setattr(writer, "_write_batches", fail_after_writes)
    with pytest.raises(ProjectError) as caught:
        writer.apply(compiled, preview(compiled, rows, context), context)
    assert caught.value.diagnostic["code"] == "INJECTED_FAILURE"
    assert (
        query(
            target,
            "MATCH (n) WHERE n._ngm_scope=$scope OR n.scope=$scope RETURN count(n) AS count",
            scope=context["graph_scope_id"],
        )[0]["count"]
        == 0
    )


def test_retained_old_owner_blocks_rewire_and_rolls_back(project, target):
    compiled, rows, context = state(project)
    writer = Neo4jWriter(target)
    initial = writer.apply(compiled, preview(compiled, rows, context), context)
    changed = copy.deepcopy(rows)
    changed["core_inventory::interfaces"][0]["device"].update(id="new-owner", name="replacement")
    with pytest.raises(ProjectError) as caught:
        writer.apply(compiled, preview(compiled, changed, context), context)
    assert caught.value.diagnostic["code"] == "NEO4J_CARDINALITY"
    replay = writer.apply(compiled, preview(compiled, rows, context), context)
    assert replay["graph_digest"] == initial["graph_digest"]


def test_receipt_payload_conflict_and_scope_isolation(project, target):
    compiled, rows, context = state(project)
    writer = Neo4jWriter(target)
    first = writer.apply(compiled, preview(compiled, rows, context), context, operation_id="stable")
    changed = copy.deepcopy(rows)
    changed["core_inventory::interfaces"][0]["name"] = "new-name"
    with pytest.raises(ProjectError) as caught:
        writer.apply(compiled, preview(compiled, changed, context), context, operation_id="stable")
    assert caught.value.diagnostic["code"] == "NEO4J_RECEIPT_CONFLICT"
    other = {**context, "graph_scope_id": context["graph_scope_id"] + "-other"}
    second = writer.apply(compiled, preview(compiled, changed, other), other)
    assert not {n["key"] for n in first["graph"]["nodes"]} & {
        n["key"] for n in second["graph"]["nodes"]
    }
    assert (
        writer.apply(compiled, preview(compiled, rows, context), context)["graph_digest"]
        == first["graph_digest"]
    )


def test_lost_response_callback_replay_uses_one_receipt(project, target, monkeypatch):
    import neo4j

    original = neo4j.Session.execute_write

    def replay_after_commit(session, work, *args, **kwargs):
        original(session, work, *args, **kwargs)
        return original(session, work, *args, **kwargs)

    monkeypatch.setattr(neo4j.Session, "execute_write", replay_after_commit)
    compiled, rows, context = state(project)
    result = Neo4jWriter(target).apply(compiled, preview(compiled, rows, context), context)
    assert result["receipt"]["replayed"]
    assert (
        query(
            target,
            "MATCH (r:_NGMApply {scope:$scope}) RETURN count(r) AS count",
            scope=context["graph_scope_id"],
        )[0]["count"]
        == 1
    )


def test_concurrent_repeated_apply_keeps_one_projection(project, target):
    compiled, rows, context = state(project)
    writer = Neo4jWriter(target)
    writer._constraints(compiled)
    intents = preview(compiled, rows, context)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(writer.apply, compiled, intents, context) for _ in range(2)]
        results = [future.result(timeout=60) for future in futures]
    assert results[0]["graph_digest"] == results[1]["graph_digest"]
    assert len(results[0]["graph"]["nodes"]) == 4


def test_suite_reads_independent_expectations_and_removes_targets(project, capsys):
    before = hashes(project)
    assert (
        main(
            [
                "test",
                "--model",
                str(project / "project.yaml"),
                "--suite",
                "tests/neo4j-suite.yaml",
                "--profile",
                "neo4j",
                "--target",
                "disposable",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["valid"] and result["database_validated"] and result["targets_started"] == 1
    assert result["cases"][0]["database"]["cleanup"] == "completed"
    assert result["cases"][0]["database"]["idempotent"]
    assert hashes(project) == before
    edit(
        project,
        "tests/full.graph.json",
        lambda d: d["nodes"][0]["properties"].update(name="deliberately-wrong"),
    )
    failed = run_suite(project / "project.yaml", "tests/neo4j-suite.yaml", profile="neo4j")
    assert failed["status"] == "failed" and not failed["database_validated"]


def test_flat_profile_runs_graph_diagnostic_and_repeat_apply_cases(flat):
    before = hashes(flat)
    result = run_suite(flat / "model.yaml", "tests/suite.yaml", profile="neo4j")
    assert result["valid"] and result["database_validated"] and result["targets_started"] == 3
    assert all(case["status"] == "passed" for case in result["cases"])
    assert hashes(flat) == before


def test_body_exception_removes_only_owned_container():
    target = DisposableNeo4j()
    with pytest.raises(RuntimeError, match="synthetic"):
        with target:
            raise RuntimeError("synthetic body failure")
    assert not target.active
    assert target._command(["inspect", target.name], missing_ok=True) is None


def test_random_token_with_leading_dash_has_option_safe_password(monkeypatch):
    monkeypatch.setattr("secrets.token_urlsafe", lambda _: "-synthetic-startup-token")
    with DisposableNeo4j() as target:
        assert query(target, "RETURN 1 AS ready")[0]["ready"] == 1


def test_changed_model_requires_explicit_migration(project, target):
    compiled, rows, context = state(project)
    writer = Neo4jWriter(target)
    writer.apply(compiled, preview(compiled, rows, context), context)
    edit(
        project,
        "modules/core_inventory/nodes.yaml",
        lambda d: d["device"]["labels"].append("AddedLabel"),
    )
    changed = compile_model(project / "project.yaml")
    with pytest.raises(ProjectError) as caught:
        writer.apply(changed, preview(changed, rows, context), context)
    assert caught.value.diagnostic["code"] == "NEO4J_MODEL_CHANGED"
