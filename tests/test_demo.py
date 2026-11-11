"""The small offline demo compares outcomes; it is not the future compiler."""

import json

from graph_engine.ui.sample_data import neighborhood, query_preview, run_fixture_checks


def test_stored_graph_and_negative_fixture_outcomes():
    cases = {case["id"]: case for case in run_fixture_checks()}
    assert all(case["status"] == "Passed" for case in cases.values())
    normal = cases["core_graph"]["actual"]
    assert len(normal["nodes"]) == 3
    assert len(normal["relationships"]) == 2
    assert cases["duplicate_row"]["actual"] == normal
    assert cases["missing_device"]["actual"]["diagnostics"] == ["IDENTITY_MISSING"]


def test_synthetic_traversal_respects_hop_and_node_limits():
    assert neighborhood("application", hops=0) == ["application"]
    assert neighborhood("application", hops=1) == ["application", "deployment"]
    result = neighborhood("application", hops=6, limit=3)
    assert len(result) == len(set(result)) == 3


def test_preview_keeps_input_as_parameters_and_caps_hops():
    value = "x'}) DETACH DELETE n //"
    preview = query_preview("server", value, 100, 30, "test-scope")
    query, rest = preview.split("\n\nParameters: ", 1)
    parameters = json.loads(rest.split("\n\n", 1)[0])
    assert value not in query
    assert "[*0..6]" in query
    assert parameters == {"value": value, "scope": "test-scope", "node_limit": 30}
    assert "No query is sent" in rest
