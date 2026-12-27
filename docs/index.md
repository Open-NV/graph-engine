# Graph Engine documentation

Graph Engine is a native Python application with a headless production path.
This repository implements read-only modular loading/composition validation,
structural document checks, packaging, a synthetic fixture demonstration, and an
optional desktop prototype. Offline module caches and proposed locks are supported;
[offline compilation and graph preview](compiler-preview.md) are implemented.
The [offline fixture runner](offline-tests.md) compares independently authored expectations.
[Model diagrams and references](model-docs.md) are generated from the same IR.
[Versioned private sites](model-sites.md) include authored narratives and bounded
offline evidence summaries; CI verifies synthetic previews without uploading them. Live integrations remain planned. See [cache and locks](module-locks.md). Start with the [modular loading guide](modular-loading.md).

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

[Disposable Neo4j tests](neo4j-tests.md) exercise the bounded writer against real Community targets before live extraction.
