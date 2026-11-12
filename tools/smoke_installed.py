"""Run outside the checkout with a wheel or rebuilt source distribution installed."""

import json
import sys
import tempfile
from importlib.resources import as_file, files
from pathlib import Path

from graph_engine.cli import main
from graph_engine.compiler import compile_model
from graph_engine.fixture_input import load_dataset
from graph_engine.model_docs import generate_model_docs
from graph_engine.module_lock import check_locked, resolve_modules
from graph_engine.preview import preview
from graph_engine.project import load_project
from graph_engine.suite_runner import run_suite
from graph_engine.ui.sample_data import run_fixture_checks
from graph_engine.validation import validate_document

assert main(["doctor"]) == 0
assert all(case["status"] == "Passed" for case in run_fixture_checks())
resources = files("graph_engine.resources")
with as_file(resources.joinpath("demo", "core", "model.yaml")) as path:
    assert validate_document(path) == []


def copy_resources(source, destination):
    destination.mkdir()
    for child in source.iterdir():
        target = destination / child.name
        if child.is_dir():
            copy_resources(child, target)
        else:
            target.write_bytes(child.read_bytes())


with tempfile.TemporaryDirectory(prefix="graph-engine-modular-") as temporary:
    temporary = Path(temporary).resolve()
    project = Path(temporary) / "project"
    copy_resources(resources.joinpath("demo", "modular"), project)
    result = load_project(project / "project.yaml")
    assert result.report()["definitions"]["nodes"] == 3
    assert result.model["relationships"]["acme_mac::has_mac"]["from"] == "core_inventory::interface"
    cache = Path(temporary) / "cache"
    resolve_modules(project / "project.yaml", cache)
    (project / "model-lock.yaml.proposed").rename(project / "model-lock.yaml")
    assert check_locked(project / "project.yaml", cache).locked
    assert compile_model(project / "project.yaml", locked=True, cache=cache).locked
    flat = temporary / "flat"
    copy_resources(resources.joinpath("demo", "core"), flat)
    compiled = compile_model(flat / "model.yaml")
    fixture = load_dataset(compiled, flat / "model.yaml", "tests/datasets/core/manifest.yaml")
    result = preview(
        compiled, json.loads(fixture.rows_json), json.loads(fixture.context_json)
    ).report()
    assert len(result["nodes"]) == 3 and len(result["relationships"]) == 2
    assert run_suite(flat / "model.yaml", "tests/suite.yaml")["valid"]
    assert run_suite(project / "project.yaml", "tests/suite.yaml", locked=True, cache=cache)[
        "valid"
    ]
    docs = temporary / "model-docs"
    compiled = compile_model(project / "project.yaml", locked=True, cache=cache)
    assert generate_model_docs(compiled, docs)["valid"]
    assert (docs / "diagrams/overview.svg").is_file()
assert not any(name.startswith("PySide6") for name in sys.modules)
assert "neo4j" not in sys.modules
print(json.dumps({"installed_package": "passed", "resources": "passed", "qt_imported": False}))
