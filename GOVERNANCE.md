# Governance

Graph Engine is maintained by OpenNV. Initially, @ColtMercer is the human
maintainer and decision owner. The Apache 2.0 project covers the engine
and bundled synthetic examples. Keep private model packs, credentials and
workplace data outside the public repository.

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
