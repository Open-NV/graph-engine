# ADR 0002 Read-only modular draft loading

Status: accepted for the first core-engine implementation.

Implement `graph-engine project check` as an offline, read-only operation over
explicitly selected local modules and already installed unpacked data packs.
Use metadata/file manifests rather than importing pack code. Dependencies constrain
one explicit version of each module; no index lookup, implicit installation,
directory glob, deep merge, or override participates in composition.

Keep the existing flat GraphModel contract unchanged. Add separate project/module
schemas, reuse flat definition descriptors for fragments, and widen only known
reference fields to support qualified IDs. Register bundled schemas in memory
with no retrieval callback. Pin compatibility semantics to explicit PEP 440
prerelease selection instead of a library's changing defaults.

Static module composition now checks reference access, dependency/version graphs,
identity namespaces, property extension ownership, mapping shapes, and declared
file containment/integrity. It returns portable file hashes and definition source
locations. It does not produce execution intents or certify GraphQL, fixture
outcomes, graph cardinality, deployment safety, or release readiness.

Support authored project/module documentation and test-file closure using the
existing test-document contracts. Cross-module assertion/expected-graph semantics
remain for the test compiler. Do not silently reinterpret those contracts.

Locked validation requires an immutable cache and a reviewed lock contract. Until
that exists, `--locked` fails instead of resolving from mutable installed files.
An unlocked draft leaves an existing lock untouched and explicitly reports that
it was not checked. Package installation has no workspace migration hooks.

Use conservative aggregate budgets and reject all symlinks/reparse points in
listed content. POSIX no-follow directory traversal prevents path races through
untrusted module components; portable fallback checks do not claim an atomic
snapshot. Package signatures and authenticity are separate future concerns.

The engine remains headless. This feature adds no GUI, service, provider, or
automatic review integration. Two portable reviewer roles and human-directed
merge/release authority remain the project policy.
