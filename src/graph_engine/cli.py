"""Initial headless commands and explicit access to the offline desktop prototype."""

import argparse
import json
import os
from pathlib import Path

from . import __version__


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="graph-engine", description="OpenNV Graph Engine")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--runtime", choices=("local", "production"), default="local", help="Runtime policy"
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("doctor", help="Report implemented capabilities without connecting")
    validate = commands.add_parser("validate", help="Check document structure offline")
    validate.add_argument("path", type=Path)
    commands.add_parser("demo-check", help="Compare the three bundled synthetic core fixtures")
    ui = commands.add_parser("ui", help="Explicitly open the offline native prototype")
    ui.add_argument("--target", choices=("dev", "uat", "prod"), default="dev")
    args = parser.parse_args(argv)
    environment_runtime = os.environ.get("GRAPH_ENGINE_RUNTIME", "local")
    if environment_runtime not in {"local", "production"}:
        parser.error("GRAPH_ENGINE_RUNTIME must be local or production")
    runtime = "production" if "production" in {args.runtime, environment_runtime} else "local"
    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "doctor":
        print(
            json.dumps(
                {
                    "application": "Graph Engine",
                    "version": __version__,
                    "runtime": runtime,
                    "ui_enabled": False,
                    "network_connections": False,
                    "implemented": [
                        "structural_validation",
                        "synthetic_demo_checks",
                        "optional_ui_prototype",
                    ],
                    "planned": [
                        "module_resolver",
                        "semantic_compiler",
                        "nautobot_reader",
                        "neo4j_writer",
                    ],
                },
                indent=2,
            )
        )
        return 0
    if args.command == "validate":
        from .validation import DocumentError, validate_document

        try:
            diagnostics = validate_document(args.path)
        except (OSError, DocumentError) as exc:
            print(json.dumps({"valid": False, "phase": "structure", "error": str(exc)}))
            return 2
        print(
            json.dumps(
                {
                    "valid": not diagnostics,
                    "phase": "structure",
                    "diagnostics": diagnostics,
                    "note": "Structure only; source compatibility and graph semantics are not checked.",
                },
                indent=2,
            )
        )
        return 1 if diagnostics else 0
    if args.command == "demo-check":
        from .ui.sample_data import run_fixture_checks

        results = run_fixture_checks()
        print(
            json.dumps(
                {
                    "synthetic": True,
                    "results": [{k: r[k] for k in ("id", "status", "summary")} for r in results],
                },
                indent=2,
            )
        )
        return int(any(r["status"] != "Passed" for r in results))
    if runtime == "production":
        parser.error("Production runtime is headless; UI startup is prohibited")
    try:
        from .ui.gui import launch
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("PySide6"):
            parser.error("Install the optional UI extra: pip install 'opennv-graph-engine[ui]'")
        raise
    return launch(args.target)
