# Graph Engine

Graph Engine is OpenNV's Python application for defining, validating, documenting,
and eventually deploying Nautobot data models into Neo4j property graphs.

**Alpha for local evaluation.** The core loads local and installed data-pack modules,
validates their composition, and reports file provenance without modifying
authored sources. It also provides structural document checks, synthetic fixture
checks, design documentation, and an optional native Python UI prototype.
Explicit module resolution now creates a content-addressed cache and proposed lock.
Offline compilation and graph preview now execute stored inputs. Disposable Neo4j writer tests are available through the optional `[neo4j]` extra.
Live Nautobot access and production deployment remain planned. See [compiler and preview](https://github.com/Open-NV/graph-engine/blob/main/docs/compiler-preview.md).

## Install the alpha

Use Python 3.11 or newer in a fresh virtual environment. Check the
[release notes](https://github.com/Open-NV/graph-engine/releases) for the
published files. To install version `0.1.0a8` from PyPI once available, run

```sh
python -m pip install "opennv-graph-engine==0.1.0a8"
graph-engine doctor
graph-engine demo-check
```

For the desktop prototype, documentation builder and disposable database tests,
install `"opennv-graph-engine[ui,docs,neo4j]==0.1.0a8"` instead. Run
`graph-engine ui --target dev` on a desktop. The database tests require
a local Docker engine on Linux or macOS. Keep workplace data in a separate
private workspace. Use only synthetic data for public issues and examples.

## Nautobot 3.0.11 model

Install the separately versioned data pack to explore 103 standard node
definitions, then create an offline workspace. Use a new directory each time.

```sh
python -m pip install "opennv-nautobot-models==0.1.0a1"
graph-engine init --pack nautobot --output inventory
graph-engine init --pack nautobot --example --output sandbox
graph-engine test --model sandbox/project.yaml --suite tests/suite.yaml --locked
```

See [private extensions, diagrams and upgrades](https://github.com/Open-NV/graph-engine/blob/main/docs/nautobot-pack.md).

## Local installation

For development, run these commands from a source checkout.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev,docs]'
.venv/bin/graph-engine doctor
.venv/bin/graph-engine demo-check
```

On Windows, use `.venv\Scripts\python.exe` and `.venv\Scripts\graph-engine.exe`.
For the desktop prototype, install `.[ui]` into the same environment and run:

```sh
.venv/bin/python -m pip install -e '.[ui]'
.venv/bin/graph-engine ui --target dev
.venv/bin/graph-engine ui --target uat
.venv/bin/graph-engine ui --target prod
```

All three targets use synthetic data in the prototype. The UI opens no web
listener and makes no database connections. It uses PySide6 Qt Widgets; no
JavaScript, Django, React, or embedded browser is involved. Installing the UI
extra never starts a window. `GRAPH_ENGINE_RUNTIME=production` or
`graph-engine --runtime production ...` prohibits UI startup; a production
environment setting cannot be overridden with `--runtime local`.

The UI also needs the operating system's Qt graphics libraries. On the Ubuntu
CI image, `libegl1` supplies the required `libEGL.so.1`, even when rendering
offscreen. A desktop session additionally needs its platform's display libraries.
These are optional desktop prerequisites; the base engine does not need them.

`graph-engine validate path/to/document.yaml` checks one flat model, project,
module, or supported test document's structure only. Use the project command to
load the declared file closure and validate module composition:

```sh
.venv/bin/graph-engine project check --project src/graph_engine/resources/demo/modular/project.yaml
```

It checks dependencies, version ranges, exports, qualified references, property
ownership, mapping identity shapes, endpoints, and file integrity. The JSON
report explicitly says `locked: false` and `release_ready: false`.
`modules resolve` creates a proposed lock and cache. `project check --locked`
verifies and replays that closure without package discovery or fallback. See the
[cache and lock guide](https://github.com/Open-NV/graph-engine/blob/main/docs/module-locks.md) and [modular loading guide](https://github.com/Open-NV/graph-engine/blob/main/docs/modular-loading.md).

The structural/composition commands do not execute transformations. `preview`
executes stored inputs and `test` compares independently authored expectations;
see [offline tests](https://github.com/Open-NV/graph-engine/blob/main/docs/offline-tests.md). Live GraphQL and production database bindings
remain planned. See [disposable Neo4j tests](https://github.com/Open-NV/graph-engine/blob/main/docs/neo4j-tests.md) for real writer/readback tests. `model-docs` generates private SVG/Mermaid diagrams and complete
references from the same compiler; see [model documentation](https://github.com/Open-NV/graph-engine/blob/main/docs/model-docs.md).
`docs build` assembles private versioned sites with matching offline test summaries;
see [site builds and previews](https://github.com/Open-NV/graph-engine/blob/main/docs/model-sites.md). `demo-check` remains the three-case Device/Interface fixture
demonstration, separate from the offline fixture suite runner.

The current structural checker accepts at most 1 MiB, 64 nesting levels, 512
items per sequence, 1,024 entries per mapping, and 20,000 parser events. It reports
up to 100 schema errors plus an explicit truncation marker. These conservative
scaffold limits apply to YAML and JSON before schema evaluation; they are not
production graph-size limits. JSON exponent numbers retain their numeric type.

## Development

Activate the source environment from Local installation before running checks.

```sh
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m mkdocs build --strict
.venv/bin/python -m build
.venv/bin/python -m twine check dist/*
```

CI checks the built package in a clean environment outside the source checkout.
The documentation site is static HTML/CSS with no JavaScript. Authored docs live
in `docs/`; generated sites, wheels, local captures, and reviewer outputs are
ignored. Do not put organization model sources inside `site-packages`.

## Project organization

- [Design and implementation plan](https://github.com/Open-NV/graph-engine/blob/main/docs/index.md)
- [Contributing](https://github.com/Open-NV/graph-engine/blob/main/CONTRIBUTING.md), [governance](https://github.com/Open-NV/graph-engine/blob/main/GOVERNANCE.md), and [security](https://github.com/Open-NV/graph-engine/blob/main/SECURITY.md)
- [Three contributor roles](https://github.com/Open-NV/graph-engine/blob/main/.agents/README.md) and [review workflow](https://github.com/Open-NV/graph-engine/blob/main/docs/contributing/ai-review.md)
- [Release readiness](https://github.com/Open-NV/graph-engine/blob/main/docs/releasing.md)
- [Change history](https://github.com/Open-NV/graph-engine/blob/main/CHANGELOG.md)

The core architectural requirement is that engine upgrades preserve separately
owned custom modules, queries, tests, documentation, and dependency locks.
Reusable packs and organization workspaces have independent versioning.

Licensed under [Apache 2.0](https://github.com/Open-NV/graph-engine/blob/main/LICENSE), following existing OpenNV projects.
