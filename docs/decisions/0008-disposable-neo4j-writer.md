# ADR 0008 Disposable Neo4j targets and bounded atomic writer

Status: accepted for local test targets.

Implement the writer against runner-owned disposable Community containers before
adding live source extraction or production target bindings. Pin a real tested
server image digest and keep its Python driver in an optional extra. Normal
offline commands and package installation create no services.

Use stable preview identities, managed uniqueness constraints and parameterized
node/relationship batches. Preserve unmanaged state and missing records. Validate
the retained graph after upserts to catch cardinality conflicts from retained
relationships. Compare persisted business state with independent expectations.

Bound the first writer to one atomic data transaction. Lock its scope control
record and commit the receipt with the domain data. This permits real rollback
and retry/replay tests without pretending that the future multi-transaction
planner, lease/fencing and durable-resume protocol already exists. Schema DDL is
separate. Model changes in an existing scope fail until migration support exists.

Each successful suite case gets a separate container, a loopback-only random port
and an in-memory credential. Cleanup can remove only the resource with the exact
ownership label; it must not prune or accept production bindings. Real-container
tests are explicit locally and required in CI. Raw Cypher assertions, production
deployment and live Nautobot compatibility are outside this increment.

References: [driver transactions](https://neo4j.com/docs/python-manual/current/transactions/),
[constraint capabilities](https://neo4j.com/docs/cypher-manual/current/schema/constraints/),
[upstream 5.26 changelog](https://github.com/neo4j/neo4j/wiki/Neo4j-5.26-changelog).
