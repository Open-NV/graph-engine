# Security policy

Graph Engine is an evaluation alpha. Security fixes target `main` and the
latest alpha. Earlier builds have no maintenance window. There is no
production support commitment. Live Nautobot and persistent database targets
remain outside this release. Disposable Neo4j tests require a trusted local
Docker daemon and explicit opt-in.

## Reporting a vulnerability

[Report a vulnerability privately on GitHub](https://github.com/Open-NV/graph-engine/security/advisories/new).
If the form is unavailable, ask @ColtMercer for a private contact channel
without disclosing any details. Never submit a vulnerability in a public
issue or pull request. Include the affected version, impact and synthetic
reproduction in the private report. Omit credentials and real inventory.

## Engineering expectations

Treat YAML, source rows, query text, package resources, and review context as
untrusted. Preserve size/depth limits, duplicate-key rejection, safe parsing,
scope ownership, parameterized queries, TLS verification, and bounded execution
as those capabilities are implemented. Structural schema validation is not an
authorization decision or a deployment safety guarantee.

The base application remains headless. Offline checks make no network requests.
Production credentials and private datasets never enter public examples or docs.
AI review execution needs its own data-access decision: do not send private code
or fixtures to a new provider merely because a role file exists.

Pull request CI has read-only repository permissions. Never run PR-controlled
code with secrets or write access. Only the dedicated release upload job
requests a GitHub OIDC token. See [release controls](docs/releasing.md).
