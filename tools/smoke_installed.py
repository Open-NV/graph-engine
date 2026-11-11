"""Run outside the checkout with a wheel or rebuilt source distribution installed."""

import json
import sys
from importlib.resources import as_file, files

from graph_engine.cli import main
from graph_engine.ui.sample_data import run_fixture_checks
from graph_engine.validation import validate_document

assert main(["doctor"]) == 0
assert all(case["status"] == "Passed" for case in run_fixture_checks())
resources = files("graph_engine.resources")
with as_file(resources.joinpath("demo", "core", "model.yaml")) as path:
    assert validate_document(path) == []
assert not any(name.startswith("PySide6") for name in sys.modules)
print(json.dumps({"installed_package": "passed", "resources": "passed", "qt_imported": False}))
