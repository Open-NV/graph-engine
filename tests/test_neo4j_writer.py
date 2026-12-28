"""No Docker or driver connection is required for writer preflight and target policy."""

import builtins
import json
import subprocess
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_project import project as project

from graph_engine.cli import main
from graph_engine.compiler import compile_model
from graph_engine.fixture_input import load_dataset
from graph_engine.neo4j_target import OWNER_LABEL, DisposableNeo4j, driver_api
from graph_engine.neo4j_writer import Neo4jWriter, write_plan
from graph_engine.preview import preview
from graph_engine.project_files import ProjectError
from graph_engine.suite_runner import run_suite


def prepared(project, scope="writer-unit"):
    path = project / "project.yaml"
    compiled = compile_model(path)
    fixture = load_dataset(compiled, path, "tests/full-dataset.yaml")
    rows, context = json.loads(fixture.rows_json), json.loads(fixture.context_json)
    context["graph_scope_id"] = scope
    return compiled, rows, context


def test_plan_preserves_preview_keys_and_rejects_other_scopes(project):
    compiled, rows, context = prepared(project)
    result = preview(compiled, rows, context)
    graph, _, _ = write_plan(compiled, result, context)
    assert graph == json.loads(result.graph_json)
    with pytest.raises(ProjectError) as caught:
        write_plan(compiled, result, {**context, "graph_scope_id": "different"})
    assert caught.value.diagnostic["code"] == "NEO4J_INTENT_INVALID"


@pytest.mark.parametrize(
    "change", ["key", "reserved_property", "property_type", "remove_required", "endpoint", "label"]
)
def test_forged_intents_fail_before_target_access(project, change):
    compiled, rows, context = prepared(project)
    intents = preview(compiled, rows, context)
    graph = json.loads(intents.graph_json)
    node = next(item for item in graph["nodes"] if item["node"] == "core_inventory::device")
    if change == "key":
        node["key"] = "0" * 64
    elif change == "reserved_property":
        node["properties"]["_ngm_scope"] = "other"
    elif change == "property_type":
        node["properties"]["name"] = 17
    elif change == "remove_required":
        node["properties"].pop("name")
        node["remove"] = ["name"]
    elif change == "endpoint":
        graph["relationships"][0]["to"] = "0" * 64
    else:
        node["labels"] = ["Invalid`label"]
    with pytest.raises(ProjectError):
        write_plan(compiled, replace(intents, graph_json=json.dumps(graph)), context)


def test_writer_rejects_existing_or_closed_target():
    with pytest.raises(ProjectError):
        Neo4jWriter(object())
    with pytest.raises(ProjectError):
        Neo4jWriter(DisposableNeo4j())


@pytest.mark.parametrize("operation", ["", False, 0, [], {}, 1])
def test_explicit_invalid_operation_ids_fail_before_driver_access(project, monkeypatch, operation):
    compiled, rows, context = prepared(project)
    target = DisposableNeo4j()
    target.active = True
    writer = Neo4jWriter(target)
    monkeypatch.setattr(writer, "_constraints", lambda *_: pytest.fail("Database accessed"))
    with pytest.raises(ProjectError) as caught:
        writer.apply(compiled, preview(compiled, rows, context), context, operation_id=operation)
    assert caught.value.diagnostic["code"] == "NEO4J_OPERATION_INVALID"


def test_driver_extra_failure_is_actionable(monkeypatch):
    original = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == "neo4j":
            raise ModuleNotFoundError("missing optional driver")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    with pytest.raises(ProjectError) as caught:
        driver_api()
    assert caught.value.diagnostic["code"] == "NEO4J_EXTRA_REQUIRED"


def test_cleanup_checks_owned_resource_and_is_idempotent(monkeypatch):
    target = DisposableNeo4j()
    target._created = True
    commands = []

    def command(args, **kwargs):
        commands.append(args)
        return json.dumps({OWNER_LABEL: target._owner}) if args[0] == "inspect" else ""

    monkeypatch.setattr(target, "_command", command)
    target.close()
    target.close()
    assert commands[-1] == ["rm", "--force", "--volumes", target.name]
    assert len(commands) == 2


def test_cleanup_never_removes_foreign_container(monkeypatch):
    target = DisposableNeo4j()
    target._created = True
    calls = []

    def command(args, **kwargs):
        calls.append(args)
        return json.dumps({OWNER_LABEL: "another-owner"})

    monkeypatch.setattr(target, "_command", command)
    with pytest.raises(ProjectError) as caught:
        target.close()
    assert caught.value.diagnostic["code"] == "NEO4J_CLEANUP_FAILED"
    assert len(calls) == 1 and calls[0][0] == "inspect"


def test_remote_docker_engine_is_rejected_before_create(monkeypatch):
    target = DisposableNeo4j()
    calls = []
    monkeypatch.setattr("graph_engine.neo4j_target.driver_api", lambda: object())
    monkeypatch.setattr("shutil.which", lambda _: "/docker")

    def command(args, **kwargs):
        calls.append(args)
        return json.dumps("tcp://remote.invalid:2375")

    monkeypatch.setattr(target, "_command", command)
    with pytest.raises(ProjectError) as caught:
        target.__enter__()
    assert caught.value.diagnostic["code"] == "NEO4J_TARGET_FORBIDDEN"
    assert len(calls) == 1


def test_production_runtime_cannot_launch_disposable_test(project, monkeypatch):
    monkeypatch.setenv("GRAPH_ENGINE_RUNTIME", "production")
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "test",
                "--model",
                str(project / "project.yaml"),
                "--suite",
                "tests/suite.yaml",
                "--profile",
                "neo4j",
            ]
        )
    assert caught.value.code == 2


def test_neo4j_harness_failure_is_not_a_domain_success(project, monkeypatch):
    from test_project import edit

    edit(project, "tests/suite.yaml", lambda d: d["cases"][0].update(profiles=["neo4j"]))

    def unavailable(self):
        raise ProjectError("NEO4J_START_FAILED", "Synthetic setup failure", "test")

    monkeypatch.setattr(DisposableNeo4j, "__enter__", unavailable)
    result = run_suite(project / "project.yaml", "tests/suite.yaml", profile="neo4j")
    assert not result["valid"] and result["status"] == "error"
    assert not result["database_validated"] and result["targets_started"] == 0


def test_setup_failure_after_create_still_removes_owned_container(monkeypatch):
    target = DisposableNeo4j()
    calls = []

    def unavailable(*args, **kwargs):
        raise RuntimeError("synthetic driver construction failure")

    monkeypatch.setattr(
        "graph_engine.neo4j_target.driver_api",
        lambda: SimpleNamespace(GraphDatabase=SimpleNamespace(driver=unavailable)),
    )
    monkeypatch.setattr("shutil.which", lambda _: "/docker")
    monkeypatch.setattr("secrets.token_urlsafe", lambda _: "-generated-synthetic-value")

    def command(args, **kwargs):
        calls.append(args)
        if args[0] == "context":
            return json.dumps("unix:///local/docker.sock")
        if args[0] == "create":
            assert "NEO4J_AUTH" in args and not any("neo4j/" in arg for arg in args)
            assert kwargs["environment"]["NEO4J_AUTH"] == "neo4j/ge_-generated-synthetic-value"
            return "a" * 64
        if args[0] == "inspect":
            if "NetworkSettings" in args[2]:
                return json.dumps([{"HostIp": "127.0.0.1", "HostPort": "12345"}])
            return json.dumps({OWNER_LABEL: target._owner})
        return target.name

    monkeypatch.setattr(target, "_command", command)
    with pytest.raises(RuntimeError, match="synthetic"):
        target.__enter__()
    assert calls[-1] == ["rm", "--force", "--volumes", target.name]
    assert not target._created


def test_docker_missing_resource_and_error_output_are_sanitized(monkeypatch):
    target = DisposableNeo4j()
    target._docker, target._host = "/docker", "unix:///local/docker.sock"
    monkeypatch.setattr(
        "subprocess.run",
        lambda *a, **kw: subprocess.CompletedProcess(a, 1, b"", b"error: no such object: test"),
    )
    assert target._command(["inspect", target.name], missing_ok=True) is None
    monkeypatch.setattr(
        "subprocess.run",
        lambda *a, **kw: subprocess.CompletedProcess(a, 1, b"", b"synthetic-sensitive-value"),
    )
    with pytest.raises(ProjectError) as caught:
        target._command(["start", target.name])
    assert "synthetic-sensitive-value" not in str(caught.value)


def test_readback_property_order_is_stable():
    from graph_engine.preview import key

    model = {
        "nodes": {
            "n": {"labels": ["Node"], "properties": {k: {"type": "string"} for k in ("a", "z")}}
        },
        "relationships": {},
    }

    def digest(properties):
        row = dict(definition="n", key="1", labels=["Node"], properties=properties)
        tx = SimpleNamespace(run=lambda query, **kwargs: [row] if "labels(n)" in query else [])
        return key([Neo4jWriter._readback(None, tx, model, "example")])

    assert digest({"z": "2", "a": "1"}) == digest({"a": "1", "z": "2"})
    assert digest({"z": "2", "a": "1"}) != digest({"a": "1", "z": "3"})
