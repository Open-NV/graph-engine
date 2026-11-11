# Security policy

Graph Engine is a private pre-alpha scaffold with no supported production release.
No live Nautobot or Neo4j operations are implemented. Until the first release,
fixes target `main`; published support windows will be listed with actual release
dates. The longer-term support policy is in the design and is not a present SLA.

## Reporting while private

Authorized repository collaborators can open a private-repository issue with a
sanitized summary and tag @ColtMercer to arrange a restricted follow-up. Such an
issue is visible to **all repository readers**. Do not include credentials,
production inventory, personal data, or a sensitive exploit in that first report.
Use an existing private channel with the maintainer if even the summary cannot
be shared with every reader. A broader security-contact method must be confirmed
before inviting external reporters.

Before public release, configure and test GitHub private vulnerability reporting
and publish its verified reporting URL here. A `SECURITY.md` file alone does not
enable that GitHub feature. Do not open a public issue containing vulnerability
details after the repository becomes public.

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

CI defaults to read-only repository permissions. Publishing is not configured
in this private scaffold. Future AI checks should read untrusted PR code without
write/secrets access; a separate trusted job may publish sanitized results. Never
run PR-controlled code under `pull_request_target` with privileged credentials.
