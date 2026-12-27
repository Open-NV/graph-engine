# ADR 0009 Public evaluation alpha

Status: accepted for 0.1.0a7. Supersedes the private bootstrap and the CI
artifact policy in ADRs 0001 and 0007.

Publish the Apache-2.0 engine and synthetic examples for local evaluation.
Model sites can contain authored configuration. Verify the synthetic site in
CI and discard it on the runner. Never upload generated model sites as part
of a software release. Private organization packs and workspaces remain separate.

Use an explicit maintainer dispatch on main. A build produces a wheel, source
archive and checksums. A second dispatch verifies the tagged GitHub assets,
retests them, then passes those files to an isolated PyPI Trusted Publishing
job. The maintainer can distribute the GitHub prerelease independently and
retry PyPI using the same bytes. See [release procedure](../releasing.md).
