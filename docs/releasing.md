# Release readiness

The repository is private. **The release workflow only builds artifacts.** It
does not create a GitHub Release, publish to PyPI, enable a public documentation
site, or expose source outside authorized repository access.

The distribution is `opennv-graph-engine`; the Python import is `graph_engine`
and the CLI is `graph-engine`. The development version is `0.1.0a6`. No PyPI name
reservation or release is implied by that metadata.

## Before the first published release

1. Complete the relevant implementation and compatibility gates in the design.
2. Confirm the distribution name and ownership in PyPI and TestPyPI.
3. Decide explicitly whether the code may be public; public PyPI publication
   exposes the wheel/source distribution even when GitHub remains private.
4. Configure protected publishing environments and PyPI Trusted Publishers for
   the exact repository/workflow/environment. Do not store a broad personal token.
5. Add a publishing job that consumes the already tested artifacts. It must
   remain disabled until public-release authorization and setup are complete.
6. Verify license/notices, source docs, support dates, private vulnerability
   reporting, wheel resources, sdist rebuild, clean installation, and upgrade tests.
7. Run both AI review perspectives and record the human release decision.

Publish immutable versions, retain prior docs/model artifacts, and record hashes
and provenance. Failed destinations are retried with the same tested bytes.
Model-pack updates remain independent of engine updates; pip installation cannot
rewrite user modules, queries, documentation, or model locks.

The longer-term [release and upgrade design](design/architecture.md#distribution-releases-and-upgrades)
includes maintenance windows, candidate channels, and recovery rules. Those are
implementation targets, not claims that the scaffold already enforces them.
