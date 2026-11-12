"""Run outside checkout after a wheel installation with [neo4j], explicitly using Docker."""

import json
import sys
import tempfile
from importlib.resources import files
from pathlib import Path

from graph_engine.suite_runner import run_suite


def copy_resources(source, destination):
    destination.mkdir()
    for child in source.iterdir():
        if child.is_dir():
            copy_resources(child, destination / child.name)
        else:
            (destination / child.name).write_bytes(child.read_bytes())


with tempfile.TemporaryDirectory(prefix="graph-engine-neo4j-wheel-") as temporary:
    root = Path(temporary).resolve()
    project = root / "project"
    copy_resources(files("graph_engine.resources").joinpath("demo", "modular"), project)
    result = run_suite(project / "project.yaml", "tests/neo4j-suite.yaml", profile="neo4j")
    assert result["valid"] and result["database_validated"], result
    assert result["cases"][0]["database"]["cleanup"] == "completed"
    assert not any(name.startswith("PySide6") for name in sys.modules)
print(json.dumps({"installed_neo4j_extra": "passed", "disposable_suite": "passed"}))
