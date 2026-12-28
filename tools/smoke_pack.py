"""Exercise installed data and the public CLI from a fresh directory."""

import csv
import json
import subprocess
import sys
from collections import Counter
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory


def cli(*args):
    result = subprocess.run(
        [sys.executable, "-m", "graph_engine", *args], capture_output=True, text=True
    )
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return json.loads(result.stdout)


pack = distribution("opennv-nautobot-models")
files = [str(path) for path in pack.files or []]
assert not any(f.endswith((".py", ".pth", ".so", ".dll")) for f in files)
assert sum(f.endswith(".graphql") for f in files) == 109
assert all(
    f"opennv_nautobot_models/{file}.csv" in files for file in ("models", "fields", "graphql")
)


def policies(table):
    path = pack.locate_file(f"opennv_nautobot_models/{table}.csv")
    with path.open(encoding="utf-8", newline="") as stream:
        return Counter(row["policy"] for row in csv.DictReader(stream))


models = policies("models")
fields = policies("fields")
assert models == {"node": 103, "adapter": 6, "exclude": 51}
assert fields["edge"] == 346 and fields["derived, documentation only"] == 7
assert fields["property"] == 308 and fields["identity"] == models["node"]
with TemporaryDirectory() as tmp:
    root = Path(tmp)
    standard = root / "inventory"
    report = cli("init", "--pack", "nautobot", "--output", standard)
    assert report["definitions"] == dict(nodes=103, relationships=353, mappings=249)
    assert report["version"] == pack.version and not (standard / "company").exists()
    project = standard / "project.yaml"
    assert cli("project", "check", "--project", project, "--locked")["locked"]
    assert not cli("modules", "upgrade", "--project", project, "--plan")["changed"]
    assert cli("model-docs", "--model", project, "--locked", "--output", root / "docs")["valid"]
    example = root / "sample"
    report = cli("init", "--pack", "nautobot", "--output", example, "--example")
    assert report["definitions"]["nodes"] == 109 and report["offline_suites"] == [
        "tests/suite.yaml"
    ]
    result = cli(
        "test", "--model", example / "project.yaml", "--locked", "--suite", "tests/suite.yaml"
    )
    case = result["cases"][0]
    assert case["counts"] == dict(nodes=22, relationships=24)
    assert len(case["assertions"]) == 4 and case["comparison"]["difference_count"] == 0
    print("Installed data, locked replay, diagrams and synthetic graph verified.")
