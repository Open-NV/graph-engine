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
        help="Verify the lock and exact cached closure without discovery or fallback",
    )
    check.add_argument("--cache", type=Path)
    check.add_argument("--lockfile", help="Project-relative lock path")
    modules = commands.add_parser("modules", help="Resolve modules into an offline cache")
    module_commands = modules.add_subparsers(dest="module_command", required=True)
    resolve = module_commands.add_parser(
        "resolve", help="Cache verified content and propose a new lock"
    )
    resolve.add_argument("--project", type=Path, default=Path("project.yaml"))
    resolve.add_argument("--cache", type=Path)
    resolve.add_argument("--output", type=Path, help="New proposed lock path; never overwritten")
    init = commands.add_parser("init", help="Create an offline project from an installed pack")
    init.add_argument("--pack", choices=["nautobot"], required=True)
    init.add_argument("--output", type=Path, required=True)
    init.add_argument(
        "--example",
        action="store_true",
        help="Include a synthetic company extension and path tests",
    )
    upgrade = module_commands.add_parser(
        "upgrade", help="Validate or apply installed Nautobot pack pins"
    )
    upgrade.add_argument("--project", type=Path, default=Path("project.yaml"))
    upgrade.add_argument("--cache", type=Path)
    mode = upgrade.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", action="store_true")
    for command in ("compile", "preview", "test"):
        sub = commands.add_parser(
            command,
            help={
                "compile": "Compile a model",
                "preview": "Preview verified local inputs",
                "test": "Run an offline fixture suite",
            }[command],
        )
        sub.add_argument("--model", type=Path, required=True)
        sub.add_argument("--locked", action="store_true")
        sub.add_argument("--cache", type=Path)
        sub.add_argument("--lockfile")
        if command in {"preview", "test"}:
            sub.add_argument("--module", help="Use a selected module's fixture root")
        if command == "preview":
            sub.add_argument("--dataset", required=True, help="Root-relative GraphDataset manifest")
        if command == "test":
            sub.add_argument("--suite", required=True, help="Root-relative offline GraphTestSuite")
            sub.add_argument("--profile", choices=("offline", "neo4j"), default="offline")
            sub.add_argument("--target", choices=("disposable",), help="Runner-created Neo4j only")
    docs = commands.add_parser("model-docs", help="Generate private schema diagrams and references")
    docs.add_argument("--model", type=Path, required=True)
    docs.add_argument("--output", type=Path, required=True)
    docs.add_argument("--view", help="Select one qualified configured view")
    docs.add_argument("--locked", action="store_true")
    docs.add_argument("--cache", type=Path)
    docs.add_argument("--lockfile")
    site = commands.add_parser("docs", help="Build or verify a private versioned model site")
    site_commands = site.add_subparsers(dest="docs_command", required=True)
    build = site_commands.add_parser(
        "build", help="Build a new version under an existing output parent"
    )
    build.add_argument("--model", type=Path, required=True)
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--version", required=True)
    build.add_argument("--suite", required=True)
    build.add_argument("--module")
    build.add_argument("--view")
    build.add_argument("--locked", action="store_true")
    build.add_argument("--cache", type=Path)
    build.add_argument("--lockfile")
    verify = site_commands.add_parser(
        "verify", help="Verify receipt hashes and static links offline"
    )
    verify.add_argument("path", type=Path)
    ui = commands.add_parser("ui", help="Explicitly open the offline native prototype")
    ui.add_argument("--target", choices=("dev", "uat", "prod"), default="dev")
    args = parser.parse_args(argv)
    if (
        args.command in {"compile", "preview", "test", "model-docs"}
        and args.lockfile
        and not args.locked
    ):
        parser.error("--lockfile requires --locked")
    environment_runtime = os.environ.get("GRAPH_ENGINE_RUNTIME", "local")
    if environment_runtime not in {"local", "production"}:
        parser.error("GRAPH_ENGINE_RUNTIME must be local or production")
    runtime = "production" if "production" in {args.runtime, environment_runtime} else "local"
    if args.command == "test":
        if args.target and args.profile != "neo4j":
            parser.error("--target requires --profile neo4j")
        if args.profile == "neo4j" and runtime == "production":
            parser.error("Disposable database tests require the local runtime")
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
                        "locked_module_cache",
                        "nautobot_pack_init_upgrade",
                        "offline_compiler_preview",
                        "offline_suite_runner",
                        "model_diagrams_reference",
                        "private_versioned_model_sites",
                        "disposable_neo4j_writer",
                        "synthetic_demo_checks",
                        "optional_ui_prototype",
                    ],
                    "planned": [
                        "nautobot_reader",
                        "production_neo4j_deployment",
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
    if args.command == "docs":
        from .project_files import ProjectError

        try:
            if args.docs_command == "build":
                if args.lockfile and not args.locked:
                    parser.error("--lockfile requires --locked")
                from .site_builder import build_site

                report = build_site(
                    args.model,
                    args.output,
                    args.version,
                    args.suite,
                    module=args.module,
                    view=args.view,
                    locked=args.locked,
                    cache=args.cache,
                    lockfile=args.lockfile,
                )
            else:
                from .site_checks import verify_site

                report = verify_site(args.path)
        except ProjectError as exc:
            print(
                json.dumps(
                    {
                        "valid": False,
                        "phase": "docs",
                        "diagnostics": [exc.diagnostic],
                        "release_ready": False,
                    }
                )
            )
            return 1
        print(json.dumps(report, indent=2))
        return 0
    if args.command in {"compile", "preview", "test", "model-docs"}:
        from .compiler import compile_model
        from .fixture_input import load_dataset
        from .preview import PreviewError, preview
        from .project_files import ProjectError

        try:
            if args.command == "test":
                from .suite_runner import run_suite

                report = run_suite(
                    args.model,
                    args.suite,
                    module=args.module,
                    locked=args.locked,
                    cache=args.cache,
                    lockfile=args.lockfile,
                    profile=args.profile,
                )
                print(json.dumps(report, indent=2))
                return 0 if report["valid"] else 2 if report["status"] == "error" else 1
            compiled = compile_model(
                args.model, locked=args.locked, cache=args.cache, lockfile=args.lockfile
            )
            if args.command == "model-docs":
                from .model_docs import generate_model_docs

                print(json.dumps(generate_model_docs(compiled, args.output, args.view), indent=2))
                return 0
            report = compiled.report()
            if args.command == "preview":
                fixture = load_dataset(compiled, args.model, args.dataset, args.module)
                report = {
                    **preview(
                        compiled, json.loads(fixture.rows_json), json.loads(fixture.context_json)
                    ).report(),
                    "semantic_digest": compiled.semantic_digest,
                    "locked": compiled.locked,
                    "input_files": json.loads(fixture.files_json),
                }
        except (ProjectError, PreviewError) as exc:
            print(
                json.dumps(
                    {
                        "valid": False,
                        "phase": "harness"
                        if args.command == "test"
                        else "compile"
                        if isinstance(exc, ProjectError)
                        else exc.diagnostic["phase"],
                        "release_ready": False,
                        "diagnostics": [exc.diagnostic],
                    }
                )
            )
            return 2 if args.command == "test" else 1
        print(json.dumps(report, indent=2))
        return 0
    if args.command == "init" or (args.command == "modules" and args.module_command == "upgrade"):
        from .packs import initialize, upgrade
        from .project_files import ProjectError

        try:
            if args.command == "init":
                report = initialize(args.output, args.example)
            else:
                cache = (
                    args.cache or args.project.absolute().parent.resolve() / ".graph-engine/cache"
                )
                report = upgrade(args.project, cache, args.apply)
        except (OSError, RuntimeError, ProjectError) as exc:
            error = (
                exc
                if isinstance(exc, ProjectError)
                else ProjectError(
                    "WORKSPACE_IO",
                    "Check destination, permissions and available space. Init needs a new directory.",
                    "project.yaml",
                )
            )
            print(
                json.dumps(
                    {"valid": False, "release_ready": False, "diagnostics": [error.diagnostic]}
                )
            )
            return 1
        print(json.dumps(report, indent=2))
        return 0
    if args.command in {"project", "modules"}:
        from .project import load_project
        from .project_files import ProjectError

        try:
            from .module_lock import check_locked, resolve_modules

            try:
                cache = (
                    args.cache or args.project.absolute().parent.resolve() / ".graph-engine/cache"
                )
            except (OSError, RuntimeError) as exc:
                raise ProjectError(
                    "FILE_UNAVAILABLE", "Project directory cannot be resolved", args.project.name
                ) from exc
            if args.command == "modules":
                report = resolve_modules(args.project, cache, args.output)
            elif args.locked:
                report = check_locked(args.project, cache, args.lockfile).report()
            else:
                if args.lockfile:
                    parser.error("--lockfile requires --locked")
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
