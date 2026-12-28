# Contributing to Graph Engine

Graph Engine is in alpha. The current human maintainer is
[@ColtMercer](https://github.com/ColtMercer). Contributions are licensed under
Apache 2.0; contribute only material you have the right to share. Disclose
substantial AI assistance and verify its output as you would any other code.

## Setup and checks

Create a virtual environment and install `.[dev,docs]` as shown in `README.md`.
The desktop is optional: install `.[ui]` only when working on it. Run:

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m pytest
.venv/bin/python -m mkdocs build --strict
.venv/bin/python -m build
.venv/bin/python -m twine check dist/*
```

On Windows use the executables under `.venv\Scripts\`.

Changes to package data or dependencies also require a clean wheel installation
outside the source checkout and `graph-engine doctor` / `graph-engine demo-check`.
The CI packaging job exercises this boundary. Live systems are not required for
the scaffold tests. Do not substitute production data for synthetic fixtures.

To exercise the pack, build the engine and pack separately with `python -m build`
and `python -m build packs/nautobot`. Install both wheels together in a clean
environment and run tools/smoke_pack.py from outside the checkout.

## Changes and decisions

Use focused branches and pull requests against `main`. Describe the trigger,
resulting behavior, scope, compatibility impact, and checks. Include a short
changelog entry for user-visible changes. Use an ADR in `docs/decisions/` for
identity changes, public contract changes, a new subsystem, a major dependency,
or a change to the headless/customization boundaries. Routine fixes need no ADR.

Consult the maintainer before expanding the roadmap or introducing an unrelated
framework. Preserve engine/model/workspace separation. Do not commit generated
sites, wheels, environments, private captures, credentials, or personal paths.
Update authored docs in the same PR; build output is disposable.

## Review flow

The primary writer implements changes. A project steward and technical reviewer
inspect the same commit independently using the files in `.agents/`. The writer
records the disposition of findings and reruns relevant checks after fixes.
Reviews of stale commits cannot stand in for review of modified code.

The maintainer can delegate merge and release in the original task after CI
and both advisory reviews pass. No separate comment or approval is needed. These review reports are not automatically
enforced GitHub approvals. Automatic reviewer providers are not configured yet.
See [AI review operation](docs/contributing/ai-review.md) for account choices.

Report suspected vulnerabilities according to [SECURITY.md](SECURITY.md).
Follow the [code of conduct](CODE_OF_CONDUCT.md).
