"""The base install and production path must remain headless."""

import json
import os
import subprocess
import sys

import pytest

from graph_engine.cli import main


def test_doctor_runs_in_clean_process_without_ui_import(tmp_path):
    environment = dict(os.environ, GRAPH_ENGINE_RUNTIME="production")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import json
import sys
from graph_engine.cli import main
assert main(['doctor']) == 0
assert not any(name.startswith('PySide6') for name in sys.modules)
assert 'graph_engine.ui.gui' not in sys.modules
""",
        ],
        cwd=tmp_path,
        env=environment,
        text=True,
        capture_output=True,
        check=True,
    )
    output = json.loads(result.stdout)
    assert output["runtime"] == "production"
    assert output["ui_enabled"] is False
    assert output["network_connections"] is False


@pytest.mark.parametrize("args", [[], ["--runtime", "local"]])
def test_environment_production_rejects_ui_even_with_local_override(monkeypatch, capsys, args):
    monkeypatch.setenv("GRAPH_ENGINE_RUNTIME", "production")
    with pytest.raises(SystemExit) as exc:
        main([*args, "ui"])
    assert exc.value.code == 2
    assert "headless" in capsys.readouterr().err
    assert "graph_engine.ui.gui" not in sys.modules


def test_explicit_production_flag_rejects_ui(monkeypatch, capsys):
    monkeypatch.delenv("GRAPH_ENGINE_RUNTIME", raising=False)
    with pytest.raises(SystemExit) as exc:
        main(["--runtime", "production", "ui"])
    assert exc.value.code == 2
    assert "headless" in capsys.readouterr().err


def test_default_command_does_not_launch_ui(monkeypatch, capsys):
    monkeypatch.delenv("GRAPH_ENGINE_RUNTIME", raising=False)
    assert main([]) == 0
    assert "usage:" in capsys.readouterr().out
    assert "graph_engine.ui.gui" not in sys.modules


def test_cli_distinguishes_parse_error_from_schema_failure(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GRAPH_ENGINE_RUNTIME", raising=False)
    path = tmp_path / "model.yaml"
    path.write_text("kind: []\n")
    assert main(["validate", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["valid"] is False
    path.write_text("kind: GraphModel\n")
    assert main(["validate", str(path)]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["phase"] == "structure"
    assert output["diagnostics"]


def test_cli_reports_missing_input_as_error(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GRAPH_ENGINE_RUNTIME", raising=False)
    assert main(["validate", str(tmp_path / "absent.yaml")]) == 2
    assert json.loads(capsys.readouterr().out)["valid"] is False
