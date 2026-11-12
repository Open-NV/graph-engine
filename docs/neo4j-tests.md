# Disposable Neo4j writer tests

The Neo4j profile uses the real writer against fresh, runner-owned Community
containers. It consumes stored GraphDataset inputs through the same compiler and
preview engine, reads back persisted business state, compares independently
authored ExpectedGraph files, and evaluates typed count/property/edge/path
assertions. Every success case is applied at least twice; an idempotence assertion
may request two to five applications. Separate cases have separate containers.

From an activated checkout environment, install the optional driver:

```sh
python -m pip install -e '.[dev,neo4j]'
graph-engine test --model src/graph_engine/resources/demo/modular/project.yaml --suite tests/neo4j-suite.yaml --profile neo4j --target disposable
graph-engine test --model src/graph_engine/resources/demo/core/model.yaml --suite tests/suite.yaml --profile neo4j --target disposable
```

Docker must already be running on Linux or macOS with a local Unix-socket engine.
The profile downloads the pinned upstream image on first use. Native Windows
Docker endpoints are currently unsupported. The tested server is Neo4j **5.26.33
Community**, pinned to a multi-architecture image digest; the optional Python
driver is version 6.x. Exact image/server/driver versions appear in each database
case result. No Enterprise multi-database support is required.

`--profile offline` remains the default and starts no containers or database
connections. The Neo4j profile accepts only `--target disposable` (also its
implicit target). Existing database URIs, credentials and target bindings are not
accepted. The production runtime rejects disposable database tests. Missing driver,
Docker, startup or cleanup failures are harness errors, never expected domain
successes. Transform diagnostics can pass without starting a target; reports
separately state `targets_started` and `database_validated` so diagnostic-only
suites cannot claim database validation. Raw `query_result` assertions remain
unsupported and fail explicitly.

## Resource ownership

The runner creates a random container name and ownership label, an in-memory
password, a random IPv4-loopback Bolt port, temporary database/log filesystems,
and CPU/memory limits. HTTP/HTTPS listeners are disabled. Credentials are passed
through the Docker subprocess environment and never included in reports or saved
to authored files. Driver telemetry and database usage reports are disabled.

Cleanup checks the exact container's ownership label and removes only that
container and its anonymous volumes, including after body/setup failures. It
never prunes Docker or deletes preexisting databases. Reports mark cleanup complete
only after it succeeds. Process termination that prevents Python cleanup, Docker
daemon loss, or host failure can leave a container; inspect `graph-engine-test-*`
resources and their `io.opennv.graph-engine.test-owner` labels before removing
anything. Container names are included in successful case reports. Access to the
local Docker daemon is trusted; hostile concurrent daemon administration is outside
this ownership contract.

## Writer contract

`Neo4jWriter(target).apply(compiled, preview_result, context, operation_id=...)`
accepts only an active runner-created target. It rechecks keys, scope, endpoint
types, labels, property types and declared removal ownership before database
operations. It creates and verifies managed uniqueness constraints, then uses
parameterized UNWIND batches of 100, with nodes before relationships. Graph
identifiers come from validated compiler definitions; values remain parameters.
Date/datetime properties and their lists use native Neo4j temporal values and
normalize back to the model's canonical strings for comparison.

Each application is one bounded data transaction: at most 2,000 nodes, 5,000
relationships and 8 MiB of intents/readback. A target-side scope-control write
holds the scope lock throughout upserts, readback, conformance checks and receipt
creation. Repeated or concurrent applies preserve one domain projection. A receipt
commits in the same transaction; retrying the same operation ID/payload returns a
replay without rewriting domain state. Reusing that ID for different intents fails.
Replaying an older receipt returns current readback rather than restoring old data.

Missing properties retain existing values; explicit removals affect only declared
properties. Unmanaged properties, labels, records and relationships are retained.
Comparisons project declared properties/model labels, excluding unrelated fields
and reserved metadata. Missing records are retained. Conformance checks examine
the complete retained scope, so a rewire that would leave two interface owners
fails and rolls back. No placeholder endpoints are created.

Domain changes, scope-control changes and receipts roll back together on a
transaction failure. Schema constraints are separate DDL operations and may remain
after a failed apply. Metadata records managed key/scope/definition, identity,
source instance/namespace, creating/last-seen operation and intent hash. Receipts
and scope records are excluded from business graph comparisons.

This is the bounded writer/test-target increment. A changed semantic model digest
in an existing scope requires an explicit migration and currently fails. Production
bindings, streaming multi-transaction plans, leases/fencing across resumable runs,
durable local checkpoints, migration/upgrade tooling and live Nautobot extraction
remain planned. The one-transaction scope lock is not advertised as that production
deployment protocol. Database tests retain `release_ready: false`.

## Regression checks

Ordinary pytest runs stay offline and skip the real-container module. To opt in:

```sh
GRAPH_ENGINE_NEO4J_TESTS=1 python -m pytest -q tests/test_neo4j_integration.py
```

CI has a required disposable-Neo4j job with this switch. Tests exercise readback,
repeat applies, receipt replay and payload conflict, simulated lost-response
callback replay, concurrent writers, scope separation, missing/null policies,
native temporal types, literal query-like strings, unmanaged data preservation,
retained cardinality conflicts, rollback and cleanup. Independently authored
incorrect expectations must fail; fixtures are never regenerated from actuals.

The CI job also installs a built wheel with `[neo4j]` outside the checkout and runs
the bundled modular suite. Base-package smoke checks confirm the optional driver
and Qt are not imported. No live Nautobot system is used.
