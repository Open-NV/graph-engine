# Evaluation alpha releases

The distribution is `opennv-graph-engine`, the import is `graph_engine` and
the command is `graph-engine`. The alpha covers local model tooling, synthetic
fixtures, a desktop prototype and a disposable Neo4j writer. It makes no live
Nautobot, production deployment or stable model compatibility promise.
Use the latest alpha for evaluation. Fixes target main and the latest alpha.
Each newer alpha ends maintenance for the previous one.

## Compatibility and upgrades

CI exercises Python 3.11–3.14 on Linux, with separate Python 3.12 checks for
Qt, docs, packaging and [disposable Neo4j](neo4j-tests.md). The optional Qt
dependency has platform-specific wheels. The Apache 2.0 license covers Graph
Engine. Separately installed dependencies have their own terms, including
[Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html).
The Neo4j server image is downloaded separately by the opt-in tests.

Keep models, queries, locks and caches outside the installation. Save the
previous environment and test an exact new pin in a fresh virtual environment.
Run `graph-engine doctor`, `graph-engine demo-check` and your [offline suites](offline-tests.md).
Compare the workspace against source control before accepting any proposed lock.
To roll back, switch back to the prior environment and its corresponding locks.
The first public alpha has no previous public release to upgrade from.

## Maintainer setup

Protect main with the aggregate CI check. Restrict the GitHub `pypi` environment
to main. Explicit release authorization can cover merge and dispatch without
any additional personal review or comment. Verify private vulnerability reporting
in the repository security settings. Configure a [pending PyPI publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
for `opennv-graph-engine`, owner `Open-NV`, repository `graph-engine`, workflow
`release.yml`, environment `pypi`. A pending publisher does not reserve a name.
Register opennv-nautobot-models separately with the same owner, repository,
workflow and environment. Never put a PyPI token in the repository.

## Release procedure

Select engine or models in both dispatches. Release the engine dependency
first. Use tags vVERSION for engine and models-vVERSION for the pack.
The pack candidate installs each archive against the published engine.

1. Update the version, compatibility notes and changelog by reviewed PR. Check
   licensing, dependency advisories, pinned action revisions, tracked files and
   release archives. Confirm both advisory reviews, maintainer authorization
   and green CI on the merged commit. Use synthetic examples throughout.
2. From main, dispatch **Alpha release** with the exact version (e.g. `0.1.0a7`)
   and an empty digest. Download the distributions artifact within 14 days.
   Inspect the contents, run `sha256sum -c SHA256SUMS` and record
   `sha256sum SHA256SUMS` independently. Keep the verified files.
3. Tag that commit using the selected package prefix. Create a GitHub prerelease with
   those three files, the checksum file digest, compatibility notes and links to
   review and test evidence. Verify the downloads. Check the tag still resolves
   to the tip of main before the next step.
4. Dispatch **Alpha release** on the same main commit with the version and
   reviewed digest in `publish_sha256`. Verify the main-only deployment policy.
   Only the isolated upload job receives OIDC permission. It checks the files
   again and uses the PyPA action with attestations enabled.
5. Check both PyPI file digests and attestations, install the exact version from
   PyPI in a new environment and run the quick checks above. Record publication
   status on the GitHub prerelease. For an upload failure inspect the destination
   before retrying. Reuse the reviewed files. Stop on partial uploads or
   mismatches and investigate before publishing a corrected version.

CI discards generated model sites. Permanent docs hosting, a stable release
channel and production support remain [design goals](design/architecture.md#github-to-pypi-release-sequence).
