"""Headless document/project checks and explicit access to the offline desktop prototype."""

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
    project = commands.add_parser("project", help="Inspect modular YAML projects offline")
    project_commands = project.add_subparsers(dest="project_command", required=True)
    check = project_commands.add_parser("check", help="Load and validate an unlocked modular draft")
    check.add_argument("--project", type=Path, default=Path("project.yaml"))
    check.add_argument(
        "--locked",
        action="store_true",
        help="Reserved; fails until locked cache validation is implemented",
    )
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
                        "modular_draft_validation",
                        "synthetic_demo_checks",
                        "optional_ui_prototype",
                    ],
                    "planned": [
                        "locked_module_cache",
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
    if args.command == "project":
        from .project import load_project
        from .project_files import ProjectError

        if args.locked:
            print(
                json.dumps(
                    {
                        "valid": False,
                        "phase": "composition",
                        "locked": False,
                        "release_ready": False,
                        "diagnostics": [
                            {
                                "code": "LOCK_VALIDATION_UNSUPPORTED",
                                "message": "Locked cache validation is not implemented; no draft fallback was attempted.",
                            }
                        ],
                    }
                )
            )
            return 2
        try:
            report = load_project(args.project).report()
        except ProjectError as exc:
            print(
                json.dumps(
                    {
                        "valid": False,
                        "phase": "composition",
                        "locked": False,
                        "release_ready": False,
                        "diagnostics": [exc.diagnostic],
                    }
                )
            )
            return 1
        print(json.dumps(report, indent=2))
        return 0
    if runtime == "production":
        parser.error("Production runtime is headless; UI startup is prohibited")
    try:
        from .ui.gui import launch
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("PySide6"):
            parser.error("Install the optional UI extra: pip install 'opennv-graph-engine[ui]'")
        raise
    return launch(args.target)
