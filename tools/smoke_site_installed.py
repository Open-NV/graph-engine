"""Run outside the source checkout after installing the wheel/source archive with [docs]."""

import json
import sys
import tempfile
from importlib.resources import files
from pathlib import Path

from graph_engine.site_builder import build_site
from graph_engine.site_checks import verify_site


def copy_resources(source, destination):
    destination.mkdir()
    for child in source.iterdir():
        if child.is_dir():
            copy_resources(child, destination / child.name)
        else:
            (destination / child.name).write_bytes(child.read_bytes())


with tempfile.TemporaryDirectory(prefix="graph-engine-site-") as temporary:
    root = Path(temporary).resolve()
    project = root / "project"
    copy_resources(files("graph_engine.resources").joinpath("demo", "modular"), project)
    report = build_site(project / "project.yaml", root, "installed-smoke", "tests/suite.yaml")
    assert verify_site(report["output"])["valid"]
    assert not any(name.startswith("PySide6") for name in sys.modules)
print(json.dumps({"installed_docs_extra": "passed", "private_site_verification": "passed"}))
