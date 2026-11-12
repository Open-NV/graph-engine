"""Independent expected outcomes, negative failure detection, and harness isolation."""

import copy
import json

import pytest
from test_compiler_preview import flat as flat
from test_project import edit, hashes
from test_project import installed_pack as installed_pack
from test_project import project as project

from graph_engine.cli import main
from graph_engine.graph_compare import compare_graphs
from graph_engine.module_lock import resolve_modules
from graph_engine.project_files import ProjectError
from graph_engine.suite_runner import run_suite


def run(flat):
    return run_suite(flat / "model.yaml", "tests/suite.yaml")


def test_core_outcomes_and_profiles_are_honest_and_read_only(flat):
    before = hashes(flat)
    report = run(flat)
    assert report["valid"] and report["status"] == "passed"
    assert [case["status"] for case in report["cases"]] == ["passed", "passed", "passed", "not_run"]
    assert report["unexecuted_profiles"] == ["neo4j"]
    assert not report["release_ready"]
    assert report["cases"][0]["graph_digest"] == report["cases"][1]["graph_digest"]
    assert hashes(flat) == before


@pytest.mark.parametrize("mutation", ["property", "missing_node", "missing_edge", "wrong_identity"])
def test_incorrect_independent_expectations_are_detected(flat, mutation):
    def change(data):
        if mutation == "property":
            data["nodes"][0]["properties"]["name"] = "deliberately-incorrect"
        elif mutation == "missing_node":
            data["nodes"].pop()
            data["relationships"].pop()
        elif mutation == "missing_edge":
            data["relationships"].pop()
        else:
            data["nodes"][0]["identity"]["id"] = "a-different-source-record"

    edit(flat, "tests/expected/core.graph.json", change)
    before = hashes(flat)
    result = run(flat)
    assert not result["valid"] and result["status"] == "failed"
    assert result["cases"][0]["comparison"]["difference_count"] > 0
    assert hashes(flat) == before  # no baseline regeneration, even on failure


def test_subgraph_reports_ignored_business_state(flat):
    def subset(data):
        data["nodes"] = [data["nodes"][0]]
        data["nodes"][0]["properties"] = {}
        data["relationships"] = []

    edit(flat, "tests/expected/core.graph.json", subset)
    edit(
        flat,
        "tests/suite.yaml",
        lambda d: [
            case["expect"]["graph"].update(match="subgraph")
            for case in d["cases"]
            if case["expect"]["outcome"] == "success"
        ],
    )
    result = run(flat)
    assert result["valid"]
    assert result["cases"][0]["comparison"]["ignored"] == {
        "nodes": 2,
        "relationships": 2,
        "properties": 1,
    }


def test_malformed_expected_endpoint_is_harness_error(flat):
    edit(
        flat, "tests/expected/core.graph.json", lambda d: d["relationships"][0].update(to="unknown")
    )
    result = run(flat)
    assert result["status"] == "error"
    assert result["cases"][0]["diagnostics"][0]["code"] == "EXPECTED_ENDPOINT"


def test_duplicate_expected_refs_are_harness_error(flat):
    edit(flat, "tests/expected/core.graph.json", lambda d: d["nodes"][1].update(ref="switch"))
    result = run(flat)
    assert result["status"] == "error"
    assert result["cases"][0]["diagnostics"][0]["code"] == "EXPECTED_DUPLICATE"


def test_diagnostic_matching_is_exact(flat):
    edit(
        flat,
        "tests/suite.yaml",
        lambda d: d["cases"][2]["expect"]["diagnostics"][0].update(path="row.wrong"),
    )
    result = run(flat)
    assert result["cases"][2]["status"] == "failed"


def test_hash_failure_cannot_satisfy_domain_diagnostic(flat, capsys):
    (flat / "fixtures/interfaces.json").write_text("corrupt")
    assert main(["test", "--model", str(flat / "model.yaml"), "--suite", "tests/suite.yaml"]) == 2
    result = json.loads(capsys.readouterr().out)
    assert not result["valid"] and result["phase"] == "harness"
    assert result["diagnostics"][0]["code"] == "DATASET_HASH_MISMATCH"


def test_runner_crash_cannot_satisfy_expected_domain_error(flat, monkeypatch):
    def crash(*args):
        raise RuntimeError("sensitive exception contents")

    monkeypatch.setattr("graph_engine.suite_runner.preview", crash)
    result = run(flat)
    assert result["status"] == "error"
    assert result["cases"][0]["diagnostics"][0]["code"] == "HARNESS_INTERNAL"
    assert result["cases"][2]["status"] == "not_run"
    assert "sensitive exception contents" not in json.dumps(result)


def test_offline_idempotence_assertion_is_rejected(flat):
    edit(
        flat,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"]["assertions"].append(
            {"kind": "idempotence", "applications": 2}
        ),
    )
    result = run(flat)
    assert result["cases"][0]["status"] == "error"
    assert result["cases"][0]["diagnostics"][0]["code"] == "ASSERTION_PROFILE"


def test_modular_mac_paths_and_locked_replay(project, tmp_path, monkeypatch):
    report = run_suite(project / "project.yaml", "tests/suite.yaml")
    assert report["valid"] and report["cases"][0]["counts"] == {"nodes": 4, "relationships": 3}
    assert all(value["passed"] for value in report["cases"][0]["assertions"])
    resolve_modules(project / "project.yaml", tmp_path / "cache")
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    before = hashes(project)
    monkeypatch.setattr("socket.socket", lambda *_: pytest.fail("Network access"))
    monkeypatch.setattr("importlib.metadata.distribution", lambda *_: pytest.fail("Discovery"))
    locked = run_suite(
        project / "project.yaml", "tests/suite.yaml", locked=True, cache=tmp_path / "cache"
    )
    assert locked["valid"] and locked["locked"]
    assert hashes(project) == before


def test_wrong_path_direction_is_rejected_before_negative_assertion(project):
    edit(
        project,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"]["assertions"][3]["via"][0].update(direction="out"),
    )
    report = run_suite(project / "project.yaml", "tests/suite.yaml")
    assert not report["valid"] and report["status"] == "error"
    assert report["cases"][0]["diagnostics"][0]["code"] == "ASSERTION_PATH_TYPE"


def test_forbidden_path_fails_when_path_exists(project):
    edit(
        project,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"]["assertions"][2].update(exists=False),
    )
    report = run_suite(project / "project.yaml", "tests/suite.yaml")
    assert report["status"] == "failed"
    assert not report["cases"][0]["assertions"][2]["passed"]


def test_property_and_edge_assertions(flat):
    device = {
        "node": "device",
        "source": "nautobot",
        "identity": {"id": "00000000-0000-4000-8000-000000000001"},
    }
    interface = {
        "node": "interface",
        "source": "nautobot",
        "identity": {"id": "00000000-0000-4000-8000-000000000101"},
    }
    assertions = [
        {
            "kind": "property_equals",
            "entity": device,
            "property": "name",
            "equals": "demo-switch-01",
        },
        {
            "kind": "relationship_exists",
            "relationship": "has_interface",
            "from": device,
            "to": interface,
            "exists": True,
        },
    ]
    edit(
        flat,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"].update(assertions=json.loads(json.dumps(assertions))),
    )
    assert run(flat)["valid"]
    edit(
        flat,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"]["assertions"][0].update(equals="wrong"),
    )
    assert run(flat)["status"] == "failed"


def test_duplicate_actual_edges_cannot_disappear_in_comparison():
    graph = {
        "nodes": [],
        "relationships": [
            {"key": "x", "relationship": "a", "type": "A", "from": "a", "to": "b", "properties": {}}
        ],
    }
    actual = copy.deepcopy(graph)
    actual["relationships"].append(copy.deepcopy(actual["relationships"][0]))
    assert compare_graphs(graph, actual)["differences"][0]["field"] == "multiplicity"


def test_cli_exit_codes_and_suite_budget(flat, capsys, monkeypatch):
    args = ["test", "--model", str(flat / "model.yaml"), "--suite", "tests/suite.yaml"]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
    monkeypatch.setattr("graph_engine.suite_runner.MAX_SUITE_ROWS", 1)
    assert main(args) == 2
    assert not json.loads(capsys.readouterr().out)["valid"]


def test_no_applicable_cases_and_wrong_model_pointer_fail(flat):
    edit(
        flat, "tests/suite.yaml", lambda d: [case.update(profiles=["neo4j"]) for case in d["cases"]]
    )
    with pytest.raises(ProjectError) as caught:
        run(flat)
    assert caught.value.diagnostic["code"] == "SUITE_NO_CASES"
    edit(flat, "tests/suite.yaml", lambda d: d.update(model="queries/interfaces.graphql"))
    with pytest.raises(ProjectError) as caught:
        run(flat)
    assert caught.value.diagnostic["code"] == "SUITE_MODEL_MISMATCH"


def test_module_owned_suite_replays_without_installed_pack(
    project, installed_pack, tmp_path, monkeypatch
):
    import shutil

    edit(
        project,
        "project.yaml",
        lambda d: d.update(
            modules=[entry for entry in d["modules"] if entry["id"] == "core_inventory"]
        ),
    )
    cache = tmp_path / "cache"
    resolve_modules(project / "project.yaml", cache)
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    site, _ = installed_pack
    shutil.rmtree(site)
    monkeypatch.setattr("importlib.metadata.distribution", lambda *_: pytest.fail("Discovery"))
    report = run_suite(
        project / "project.yaml",
        "tests/suite.yaml",
        module="core_inventory",
        locked=True,
        cache=cache,
    )
    assert report["valid"] and report["locked"]


def test_absence_path_requires_existing_selector_nodes(project):
    edit(
        project,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"]["assertions"][3]["to"]["identity"].update(
            id="not-emitted"
        ),
    )
    report = run_suite(project / "project.yaml", "tests/suite.yaml")
    assert not report["valid"]
    assert not report["cases"][0]["assertions"][3]["passed"]


def test_traversal_and_input_byte_budgets_are_harness_errors(project, flat, monkeypatch):
    monkeypatch.setattr("graph_engine.suite_runner.MAX_TRAVERSAL_WORK", 1)
    report = run_suite(project / "project.yaml", "tests/suite.yaml")
    assert report["status"] == "error"
    assert report["cases"][0]["diagnostics"][0]["code"] == "SUITE_LIMIT"
    monkeypatch.setattr("graph_engine.suite_runner.MAX_SUITE_INPUT_BYTES", 1)
    assert run(flat)["status"] == "error"


def test_difference_report_is_bounded_and_array_order_matters():
    actual = {
        "nodes": [
            {"key": str(index), "node": "n", "labels": ["N"], "properties": {}}
            for index in range(250)
        ],
        "relationships": [],
    }
    comparison = compare_graphs({"nodes": [], "relationships": []}, actual)
    assert comparison["difference_count"] == 250 and comparison["truncated"]
    assert len(comparison["differences"]) == 100
    expected = {"nodes": [actual["nodes"][0]], "relationships": []}
    changed = copy.deepcopy(expected)
    expected["nodes"][0]["properties"]["values"] = [1, 2]
    changed["nodes"][0]["properties"]["values"] = [2, 1]
    assert compare_graphs(expected, changed)["difference_count"] == 1


def test_cli_failed_expectation_exits_one(flat, capsys):
    edit(
        flat,
        "tests/suite.yaml",
        lambda d: d["cases"][0]["expect"]["assertions"][0].update(equals=99),
    )
    assert main(["test", "--model", str(flat / "model.yaml"), "--suite", "tests/suite.yaml"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "failed"


def test_invalid_fixture_context_encoding_cannot_match_domain_error(flat):
    edit(
        flat,
        "tests/datasets/core/manifest.yaml",
        lambda d: d["context"].update(graph_scope_id="\ud800"),
    )
    report = run(flat)
    assert report["status"] == "error"
    assert report["cases"][0]["diagnostics"][0]["code"] == "FIXTURE_CONTEXT"


def test_row_exhaustion_stops_record_parsing_and_later_cases(flat, monkeypatch):
    from graph_engine import fixture_input

    parsed_rows = []
    original = fixture_input.parse_document

    def track(raw):
        result = original(raw)
        if isinstance(result, dict) and "data" in result:
            parsed_rows.extend(result["data"]["interfaces"])
        return result

    monkeypatch.setattr(fixture_input, "parse_document", track)
    monkeypatch.setattr("graph_engine.suite_runner.MAX_SUITE_ROWS", 2)
    report = run(flat)
    assert [case["status"] for case in report["cases"]] == ["passed", "error", "not_run", "not_run"]
    assert len(parsed_rows) == 2
    assert report["cases"][1]["diagnostics"][0]["code"] == "FIXTURE_LIMIT"
