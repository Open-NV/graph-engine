# Governance

Graph Engine is maintained by OpenNV. Initially, @ColtMercer is the human
maintainer and decision owner. The repository is private until that maintainer
explicitly authorizes publication. Apache 2.0 licensing does not change its
GitHub visibility or authorize publishing private model data.

The primary coding assistant writes code; two separate reviewer contexts provide
project-stewardship and technical findings. They are contributor roles, not
three GitHub accounts or independent human maintainers. AI recommendations are
advisory. The maintainer decides scope, architecture disputes, contributor
access, releases, licensing changes, and exceptions to review policy.

Prefer a small core with explicit model contracts. Vendor/organization-specific
models belong in independently owned packs. Features should be supported by a
concrete workflow and testable behavior. Remove unused code rather than keeping
it as a speculative extension point.

Record significant decisions as ADRs. A superseding ADR records why a decision
changed; it does not silently rewrite graph identity or compatibility promises.
Document rejected/deferred review findings with reasoning. Escalate unresolved
tradeoffs to the maintainer.

GitHub settings are separate from written policy. Required checks, protected
branches, publishing environments, and bot permissions must be configured and
verified explicitly. Do not describe them as active merely because they appear
in this document.

At bootstrap on November 11, 2026, Open-NV uses GitHub Free and this repository
is private. CI and advisory reviews can run, but required protected-branch gates
are unavailable under that combination. Enforcing them while keeping the
organization repository private requires a suitable paid organization plan.
Do not change visibility to work around this limitation.
[GitHub protected-branch availability](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
