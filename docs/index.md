# Graph Engine documentation

Graph Engine is a native Python application with a headless production path.
This repository currently implements packaging, structural document checks, a
synthetic fixture demonstration, and an optional desktop prototype. The graph
compiler and live integrations remain planned.

## Design

- [Architecture, native UI, validation, releases, and upgrades](design/architecture.md)
- [Flat and modular YAML contracts](design/model-specification.md)
- [Implementation milestones and acceptance gates](design/implementation-plan.md)

## Working on the project

- [AI reviewer operation and GitHub identities](contributing/ai-review.md)
- [Review report template](contributing/review-template.md)
- [Release readiness and publishing setup](releasing.md)
- [Initial repository decisions](decisions/0001-foundation.md)

Authored documents stay in source control. Build the script-free static site with
`python -m mkdocs build --strict`; output goes to the ignored `site/` directory.
No documentation is publicly hosted by this scaffold.
