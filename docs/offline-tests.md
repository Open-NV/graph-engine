# Offline fixture suites

Run one explicitly selected suite using the shared compiler and preview engine:

```sh
graph-engine test --model model.yaml --suite tests/suite.yaml
graph-engine test --model project.yaml --suite tests/suite.yaml --locked
```

The checkout includes the flat core example at
`src/graph_engine/resources/demo/core/model.yaml` and a combined inventory/MAC
project at `src/graph_engine/resources/demo/modular/project.yaml`. Both use
`--suite tests/suite.yaml`. The combined project proves owner-emitted interface
augmentation, normalized MAC deduplication, directed path existence and absence,
with four nodes and three edges. Expected facts are authored independently of
preview output. No baseline generation/update command is provided.

Exit codes are 0 for all selected offline cases passing, 1 for failed domain/graph
expectations, and 2 for harness/input/unsupported-feature errors. Reports identify
each case as passed, failed, error, or not_run, and list unexecuted profiles.
Successful offline execution always retains `release_ready: false`. Required
profiles are reported from the selected model/module manifest; this offline run
cannot satisfy Neo4j evidence or automated release gates. A missing applicable offline case fails.

Suite paths are relative to the model root. `--module ID` instead uses the selected
module's root and qualifies local reference names. `suite.model` must identify the
actual selected model/module manifest; it never selects another model. Test schema
reference fields now also accept `module::local` IDs, including dataset manifest
keys, expected nodes/edges, selectors and diagnostic mapping IDs. Project-owned
unqualified names must be unambiguous across compiled definitions. Test selectors
can inspect any compiled definition; they do not grant emission or property ownership.
Every compiled dataset and source alias must be supplied by the fixture context.

Locked suites use cached closure assets only, require unchanged local inputs and
the exact engine version, and discover no installed packages. Declare the suite in
project/module `testing.suites` before resolving a lock. A fixture for one module
cannot silently replace a complete mixed-project fixture. Standalone draft suites
may use additional contained local inputs, with their hashes reported separately.

For success cases the runner validates ExpectedGraph identities, unique refs/entity
keys, declared property types/canonical values, labels and directed endpoint types.
Source-record selectors require an explicit source alias; composite selectors do
not accept one. Expected edge discriminators must match their declared fields.
Actual data is always checked for emitted-projection model conformance first.

Exact comparison detects missing/extra nodes and edges, labels, all business
properties and multiplicity. Intent-only removal markers and runtime metadata are
not business properties. Subgraph comparison permits unlisted entities and extra
properties, reporting ignored counts; it cannot claim exact coverage. Included
labels/types/endpoints and specified property values still must match. Array order
and scalar types matter; no float tolerance is inferred. Differences have identity
keys and field names, with bounded expected/actual details and hashes for long values.

Offline assertions support node_count, relationship_count, property_equals,
relationship_exists, and path_exists. Selectors and typed path directions are
validated before domain execution, including negative assertions. Paths follow an
explicit ordered list of at most 32 relationship/direction steps. Both endpoints
must actually exist even when asserting absence, preventing vacuous success.
`property_equals: ... equals: null` asserts absence of an optional declared property;
other expected values must have the declared canonical type. Required properties
cannot be asserted absent. query_result and idempotence are Neo4j-only assertions;
placing them in an offline case is a harness error. No Cypher is executed.

Diagnostic cases can expect response/transform PreviewError diagnostics. Every
specified phase/code/mapping/path field must match, with no additional diagnostics.
Preview currently stops at the first domain failure, so multi-error expectations
fail. Compile, plan, and verify diagnostic cases are explicitly unsupported in this
runner. Corrupt hashes, malformed rows, missing bindings/artifacts, invalid expected
graphs, unsupported assertions and unexpected runner faults are harness errors and
can never satisfy expected domain rejections. Unexpected exceptions report a safe
generic HARNESS_INTERNAL diagnostic and fail the case.
Any harness error halts subsequent execution; remaining cases are explicitly
not_run. Ordinary failed graph/domain expectations do not halt the suite.

Budgets additionally limit suites to 64 cases, 1,000 assertions, 50,000 consumed rows,
with the remaining row allowance checked before reading record files and enforced
during consumption. Declared counts that cannot fit fail before parsing records.
Further limits are
64 MiB consumed record-file bytes (counting repeats), 100,000 comparison cells and
100,000 typed traversal work units. Case reports have a 16 MiB aggregate budget;
each comparison shows at most 100 differences and reports total/truncation. Preview,
file and parser limits remain active. No test writes authored inputs, expected
baselines, locks, graphs, caches, or evidence files. Redirect JSON explicitly if
you want a local report.

Python API: `run_suite(model_path, suite, module=None, locked=False, cache=None,
lockfile=None, profile="offline")` in `graph_engine.suite_runner`. Initial model/suite
errors raise ProjectError; per-case harness errors are returned as error cases.
The caller receives JSON-compatible results. Automatic all-suite discovery, parallel
execution, raw Cypher assertions, persistent evidence/release gating and capture
remain future increments.

The explicit [Neo4j profile](neo4j-tests.md) now provides disposable writer/readback tests. Offline execution remains the default.
