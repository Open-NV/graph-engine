# ADR 0007 Private versioned model sites

Status: accepted for private site builds. [ADR 0009](0009-public-alpha.md) supersedes CI artifact handling.

Build each version exclusively under an existing caller-owned parent, preserving
prior versions. Compose the same IR-driven model docs with explicitly declared,
sanitized narratives. Validate static targets/fragments offline; permit external
HTTP(S) hyperlinks without fetching and disallow embedded remote/active content.

Require passing offline tests against the identical semantic and source-content
digests. Publish only bounded summaries and input/report hashes, not raw captures,
diagnostics or differences. Never infer release readiness from offline success.
Record exact tools and effective private audience. Hash receipts prove internal
consistency, not authenticity of an untrusted publisher or execution evidence.

The original private CI/candidate workflows build only repository synthetic examples with
read-only permissions and pinned actions. A repository-privacy guard fails closed;
no public hosting or package publication is added. Artifacts expire after 14 days;
permanent hosting/public export and automated version promotion need separate work.
