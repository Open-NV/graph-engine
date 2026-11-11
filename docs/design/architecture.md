Status: Draft design for implementation. Version: 0.4. Date: November 11, 2026. Includes local dataset validation, an optional native desktop, PyPI/GitHub releases, and modular model packages isolated from engine upgrades. The production engine remains planned.

Name: Graph Engine. The `graph-engine` command, package names, and Python service interfaces below are proposed interfaces, not released software. The application is standalone; a Nautobot integration can be added later. This design does not require a change to Nautobot's underlying relational database.

# Product decisions

Build an open-source application that turns versioned Nautobot GraphQL queries and declarative YAML mappings into a Neo4j property graph. The same compiled model must drive data loading, model diagrams, reference documentation, and change reports. An engineer should define a relationship once and see its meaning, population rules, and documentation change together.

The resolved model package is the portable unit of work. A project composes independently versioned modules and locks their exact content; its release bundles the complete closure. The engine, reusable model packs, and organization workspace have separate ownership and upgrade paths. Environment bindings supply connection information and a stable deployment scope. A deployment records the immutable package digest and exact documentation release. Publishing a model does not imply graph deployment.

The initial implementation uses Python for the compiler and worker, the official Neo4j Python driver for target access, and a CLI for automation. An optional PySide6 Qt Widgets desktop workbench calls the same core library directly. The UI defaults to disabled; the production distribution runs headlessly without importing or installing Qt. No application web server or JavaScript runtime is part of the design.

| Decision | Initial behavior | Reason |
| --- | --- | --- |
| Model authority | Versioned YAML and query files | Reviewable definitions usable without the desktop UI |
| Graph authority | Explicit schema plus mappings | Query nesting alone does not establish identity or meaning |
| Source integration | Read-only Nautobot GraphQL | Supports core and exposed custom models |
| Target integration | Neo4j using a capability-checked writer | Keep a baseline that does not require Enterprise features or APOC |
| Loading | Full extraction followed by idempotent upserts | Establish correct identity and recovery before incremental sync |
| Missing objects | Retain in the first release | Absence may reflect permissions, filters, or incomplete extraction |
| Writers | One managed writer per graph scope | Make ownership and retry behavior tractable |
| Documentation | Generated static site plus authored explanations | Keep reference facts executable and narrative editable |
| Diagrams | Generated from the model, not discovered from current rows | Types with no current instances still belong in the schema |
| Public examples | Synthetic fixtures | Allow reproducible contributions without infrastructure access |
| Automated validation | Local versioned datasets plus reviewed expected graphs | Prove model conformance and domain outcomes before deployment |
| Distribution | PyPI wheel/sdist plus GitHub releases; optional UI/docs extras | Install through pip and keep production headless |
| Customization | Separate model modules and organization workspace; explicit dependency lock | Engine upgrades never overwrite custom sources |
| Documentation source | Authored Markdown and templates versioned beside code/models | Review and release documentation with the owning artifact |

Nautobot's GraphQL API is read-only, supports variables, and can execute saved queries. The adapter will import saved query text into a package; a release will not dereference a mutable saved query at execution time. [Nautobot GraphQL API](https://docs.nautobot.com/projects/core/en/stable/user-guide/platform-functionality/graphql/)

# Users and required workflows

Network engineers need to translate inventory and observations without writing a custom ETL script for each model. Application owners need to understand how server, endpoint, and load-balancer records connect to their application identifiers. Platform maintainers need repeatable deployments, bounded permissions, and understandable failures. Contributors need a local demonstration that works without access to a private Nautobot instance.

The primary authoring workflow is: connect or import an offline schema; write GraphQL; inspect sample rows; define graph types and identities; map rows; preview emitted entities; inspect diagrams; validate fixtures; release the package; plan and execute a deployment; publish the release documentation.

A second workflow starts from an existing package: select a version, bind source and target connections, validate compatibility, inspect the change plan, run it, and trace any resulting node or relationship back to a mapping and source record.

A third workflow is documentation-only: compile a model and synthetic examples offline, render diagrams, build the reference site, and publish it without connecting to Nautobot or Neo4j.

| Requirement | Acceptance evidence |
| --- | --- |
| Standard inventory | Device, interface, and cable identities and relationships are preserved |
| Custom models | An exposed custom model can be mapped by adding package content without editing the runtime |
| Shared entities | A device returned in many rows becomes one node |
| Address context | Equal private IP strings in different namespaces do not merge |
| Evidence semantics | A learned MAC does not become a physical connection |
| Repeated execution | Reapplying an identical staged run adds no duplicate domain nodes or edges |
| Explainability | A mapping preview identifies source fields, normalization, keys, and emitted relationships |
| Automated documentation | Every declared type and property has generated reference coverage |
| Portability | A fixture-only package can be validated and documented on a clean contributor machine |
| Local dataset replay | Saved inputs reproduce outcomes without source connectivity |
| Outcome validation | Exact graphs, properties, relationships, paths, and expected errors are compared against reviewed assertions |

# Reference graph model

The engine is domain-independent within the Nautobot-to-Neo4j workflow. A bundled infrastructure model provides useful conventions rather than hardcoding CSI, particular plugin names, or a load-balancer vendor into the runtime.

| Domain | Node types | Identity and meaning |
| --- | --- | --- |
| Physical inventory | Device, Interface, Cable, Location, CableTermination where needed | Usually source instance, source model, and source UUID |
| Compute | Server, VirtualMachine, NIC | Distinguish physical hosts from VMs; do not merge by hostname |
| Addressing | MACAddress, IPAddress, Prefix, Namespace, VRF, L2Domain, VLAN | Explicit address context; VLAN number alone is not a global identity |
| Observations | MACLearningObservation, NeighborObservation | Identify the source observation or a documented tuple including observer and time |
| Load balancing | LoadBalancer, VirtualService, Pool, PoolMember, ServiceEndpoint | Configuration identity for listeners/pools; scoped IP, port, and protocol for endpoints |
| Global traffic | WideIP, DNSPool | Preserve the actual selection hierarchy when present |
| Applications | Application, ApplicationDeployment | Application business identity plus separately identified environment/site deployments |

`Server` may be an additional label on a `Device`; `NIC` may be an additional label on an `Interface`. A deployment package must choose one stable type identity for each physical record. It must not independently emit the same server as both a generic device entity and an unrelated server entity. VMs need their own identity namespace. CSI can be an Application property when its uniqueness and ownership are established; otherwise retain source-record identity and validate CSI separately.

```mermaid
flowchart LR
  dep["ApplicationDeployment"] -->|INSTANCE_OF| app["Application"]
  dep -->|RUNS_ON| server["Server"]
  server -->|HAS_INTERFACE| nic["NIC"]
  nic -->|HAS_MAC| mac["MACAddress"]
  nic -->|HAS_IP| ip["IPAddress"]
  nic -->|TERMINATES_ON| cable["Cable"]
  port["Switch interface"] -->|TERMINATES_ON| cable
  sw["Switch"] -->|HAS_INTERFACE| port
  dep -->|USES_ENDPOINT| endpoint["ServiceEndpoint"]
  endpoint -->|AT_IP| ip
  member["PoolMember"] -->|TARGETS| endpoint
  pool["Pool"] -->|HAS_MEMBER| member
  vs["VirtualService"] -->|ROUTES_TO| pool
  wip["WideIP"] -->|SELECTS| vs
```

The overview intentionally omits some intermediate objects. VIP listeners also connect to their frontend IP addresses. Insert DNSPool for wide-IP policies that use it. Add cable terminations, patch-panel ports, and breakout structure when the source requires them.

| Relationship | From and to | Fact class | Important qualification |
| --- | --- | --- | --- |
| HAS_INTERFACE | Device to Interface | Configured | Ownership, not observed forwarding |
| TERMINATES_ON | Interface or termination to Cable | Configured | Intermediate termination entities may be necessary |
| HAS_MAC | Interface to MACAddress | Configured | A MAC value does not uniquely identify a physical NIC |
| HAS_IP | Interface to IPAddress | Configured | Allow multiple addresses and shared assignments |
| OF_MAC | MACLearningObservation to MACAddress | Observed | Include observer, L2 context, and observation time elsewhere in the observation |
| LEARNED_ON | MACLearningObservation to Interface | Observed | May identify an uplink, not the endpoint's physical port |
| FOR_IP | NeighborObservation to IPAddress | Observed | Preserve address scope |
| RESOLVES_TO | NeighborObservation to MACAddress | Observed | A time-bound observation, not permanent ownership |
| INSTANCE_OF | ApplicationDeployment to Application | Configured | Separates business identity from a running deployment |
| RUNS_ON | ApplicationDeployment to Server | Configured | Inventory assertion, not proof of current process health |
| USES_ENDPOINT | ApplicationDeployment to ServiceEndpoint | Configured | Associate a service, not every application on a host |
| HOSTS | LoadBalancer to VirtualService | Configured | Preserve device/cluster context |
| LISTENS_ON | VirtualService to IPAddress | Configured | Listener also has protocol and port |
| ROUTES_TO | VirtualService to Pool | Configured | Policy conditions may require an intermediate rule node |
| HAS_MEMBER | Pool to PoolMember | Configured | Membership carries weight and health configuration |
| TARGETS | PoolMember to ServiceEndpoint | Configured | Endpoint identity includes network context |
| SERVED_BY | ServiceEndpoint to Server | Configured or explicitly derived | Do not infer solely from an unscoped IP string |

Configured, observed, and derived are mutually exclusive classifications of a relationship definition. If the same endpoints support different kinds of evidence, use separate definitions or evidence nodes. Derived shortcuts need an explicit derivation version and input lineage; arbitrary derivation execution is deferred beyond the first release. Initial packages may document planned derived edges without treating them as populated facts.

Reachability through this graph identifies potential dependencies. Outage conclusions require additional redundancy, health, routing, and failover semantics. The application must not label every reachable application as definitively down.

# System architecture

```mermaid
flowchart TD
  ui["Optional native Python UI"] --> api["Typed Python services"]
  cli["CLI"] --> core["Compiler and runtime library"]
  api --> core
  pkg["YAML, GraphQL, fixtures, narrative"] --> core
  core --> ir["Validated model IR and package digest"]
  ir --> worker["Extraction and deployment worker"]
  source["Nautobot GraphQL"] --> worker
  worker --> stage["Staged records and normalized intents"]
  stage --> plan["Target change plan"]
  plan --> writer["Neo4j writer"]
  writer --> graph["Neo4j graph"]
  ir --> tests["Automated test runner"]
  datasets["Local dataset bundles and expected graphs"] --> tests
  tests --> evidence["Outcome differences and coverage"]
  ir --> docs["Diagram and reference generators"]
  docs --> site["Versioned static documentation"]
  worker --> ledger["Run ledger and provenance"]
  writer --> ledger
```

The compiler emits a backend-neutral intermediate representation, or IR, of the declared model. The transformation engine emits instance intents, a separate artifact. Confusing those artifacts would make schema documentation depend on whatever records happened to be returned in one run.

| Component | Responsibilities | Exclusions |
| --- | --- | --- |
| Package loader | Safe YAML, local references, file hashes, format versions | Remote includes, execution of package code |
| Compiler | Type checking, identity contracts, mapping references, ownership, views | Network calls during offline compilation |
| Nautobot adapter | Schema inspection, query validation, pagination, bounded retries | Modifying Nautobot or assuming query results are authoritative |
| Transformation engine | Row contexts, normalization, identity resolution, intent generation | Arbitrary Python/Jinja evaluation |
| Planner | Compare managed target state with intended state and produce a scoped plan | Treating sampled data as a complete change plan |
| Neo4j writer | Constraints, batched writes, checkpoints, lease enforcement | Unscoped replacement of database content |
| Documentation builder | Reference pages, diagrams, cookbook fixtures, model differences | Accessing production credentials during public builds |
| Python services and optional native UI | Editing, bounded reads, previews, asynchronous jobs, exports | Web server, JavaScript runtime, or a second implementation of mapping semantics |
| Run store | Job states, leases, hashes, diagnostics, lineage | Being the business graph's source of truth |
| Test runner | Local dataset integrity, replay, model checks, expected outcomes, isolated Neo4j verification | Replacing expected outputs with current actual results |
| Dataset library | Immutable input bundles, capture metadata, hashes, classification, retention | Implicit production capture during test runs |

Use a Python package with typed models, JSON Schema 2020-12 for the interchange contract, a GraphQL AST validator, an HTTP client for Nautobot access, and the official Neo4j driver. The optional desktop uses PySide6 Qt Widgets, QPlainTextEdit with native syntax highlighting, and QGraphicsView. It calls typed Python services directly. Pin and test dependencies during the foundation milestone; the base package and production image must work without the UI extra.

For local use, SQLite stores job metadata and disk files store bounded staged artifacts. The first release permits one owning job runner and one deployment worker per installation, reached through the CLI and shared Python services. A running desktop is not a prerequisite for automation. Docker Compose may supply an optional demo Neo4j instance; production database provisioning is outside the loader.

No part of this design requires the neighboring OpenNV projects. An integration can consume the released package and CLI later; the application remains independently installable.

# Artifact and identity contracts

There are seven separately identified artifacts:

| Artifact | Contents | Identity |
| --- | --- | --- |
| Source package | YAML, query documents, approved narrative, fixtures | Hash manifest plus package version |
| Compiled model | Resolved types, mappings, rules, source locations, views | Model semantic digest and IR format version |
| Extraction snapshot | Dataset envelopes, page receipts, schema fingerprint, variables | Snapshot digest and extraction interval |
| Deployment plan | Intent digests, scoped target comparison, rule results | Plan digest, target scope, baseline revision |
| Documentation release | Generated pages, diagrams, downloadable contract, provenance manifest | Source package digest and builder version |
| Test dataset bundle | Immutable local source pages/records and capture context | Dataset manifest and content digest |
| Test evidence | Suite, expectations, actual outcomes, differences, coverage | Package, dataset, expectation, engine, and profile digests |

A source-package digest hashes a sorted manifest of package-relative file paths and file-content digests. Exclude generated outputs, credentials, absolute checkout paths, and build timestamps. The semantic digest hashes the canonical compiled model; comments and file formatting do not change it. Record both. A diagram layout change may change documentation without changing graph semantics.

Do not assume that a database label or display name is a stable identity. Node definitions and relationship definitions have stable symbolic IDs. Their labels and display text can evolve through explicit migrations. A package version change does not create new entity keys.

Each managed graph has a stable `graph_scope_id`, assigned at environment setup. A source binding has a stable `instance_id` independent of its URL or alias. A separately deployed environment gets a different scope unless it intentionally owns the same managed projection. The writer adds `_NGMEntity` to managed nodes and reserves property names beginning `_ngm_`.

Source-record node identity is the SHA-256 digest of a canonical JSON array containing `ngm-node-v1`, graph scope, `source_record`, source instance ID, the schema identity namespace, and the normalized source ID. Composite identity uses `ngm-node-v1`, graph scope, `composite`, namespace, and the ordered normalized identity field values. Encode with UTF-8, compact JSON separators, no NaN, and no ambiguous string concatenation. Identity values must be nonempty normalized strings. Normalization is explicit; never lowercase an arbitrary case-sensitive source identifier.

Source-record namespaces identify source models, such as `dcim.interface`. Composite namespaces identify a semantic identity rule, such as `mac_address`. Namespaces must be unique among distinct node definitions in a compiled package; multiple labels belong on the same definition. A composite IP identity must include an address namespace or other declared routing context. A normalized MAC value can intentionally be shared across NICs without merging those NICs.

Relationships use a stable definition ID, endpoint keys, and optional discriminator values to derive their `_ngm_key`. Endpoint identity permits one edge per declared relationship and directed endpoint pair. A discriminated identity preserves multiple associations between the same pair. Observations that participate in additional relationships should generally be nodes, not opaque relationship properties.

Managed metadata includes scope, key, definition ID, creating run, last-seen run, and content hash. Source-record nodes also retain source instance, model namespace, and source ID. Detailed many-to-one lineage belongs in the run store: one intent can originate from many dataset rows. Retain lineage after raw snapshots expire according to a documented retention policy.

# Extraction and synchronization

## Query handling and source completeness

Accept GraphQL query operations only. Parse documents, resolve the selected operation, validate variables and field paths against an introspected or imported schema, and lock the query text into the package. Validate aliases against response keys rather than schema field names. Custom resolvers and computed fields may require runtime value checks even when schema validation succeeds.

Nautobot apps can expose custom models through GraphQL. The implementation must detect unavailable types and fields rather than assume that the MAC or application schema is installed everywhere. [Nautobot app GraphQL integration](https://docs.nautobot.com/projects/core/en/stable/development/apps/api/models/graphql/)

Use one independently paginated top-level collection per dataset. Nested lists are permitted only with declared boundedness or an adapter-verified completeness mechanism; otherwise split them into datasets. Pagination support and argument types must be checked against the actual server schema. Stop offset pagination on a verified short/empty page, enforce page and record budgets, and detect repeated pages and conflicting duplicate IDs. A budget stop is incomplete extraction, never successful completion. Prefer stable ordering where the endpoint supports it. Offset pagination still cannot guarantee a consistent snapshot while source rows are changing.

Persist page hashes, counts, start/end times, query/variable hashes, source schema fingerprint, and source identity. Reject GraphQL `errors` even with HTTP 200 and partial `data`. Rate limits and transient server failures get bounded backoff. Invalid queries, authorization failures, and repeated-page loops fail without blind retries.

Nautobot may return null for an inaccessible related object and omit inaccessible list entries. Neither HTTP success nor a final page proves deletion or full visibility. A later authoritative reconciliation feature requires an external access/coverage contract in addition to extraction receipts. [Nautobot permission behavior](https://docs.nautobot.com/projects/core/en/stable/user-guide/platform-functionality/graphql/)

## Transformation and planning

Stream dataset pages to disk and use an indexed local staging store to deduplicate keys and resolve cross-dataset references. Do not keep the entire graph in memory. Aggregate all node intents before validating required properties. Two identical contributions to a field are harmless; conflicting contributions fail with both source locations. The initial compiler allows one mapping owner for each node property or relationship property. A second dataset should reference an entity instead of becoming an implicit competing writer.

Transformations produce `NodeIntent`, `RelationshipIntent`, and diagnostics. Each intent records definition ID, logical key, managed properties, source lineage, and whether each property is present, explicitly removed, or unchanged. Missing and null are distinct values until policy resolution. Cross-dataset references must resolve in the staged node set or in the same managed target scope according to the plan; no silent placeholder nodes.

A complete plan requires complete extraction of all required datasets, transformation, and a target comparison. Sampling produces a mapping preview with a sample badge, not deployment counts. The plan records creates, changed managed properties, no-ops, unresolved references, schema operations, and objects missing from the extracted set but retained. Revalidate the target's managed revision under a lease before apply; fail a stale plan instead of silently applying a different plan.

## Writes and recovery

Create the managed key uniqueness constraint before loading. Validate supported target version/edition and generated constraint capabilities. Rules that cannot be enforced natively remain explicit application validation rules, including relationship endpoints and cardinality. Do not silently advertise a native guarantee that the server does not provide. [Neo4j constraint capabilities](https://neo4j.com/docs/cypher-manual/current/schema/constraints/)

Write nodes before relationships using bounded `UNWIND` batches and parameterized property values. Labels and relationship types come from compiler-validated identifiers, never source values. Merge by stable keys; update only owned properties and labels. Do not replace the entire property map. Preserve unrelated properties and unmanaged data.

Each write transaction also commits a unique batch receipt in Neo4j. A durable local checkpoint records the receipt after success. If the process loses the response after a commit, the next attempt checks the receipt and reconciles its ledger. Transaction callbacks must have no external side effects. Neo4j managed transaction callbacks can be retried; transactions are atomic individually. [Neo4j Python transaction semantics](https://neo4j.com/docs/python-manual/current/transactions/)

Use a target-side scope control record with a lease owner and fencing token. Each batch verifies the current token and locks/checks the control record in the same transaction before mutating domain data. A local process lock alone cannot prevent another installation from writing. Unsupported independent writers modifying the same scope invalidate optimistic target revision checks and must be reported as an operating restriction.

The run state machine distinguishes failure before and after writes:

```mermaid
stateDiagram-v2
  [*] --> Validating
  Validating --> Extracting
  Extracting --> Staging
  Staging --> Planning
  Planning --> Ready
  Ready --> Applying
  Applying --> Verifying
  Verifying --> Succeeded
  Validating --> FailedBeforeWrite
  Extracting --> FailedBeforeWrite
  Staging --> FailedBeforeWrite
  Planning --> FailedBeforeWrite
  Applying --> FailedPartial
  Verifying --> FailedPartial
  FailedPartial --> Applying: resume compatible run
  Succeeded --> [*]
```

Cancellation stops at a transaction boundary. If any batches committed, the result is cancelled with partial changes, not rolled back. Resume uses the same package, normalized intent artifact, target scope, and batch identities, and must reacquire a lease after checking target revision. A later intervening run requires a new plan, not replay of stale batches.

A multi-batch run is not an atomic graph swap. The first release documents eventual consistency and exposes active/last-successful run information. A future strict snapshot mode may use separate projections and reader cutover; it must not be simulated by changing a single status flag while readers still see partially updated entities.

## Reconciliation and migration boundaries

The first release upserts and retains missing records. It still detects conflicting active relationships, such as an interface gaining a second owner. If the projected post-apply graph violates a maximum cardinality, block the plan. A relationship rewire needs an explicit scoped transition; retaining the old edge cannot be reported as a clean success.

Later reconciliation evaluates one declared authority scope only after complete extraction, visibility checks, scope/filter stability, absence thresholds, and an optional grace interval. Retire owned relationships before considering nodes. Never use unqualified `DETACH DELETE`; shared or unmanaged attachments prevent deletion. Permission changes, narrowing a filter, or removing a mapping suspend reconciliation until scope changes are explicitly migrated.

Identity namespace changes, normalization changes, label/type changes, endpoint changes, property ownership transfer, and removed definitions are migrations. The initial product detects and reports them and refuses unsafe automatic transitions. A version rollback restores code and definitions only; restoring previous graph state requires a retained snapshot/replay procedure or database backup. Migrating a development graph and rebuilding it is a valid early workflow when its scope is disposable.

# Automated validation and local datasets

Automated validation is a product capability, not only the application's internal unit-test suite. A model author must be able to save a dataset locally, replay it through any compatible model version, and verify the resulting graph against both the declared data model and independently reviewed expected outcomes. The same test suite runs from the CLI, workbench, and CI.

There are three distinct questions: does the input satisfy its recorded source contract; does the generated graph conform to the YAML model; and does it represent the intended domain facts? A self-consistent but wrong model can pass structural validation. Independent expected nodes, relationships, properties, and query results are therefore required in addition to schema-driven checks.

```mermaid
flowchart LR
  capture["Source capture or synthetic generator"] --> local["Versioned local dataset bundle"]
  local --> replay["Production mapping engine in replay mode"]
  model["Compiled YAML model"] --> replay
  replay --> actual["Actual normalized graph"]
  actual --> checks["Model checks and outcome comparison"]
  expected["Reviewed expected graph and assertions"] --> checks
  actual --> db["Disposable Neo4j test instance"]
  db --> readback["Persisted graph and query results"]
  readback --> checks
  checks --> evidence["Test report, graph differences, coverage"]
```

## Local dataset library

Store input data separately from expected outputs and generated test results. Small synthetic datasets belong in Git; larger or captured datasets use a local content-addressed store, with a manifest that can optionally be distributed through approved artifact storage. Normal test execution must not require source access. A missing bundle is a clear error, not permission to fetch new production data.

```text
model.yaml
tests/
  suite.yaml
  datasets/
    core/manifest.yaml
    duplicate-row/manifest.yaml
    missing-device/manifest.yaml
  expected/
    core.graph.json
  assertions/
    application-path.cypher
.ngm/
  datasets/sha256/<bundle-digest>/
  test-runs/<run-id>/
    result.json
    junit.xml
    actual.graph.json
    graph-diff.json
    coverage.json
```

`.ngm/` is ignored by Git. Package-relative fixture paths remain inside the package root. External local bundles are resolved through operator bindings by digest; a test file cannot read arbitrary absolute paths. Test-created caches and database volumes have explicit retention and cleanup policies. Failed-run evidence remains available until retention expires.

A dataset bundle contains a manifest, immutable response pages or JSONL records, and any captured source schema. The manifest records origin (`synthetic`, `capture`, or `sanitized_capture`), visibility, stable source instance IDs, deterministic test graph scope, query hashes, exact non-secret variables, file hashes, record counts, and transport completion. Captures additionally record their collection interval, source/schema versions or fingerprints, filters, and pagination receipts. Synthetic fixtures may explicitly mark source schema compatibility unverified. A bundle digest covers the manifest and every included file; modifying a file creates a new bundle.

Support two explicit representations: response pages preserve GraphQL envelopes and errors for adapter/response tests; records JSONL supports larger transformation tests after verified extraction. The latter cannot certify pagination behavior. Record counts are integrity checks, not a substitute for pagination receipts or visibility evidence. Transport completion means the requested capture finished; it never proves permission completeness or deletion authority.

The first example bundle reuses the existing two-interface response fixture. Additional bundles repeat a row to test identity deduplication and remove the related device from one row to test required-identity diagnostics. They are separate immutable inputs rather than hidden mutations applied by the test runner.

Capturing is an explicit command or UI action. Production-derived captures default to private local storage and are never automatically included in public documentation or package publication. A sanitization pipeline must preserve joins, UUID relationships, MAC equivalence, address namespaces, and any subnet semantics needed by assertions. It emits a new dataset with a lineage link and validation report. Removing names while accidentally breaking joins does not create a valid regression fixture.

## Validation profiles

| Profile | Execution | What it establishes |
| --- | --- | --- |
| Offline | Compile the model, validate dataset hashes/contracts, replay through the real mapping engine, compare normalized intents | Model conformance and transformation outcomes without Nautobot or Neo4j |
| Neo4j | Run the offline checks, load into a runner-created disposable target, read back and compare, execute cookbook/assertion queries | Writer behavior, database representation, and graph traversal outcomes |
| Adapter contract | Replay recorded responses from a controlled mock service, including pagination and transport faults | HTTP/GraphQL handling, retry, limits, and extraction completion behavior |
| Live compatibility | Explicitly query a configured read-only source and validate its current schema/adapter behavior | Compatibility with that environment at that time, not reproducible regression coverage |

The first two profiles are release gates for the example models. Adapter fault tests are required for runtime releases. Live compatibility is opt-in and never substituted for local regression tests. An engine supports a profile only when its execution path is implemented; unsupported profiles are reported as skipped/unsupported and cannot satisfy a required gate.

The Neo4j profile creates an isolated test instance or an explicitly provisioned disposable database. It must work with a dedicated Community instance and must not assume Enterprise multi-database functionality. Production target bindings are not accepted. Setup returns a resource identifier owned by the runner; cleanup can remove only those resources. Use the same writer and verifier as deployments, with fresh scope state and fixed test context. Repeated-apply checks use the same scope within one case; separate cases do not leak state.

## Model checks and outcome assertions

Apply the YAML constraints to both normalized intents and persisted readback: identity completeness and uniqueness, declared labels/types, required properties and types, relationship endpoint types and direction, property ownership, cardinality, unresolved references, and configured/observed/derived classifications. Tests must distinguish a projection from global inventory; checks with insufficient coverage remain unknown. A required unknown result fails the gate rather than being reported as a pass.

Compare actual results with a normalized expected-graph file using logical identity components. Source-record references contain source alias, resolved source-instance identity, namespace, and source ID through the model/bindings; composite references contain the ordered named identity fields. The runner recomputes keys and separately verifies key-algorithm test vectors. Never use Neo4j internal IDs as expected identities.

| Assertion | Example | Failure detail |
| --- | --- | --- |
| Exact graph | One Device, two Interfaces, and the two correct ownership edges | Missing/extra entities, changed labels/properties, and wrong endpoints |
| Entity property | Application CSI ID or normalized MAC equals a reviewed value | Expected and actual value plus source row and mapping |
| Count | Exactly two `has_interface` relationships | Count by definition, not labels that can overlap |
| Required/forbidden relationship | NIC has the expected MAC; MAC-learning does not imply physical attachment | Missing or unexpected typed directed edge |
| Required path | VIP to pool member to endpoint to application deployment | Missing path with the nearest matched segment |
| Forbidden path | IPs in different namespaces do not connect to the same canonical address entity | Unexpected path and identity components |
| Query result | A parameterized application lookup returns a known server set | Added/missing rows and property differences |
| Expected diagnostic | Missing device identity produces `IDENTITY_MISSING` during transformation | Wrong/missing diagnostic, phase, or source location |
| Repeated execution | Applying the same graph twice leaves business state unchanged | Duplicate entities, changed properties, or retained unexpected edges |

Exact comparison is the default for small fixtures: no unexpected nodes, edges, labels, or business properties are accepted. A declared subgraph match is useful for large captures, but its ignored portions must be reported and it cannot claim full coverage. Treat relationships as a multiset so duplicate edges cannot disappear during comparison. Sorting removes irrelevant row order; array property order remains meaningful unless the property explicitly has set semantics.

Ignore only a fixed, documented allowlist of operational fields such as generated run IDs when comparing business state. Preserve observer/time values that are domain data. Fix the test clock and any random seed. Compare floats exactly unless an assertion explicitly supplies a justified tolerance. Canonicalize dates, UUIDs, MACs, and addresses through the same declared rules; keep tests for those rules independently specified so canonicalization cannot hide a defect.

Expected outputs are reviewed test inputs. The runner writes actual outputs and suggested baseline changes into a separate results directory. It must never overwrite an expected file on a normal test run. A baseline-update command creates a reviewable diff and records the old/new expectation digests; accepting a change is a deliberate authoring step. A model upgrade runs against unchanged datasets and expectations first, making changed semantics visible.

## Metamorphic and fault scenarios

In addition to fixed examples, test invariants that should hold without changing expected business meaning: reordering source rows leaves the graph unchanged; repeating an identical row does not duplicate a node or endpoint-identified edge; alternate valid MAC formatting normalizes to the same address node; equivalent repeated applies preserve business state. Do not impose duplicate suppression on legitimate independently identified observations.

Negative datasets exercise null related objects, missing fields, conflicting duplicate records, invalid property types, shared MACs, overlapping IP spaces, disconnected application mappings, and wrong relationship direction. A case passes for expected rejection only when the exact declared diagnostic phase/code is produced. A missing file, unavailable database, or runner crash is an error, not an expected model rejection.

Adapter tests include partial GraphQL responses, empty pages, server page-size caps, repeated pages, rate limits, permission shrinkage, and interrupted captures. Database tests include partial commits, lost responses, stale leases, and restart recovery. Seed selected deliberate defects into development tests—such as swapping edge endpoints or dropping an ownership edge—to prove the assertions can detect them. Do not report a suite as effective merely because a correct fixture passes.

## Test evidence and release gates

Each run records model/package and semantic digests, suite digest, dataset bundle digests, expectation digests, engine and adapter versions, target version/edition when relevant, profile, seed, clock, assertion results, coverage, elapsed time, and sanitized diagnostics. Cache results only against that entire execution contract. Changing a query, normalization rule, expected graph, or engine version invalidates incompatible evidence even when the input file names stay the same.

Result states are passed, failed, error, skipped, and unknown. Expected diagnostic cases become passed only after their expected rejection is matched. Required failed/error/skipped/unknown results block the release. An optional test may be skipped with a reason, but cannot appear as passing coverage.

Coverage lists exercised datasets, mappings, node types, relationship types, properties, identity strategies, and rules, plus which have explicit outcome assertions. A type appearing in a diagram is not test coverage. Report documentation-only definitions separately. Initial release policy requires outcome assertions for every populated relationship definition and every configured identity strategy, plus positive and negative cases for critical addressing/application paths.

The report offers expected/actual graph views, highlighted differences, and source-row links. JSON is the machine-readable result; JUnit XML integrates with CI; a static HTML summary supports local review. Public documentation may publish synthetic test coverage and the exact validated package digest. Captured/private values, raw diffs, and hostnames remain outside public outputs. Display separately which profiles passed: offline success alone does not establish Neo4j write compatibility.

## Workbench and command workflow

Keep dataset import, capture, classification, hash inspection, sanitization, and model-version replay inside the native Validate area. Suite selection, required profiles, expected/actual comparison, assertion failures, baseline-change proposals, and previous-run comparisons are contextual panels in that same area. Store test results separately from deployment history, while allowing a deployment plan to reference matching test evidence.

Proposed CLI commands are `graph-engine dataset capture`, `graph-engine dataset inspect`, `graph-engine dataset sanitize`, `graph-engine test run --profile offline`, `graph-engine test run --profile neo4j`, `graph-engine test compare`, and `graph-engine test baseline propose`. These extend the previously proposed command surface; they are not implemented commands in this design package.

CI runs offline suites on every model change, Neo4j suites on release candidates, adapter fault suites on runtime changes, and published-doc consistency checks on every release. For a model release, the build must bind test evidence to the artifact actually published; rebuilding a different package after the tests does not carry the same evidence. Local private captures can provide additional predeployment evidence without being committed or uploaded. Engine release candidates additionally run old-to-new wheel upgrade tests with the same locked organization model closure: hash all authored files and the accepted lock, compare fixture outcomes and stable identities, and require source-file preservation. Dependency-update tests select one pack explicitly, report necessary transitive changes, and verify unrelated modules remain unchanged. Required evidence identifies both engine and module-closure digests.

# Automated diagramming

Generate a `ModelDiagram` structure from the compiled schema: stable type IDs, labels, property summaries, relationship endpoints, fact classes, cardinality, domains, reference links, and selected layout hints. The diagram structure is shared by DOT/SVG export, optional Mermaid text export, and the native viewer. Never infer the documentation schema exclusively from a populated database.

| View | Selection | Output |
| --- | --- | --- |
| Overview | Domain groups and inter-domain relationships | A compact architecture map |
| Domain | Explicit node IDs plus declared relationships | Physical, addressing, observations, applications, or load balancing |
| Neighborhood | A node and bounded-hop adjacent definitions | A focused reference-page diagram |
| Lineage | Dataset, mapping, output types | How source records populate the graph |
| Difference | Two compiled model versions | Added, removed, and changed definitions plus a textual change table |
| Example | Synthetic fixture intents | A small instance graph with illustrative values |

View configuration selects definitions rather than raw renderer instructions. Validate referenced IDs and include required edge endpoints. If a view exceeds its configured node budget, fail the view build or split into named subviews; never silently drop nodes. Neighborhood generation stops at its explicit hop/node limit and labels any truncation. All types remain listed in the reference catalog regardless of diagram inclusion.

Sort types and relationships by stable IDs. Pin renderer, fonts, and layout engine in the documentation build. Store manual positions and grouping separately from semantic definitions. Escape labels and links, reject executable markup, and generate download links to editable DOT and optional Mermaid text. Preserve user narrative outside generated directories.

Use a deterministic Python layout and SVG writer for standard pip-installed diagram generation, and Qt graphics items for desktop interaction. An explicitly configured Graphviz backend offers advanced layouts when its native executable is installed. Record renderer identity in build provenance and fail if a pinned backend is unavailable. DOT and Mermaid text remain optional exports; the application build needs no JavaScript renderer. Include a visible legend and accessible text equivalent. [Graphviz installation requirements](https://graphviz.readthedocs.io/en/stable/manual.html#installation)

The complete core example in the specification produces this schema-derived view:

```mermaid
flowchart LR
  device["Device"]
  interface["Interface"]
  device -->|HAS_INTERFACE| interface
```

The workbench initially offers zoom, search, domain filters, selection, and a side panel containing identity, properties, mapping sources, and incoming/outgoing relationships. A drag-and-drop authoring canvas is a later feature. Moving a rendered node changes layout only. A live-data overlay is separately labeled with source/run time and is never included in public schema documentation by default.

# Documentation build and publication

The documentation builder consumes the compiled model, explicitly included authored files, approved fixture examples, and a previous model artifact for differences. It does not need live source or target access. Reference prose comes from schema descriptions and templates. Build static HTML/CSS and SVG using Python templates with a script-free theme; the desktop may open files in the default viewer and never hosts a documentation server.

| Generated page | Required content |
| --- | --- |
| Model overview | Purpose, domains, version, compatibility evidence, package digest |
| Node reference | Stable ID, labels, identity algorithm, properties, ownership, mappings, neighborhood |
| Relationship reference | Type, direction, endpoints, fact class, cardinality, discriminator, provenance |
| Dataset reference | Query, operation, variables, pagination, coverage limitations |
| Mapping reference | Expressions, transforms, expanded lists, references, null/missing behavior |
| Diagram gallery | Overview, domain, neighborhood, lineage, and example views |
| Query cookbook | Parameterized Cypher examples and fixture-verified expected results |
| Model differences | Breaking changes, additions, removals, migrations required |
| Operational contract | Scope ownership, partial runs, retry, retention, and supported compatibility |
| Downloads | YAML, GraphQL, JSON Schema, compiled model, DOT/SVG, optional Mermaid text, release manifest |
| Test validation | Synthetic suite results, asserted model coverage, passed profiles, and matching artifact digests |

Use MkDocs to assemble static HTML. Run strict link and build checks before publishing. Generated pages live under an output directory; human-written explanations live in the package. Rebuilding must not overwrite authored sections. [MkDocs documentation deployment](https://www.mkdocs.org/user-guide/deploying-your-docs/)

Publish immutable release paths such as `/models/infrastructure/0.1.0/`. A separately maintained index may point `stable` to an explicitly promoted release. A publication manifest lists each version's package digest, docs digest, engine version, and compatibility evidence. Preserve older version folders when assembling the next Pages artifact; a naive single-version upload would otherwise erase the archive. Re-publishing a version with different package bytes is rejected. A documentation-only rebuild records a new docs digest without rewriting the original package identity.

The framework site and organization-specific model sites are separate publication targets. A package declares `public` or `internal` audience; the publisher binding must allow that audience. Public builds use an explicit input allowlist and synthetic fixtures. They exclude runtime bindings, snapshots, resolved secrets, operational reports, and internal URLs. An `internal` marker alone does not secure a website: the selected hosting service must enforce access.

| Trigger | Build behavior | Publication behavior |
| --- | --- | --- |
| Pull request | Validate, run offline suites against saved datasets, compare reviewed expected outcomes, render diagrams, build docs, compare model | Attach preview artifact; no production credentials or public deployment from untrusted code |
| Merge | Build release candidate and run isolated Neo4j suites against supported targets | Optional internal preview |
| Version tag | Require matching test evidence; build immutable package, checksums, compatibility report, versioned site | Publish release artifacts and approved site target |
| Graph deployment | Apply the already released package to an environment | Record exact documentation link; do not republish model docs |

GitHub Pages supports a build artifact followed by a separate deployment job. Use that separation so public publication consumes the already validated static artifact. Only the publishing job receives publishing permissions. Pin third-party build actions and dependencies. [GitHub Pages custom workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

# Native desktop workbench

The desktop UI is an optional local tool for understanding, editing, and testing model packages. The production runtime remains a headless Python CLI/worker. Both use the same core library. This decision replaces the earlier browser workbench proposal.

Use PySide6 Qt Widgets, with a native graphics scene for diagrams and ordinary text editors and controls. There is no application web server, embedded browser, QML, React, Django, or JavaScript dependency. Qt's graphics view provides the scene, selection, scrolling, and transformations needed for a bounded graph viewer. [Qt Graphics View](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QGraphicsView.html)

## Three areas, one context

The header always shows the selected target, access mode, and connection state. The main navigation contains only **Model**, **Explore**, and **Validate**. Connection settings belong in a dialog; documentation and package exports are secondary actions. Keep the model version, active source, and target scope visible when real integration is added.

| Area | Main question | Minimum useful controls | Detail on selection |
| --- | --- | --- | --- |
| Model | What does this model mean? | Domain/view, type selector, diagram/YAML, check, save draft | Identity, properties, relationship direction, cardinality, source mapping, diagnostics |
| Explore | What is connected to this record? | Target, starting type/value, hops, node limit, timeout, run/cancel | Record properties, source lineage, freshness, graph scope, adjacent relationships |
| Validate | Does this dataset produce the intended graph? | Dataset/suite, profile, run/cancel, compare | Expected/actual outcomes, precise differences, stored input, failing mapping |

Model starts on an application-to-server-to-interface view rather than the full graph. Other views cover network identity, load balancing, and all types. A right-hand inspector stays in the same location across Model and Explore. A type selector and record list provide alternatives to pointing at diagram nodes. Use text alongside color for status, domain, and environment.

Model's secondary panels will contain GraphQL query text, schema fields, YAML mappings, and row-to-entity preview. Query source and graph identity remain separate decisions: expanding a GraphQL field does not automatically establish a graph relationship. Structured editing must update the same YAML and pass the same compiler as CLI editing. Released packages are read-only; saving creates a new draft and never deploys it.

Explore starts from one application CSI ID, server name, IP, MAC, or managed entity key. Show multiple matches with their source and network context before traversal; never merge matches merely because their display values are equal. Expose the common limits directly; put relationship filters, direction, property filters, and query details under an advanced panel. Show returned counts, truncation, target, timestamp, and disconnected/stale state next to results. Schema diagrams and instance graphs must remain visibly distinct.

Validate contains the dataset library and test results in one workspace. Selecting a case opens expected/actual comparison and stored input. A future graph comparison highlights added, missing, and changed entities and also provides a textual difference list. Baseline changes are proposed separately; running tests must never rewrite expectations. Integration checks that were skipped or not implemented cannot appear as passed.

## Local runtime and remote target

These are independent settings. A developer may run the UI on a workstation and inspect a production database with read-only credentials. Selecting Production does not enable a UI process on the production host. Selecting Development does not implicitly grant write access.

| Invocation or installation | Required behavior |
| --- | --- |
| Base package, normal CLI | No Qt dependency, import, window, event loop, or listener |
| Local runtime with explicit UI request | Import the optional desktop package and open the workbench |
| Production runtime | Headless; reject an explicit UI request before importing Qt |
| Local UI targeting Prod | Prominent Production/read-only indicator; explicit connection using a reader identity |
| Production container | Install core only; entry point fixes the production runtime |

Proposed configuration below is a runtime binding, separate from the deployable GraphModel YAML. It is a design contract; the mockup currently accepts command-line flags and in-memory profiles only.

```yaml
runtime:
  mode: local
ui:
  enabled: false
  initial_view: model
targets:
  prod:
    uri: neo4j+s://prod.example.invalid:7687
    database: neo4j
    username: graph_reader
    password_env: NEO4J_PROD_PASSWORD
    graph_scope_id: production-infrastructure
    access: read_only
    limits:
      hops: 3
      max_nodes: 250
      max_relationships: 500
      timeout_seconds: 10
```

UI enablement is explicit and defaults to false. Production policy overrides configuration and CLI enablement. Environment profiles store secret references, never passwords. Changing targets cancels pending reads, clears results, and displays the new scope before another request. Display a connection test result rather than treating a valid-looking URI as a successful connection.

The real explorer must enforce read-only access with database credentials and approved query templates. Driver read routing alone does not prohibit writes. Labels and relationship types come from the compiled allowlist; values are parameters. Use bounded expansion with a deadline and node/edge budgets, returning an explicit truncation reason. A Cypher LIMIT after variable-length traversal is not a traversal-work budget. Run queries away from the GUI thread and support cancellation. Cross-scope relationships must not leak into the displayed neighborhood.

## Python application boundary

Package the desktop under an optional `ui` extra and import it only from the explicit UI entry point. The GUI calls typed Python services for compile, preview, test, explore, diagram, and documentation build. Services return the same result objects and diagnostics used by CLI/CI. Worker threads handle reads and bounded I/O; long CPU tasks can use a subprocess. Qt signals carry progress and completion to the main thread. Only the main thread changes widgets.

Keep durable jobs and artifacts independent of window lifetime. Closing a window cancels ephemeral reads; a durable apply job follows its existing transaction-boundary cancellation policy. The initial desktop supports read-only graph exploration and local authoring/test/export. Deployment uses the existing CLI/CI plan/apply contract, with a plan artifact and command available from the UI; a GUI deploy button is not required for the first desktop release.

Automated diagrams come from the compiled model. The pip-installed default uses deterministic Python layout and SVG generation; Graphviz is an optional advanced backend with an explicit native-executable prerequisite. The native viewer consumes the same diagram data. Pin renderer/fonts in CI and record them in provenance. DOT and Mermaid text can be exported for external consumers without running JavaScript. [Graphviz installation requirements](https://graphviz.readthedocs.io/en/stable/manual.html#installation)

Documentation publication remains a headless build/release task. Produce static Markdown, HTML, CSS, and SVG with Python templates and a script-free documentation theme. The desktop may open generated files with the operating system's default viewer. It does not host a preview server or become the publication service.

## Mockup delivered with this design

`src/graph_engine/ui/` is an executable offline interaction prototype, not the compiler or loader. It includes three areas, illustrative model diagrams, a YAML sketch editor, synthetic bounded traversal, Dev/UAT/Prod profile forms, and real comparisons against three stored core fixtures. The schema sketch is explicitly `kind: ModelSketch`; it is not a deployable GraphModel package. Production flags are rejected before GUI import, and the default command exits headlessly.

The mockup never opens a database connection, reads a secret, applies a model, or publishes documentation. Timeout and connection fields demonstrate intended controls; they do not test real network behavior. The diagrams and sample records illustrate the wider design; fixture execution covers only the two-type Device/Interface example. Full YAML semantic validation, query editing, migrations, production exploration, and Neo4j integration remain implementation work.

The mockup was exercised on this Mac with Python 3.14.2 and PySide6-Essentials 6.10.3. Native navigation, exploration, connection-profile inspection, and fixture-result inspection were checked. A macOS accessibility crash seen with mutable Qt table widgets was avoided by using stable ordinary controls for the small result grids. Cross-platform packaging and accessibility certification remain release gates.

## Desktop acceptance additions

1. Base-install tests pass without Qt installed and without a display server; default and production paths never import Qt.
2. The local UI can select each target without silently connecting or changing runtime mode; switching targets invalidates pending results.
3. GUI and CLI produce equivalent compiled models and test evidence for the same package and dataset.
4. Keyboard users can select model types, records, and test cases and inspect the same detail as pointer users.
5. Long-running reads/tests remain cancellable and responsive; budgets and truncation are visible.
6. UI release smoke tests cover Windows, macOS, and Linux, including native accessibility and window resizing.
7. Static diagram/docs generation works headlessly without Qt, Node.js, JavaScript, or live credentials.

Preview responses return structured diagnostics and bounded entity lists, not raw credentials. A standard diagnostic includes code, severity, file, YAML path, dataset, row identity, mapping ID, remediation, and redacted context. Examples: `IDENTITY_MISSING`, `SOURCE_SCHEMA_DRIFT`, `GRAPHQL_PARTIAL_DATA`, `PAGINATION_INCOMPLETE`, `REFERENCE_UNRESOLVED`, `PROPERTY_CONFLICT`, `CARDINALITY_VIOLATION`, `PLAN_STALE`, and `LEASE_LOST`.

The CLI exposes the same operations: `validate`, `compile`, `preview`, `extract`, `plan`, `apply`, `resume`, `diagram`, `docs build`, and `model diff`. These are proposed command names. A single convenience `sync` command may orchestrate extract/plan/apply, but it must preserve the artifacts and diagnostics of each stage. Test and dataset commands are specified in Automated validation and local datasets. Test run creation uses the same durable job infrastructure, with separate test evidence and isolated target bindings.

# Operations and release quality

Keep credentials in environment variables or explicit secret-file bindings. Never put tokens in a model package, diagram, or log. Use a read-only Nautobot account and target privileges limited to the managed database. Preserve TLS verification; support an explicit custom CA. Limit allowed source/target addresses through operator-controlled bindings so uploaded models cannot choose arbitrary network destinations.

Parse YAML with duplicate-key detection, size/depth limits, safe scalar handling, and no custom constructors. Reject aliases/anchors for the initial format. Resolve package paths inside the package root, reject symlink escapes and remote includes, and limit GraphQL depth, response size, pages, and runtime. Documentation links and SVG text must be escaped; author-provided executable HTML and scripts are not enabled in public builds.

The local desktop opens no listener and uses the operating system user context. Inspection profiles use database reader credentials; deployment credentials belong to explicit CLI/CI bindings. Production entry points force headless runtime and exclude desktop dependencies. Shared remote job control is outside the initial application; it must not be introduced implicitly by enabling the UI.

Record rows/pages fetched, normalized nodes/edges, deduplication counts, conflicts, unresolved references, batch durations, retries, freshness, and time since last successful run. Logs include run IDs and mapping locations but not complete source rows by default. Make retention configurable for snapshots, intents, receipts, lineage, and logs; retain metadata long enough to explain every active graph projection.

Proposed performance acceptance workloads are a 10,000-node functional scale case and a 100,000-node/500,000-edge stress case. These are test targets, not measured throughput claims. Record dataset shape, hardware, memory peak, extraction time, staging time, write time, and documentation build time. Select default batch size and concurrency from measurements. Streaming memory should track configured batch/cache limits rather than total graph size.

# Distribution releases and upgrades

The application is distributed through PyPI and released from GitHub. Installing or upgrading the engine must never rewrite an organization's model sources, queries, tests, documentation, runtime bindings, or model dependency lock. Engine upgrades and model upgrades are separate operations. The following names, versions, and commands are proposed interfaces; no PyPI project has been published or reserved by this design.

## Installable application

Publish `opennv-graph-engine` as a wheel and source distribution with the `graph-engine` console command. The base installation contains the compiler, Nautobot reader, Neo4j integration, CLI, local dataset/test capabilities, basic diagram export, and bundled synthetic quickstart resources. Optional dependency groups provide the native desktop and documentation site builder. There is no Django application, web server, or frontend build.

```sh
# Headless application for automation and production.
python -m pip install opennv-graph-engine

# Local development with native desktop and documentation tools.
python -m pip install 'opennv-graph-engine[ui,docs]'

# Explicitly initialize a new, user-owned workspace.
graph-engine init ./network-models
graph-engine ui --project ./network-models/project.yaml --target dev
```

Installing the UI extra does not enable it. Production entry points retain the headless policy. A supported Python interpreter, normal operating-system libraries, and external Nautobot/Neo4j services remain environment prerequisites. The application does not provision those services during pip installation.

Keep the ordinary diagram path installable through pip: provide a deterministic Python layout and SVG writer. Graphviz is an optional advanced layout backend, declared in build configuration and checked by `graph-engine doctor`. Its Python wrapper requires a separately installed Graphviz executable, so it cannot be a hidden prerequisite for the default experience. Renderer choice and version enter documentation provenance; a pinned backend that is missing fails explicitly. [Graphviz installation requirements](https://graphviz.readthedocs.io/en/stable/manual.html#installation)

Use `pyproject.toml` for distribution metadata, `requires-python`, dependencies, extras, license metadata, project links, and the console entry point. Keep one version source and verify it against the Git tag and wheel metadata. Build and test the wheel and source distribution, including resources, rather than relying on an editable checkout. [Python packaging metadata](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/)

## Three separately owned layers

| Layer | Version and owner | Location | Engine upgrade behavior |
| --- | --- | --- | --- |
| Engine | Application maintainers; Python distribution version | Virtual environment or production image | Replaced by pip/image upgrade |
| Published model packs | Pack maintainers; independent model versions | Separate wheels or model archives; immutable local cache after resolution | Existing project lock and cached content remain unchanged |
| Organization workspace | Model authors; separate Git repository | User-selected directory outside the virtual environment | No modifications |

The engine must not require the newest core model pack as a runtime dependency. Bundled quickstart files are read-only package resources; `graph-engine init` copies a chosen template only into a new destination and refuses existing authored files. Updates to installed sample resources never synchronize themselves into workspaces. Custom Nautobot apps normally need only a compatible GraphQL schema and mapping module; they do not need to be installed into the graph engine's Python environment.

Installable model packs are optional. An organization can maintain plain YAML/GraphQL files in Git, publish a data-only wheel to its own Python registry, or distribute a checksum-protected model archive. None requires a fork of the engine repository. Executable Python plugins are a different capability with their own trust and compatibility contract; they remain outside the first model format.

## Repository and documentation ownership

```text
engine-repository/
  pyproject.toml
  src/graph_engine/
    cli/  compiler/  runtime/  adapters/  ui/
    resources/quickstart/           # read-only packaged resources
  schemas/
  docs/
    user-guide/  reference/  architecture/  development/
    releases/  upgrading/  contributing.md
  tests/                           # unit, integration, packaging, upgrade
  changelog.d/
  .github/workflows/
    ci.yml  release.yml  docs.yml

organization-models/                # separate Git repository
  project.yaml
  model-lock.yaml
  requirements-runtime.lock         # Python environment pins and hashes
  modules/
    acme_mac/
    acme_applications/
    acme_load_balancing/
  docs/  tests/
  environments/                    # non-secret profile templates
  .ngm/                            # ignored builds, caches, run artifacts
```

All authored application documentation lives in the engine repository and is reviewed with the code it describes. Each model pack owns its descriptions, narrative docs, fixtures, and changelog. Organization-specific documentation lives with its model project. Generated references, diagrams, and sites go to build directories; generation cannot overwrite authored docs.

The source distribution includes the source docs and build configuration. Wheels include the schemas, templates, quickstart assets, and other resources needed by installed commands. Verify those resources in a fresh environment from outside the checkout. Publish separate versioned engine documentation and model documentation, each tied to its artifact digest. Documentation changes require code/model review and link/build validation in the same pull request.

## Version and support policy

Use PEP 440 distribution versions such as `0.2.0a1`, `0.2.0rc1`, and `0.2.0`, with corresponding Git tags such as `v0.2.0rc1`. Apply semantic compatibility rules: patch releases preserve supported interfaces and declared model semantics; minor releases add compatible capabilities; major releases can remove deprecated interfaces. Before 1.0, minor releases may break compatibility only with explicit migration notes. A patch can correct erroneous output, so graph-outcome tests and a reported semantic difference remain mandatory even when package compatibility passes.

Keep application version, Python dependency lock, model format version, module version, project release version, compiled IR version, and graph deployment revision distinct. A module declares an engine range and dependency ranges; a release lock chooses exact versions and content digests. Supported Python/Nautobot/Neo4j combinations are published only with test evidence. Initial maintenance policy: support the current minor line, plus security fixes for the immediately preceding minor line for 90 days after its successor; publish exact end dates with each release. Extend this policy only when maintainers can staff it.

Use `main` for reviewed development and `release/X.Y` only for maintained backports. Keep release notes in source, with sections for fixes, security changes, compatibility, deprecations, migrations, and known limitations. Model packs maintain their own changelogs and release tags. A critical fix may skip a long candidate period, but cannot skip package integrity, supported-version tests, or the custom-workspace preservation gate.

## GitHub to PyPI release sequence

1. A release pull request updates the version, changelog, compatibility matrix, and upgrade guide. CI runs code tests, module-resolution cases, fixture outcome tests, isolated Neo4j tests, docs checks, and upgrade-preservation tests.
2. Build the wheel and source distribution once from the protected release commit. Check distribution metadata, install the wheel into clean environments, rebuild/install from the source distribution, and test packaged resources. Verify core-only and desktop-extra installations independently.
3. Associate the exact artifacts with the version tag. A candidate can publish to TestPyPI for upload/install rehearsal; production-index dependencies are prepared separately to avoid ambiguous mixed-index resolution. A release candidate's version differs from the final version, so final artifacts are rebuilt and revalidated under their final version.
4. A dedicated publish job downloads the already tested final artifacts and checks their recorded hashes. Use a protected GitHub environment and PyPI Trusted Publishing with job-scoped OIDC permission. Build/test jobs have no PyPI upload permission. Pin workflow actions by reviewed commit SHA. [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
5. Upload those wheel/sdist bytes to PyPI; attach the same bytes, checksums, SBOM, provenance/attestations, and compatibility report to the GitHub Release. Publish the validated versioned docs artifact and then update the stable documentation pointer. [PyPA release workflow](https://packaging.python.org/en/latest/guides/publishing-package-distribution-releases-using-github-actions-ci-cd-workflows/)
6. Smoke-test the exact published version in a new environment. Record each destination's publication state. PyPI, GitHub Releases, and docs are not one atomic transaction; retry failed destinations using verified existing artifacts. Never rebuild different bytes under an already published version.

For a defective release, publish an advisory and corrected patch, and yank the problematic Python release when appropriate. Do not reuse its version or silently replace its model artifacts. Candidate releases are explicitly selected; normal production dependency locks never float to them.

## Upgrade workflow

A routine engine patch is installed into a new virtual environment or image while retaining the same organization repository, model lock, and immutable model artifacts. Reconstruct Python dependencies from a reviewed lock with exact versions and hashes; the model lock does not replace the Python environment lock. Pip supports version pinning and hash-based repeatable installation. [Repeatable pip installs](https://pip.pypa.io/en/stable/topics/repeatable-installs/)

```sh
# Proposed workflow, with illustrative versions and file names.
python -m pip install --require-hashes -r requirements-runtime.lock
graph-engine doctor --project project.yaml
graph-engine project check --locked --project project.yaml
graph-engine test run --project project.yaml --profile offline
graph-engine test run --project project.yaml --profile neo4j
```

`doctor` reports format, module, source-schema, target, and optional dependency compatibility. `project check --locked` performs no dependency update and never edits the lock. The Neo4j test profile uses a disposable target. Compare old-engine and new-engine outcomes against independently reviewed expectations, then produce the deployment plan. Promote the new environment only after the required evidence matches the resolved model artifacts. A maintenance update does not automatically apply graph changes.

Updating a model pack is a separate project change: select the dependency, resolve a candidate lock, show definition/property/identity differences, replay fixtures, and commit the reviewed lock. Changes to identities, edge direction, ownership, removals, or normalization require the migration rules already specified. An incompatible custom module blocks the candidate with a precise diagnostic; the system leaves its source files and current deployment untouched.

Rollback means restoring the previous tested engine environment, project commit, model lock, and compatible run-state snapshot. Engine downgrade does not reverse graph writes. Changes to the local run-ledger format require an explicit migration with backup and documented downgrade limits; never migrate it as a pip install hook. Retain the graph backup/replay process for changes already applied to Neo4j.

## Release acceptance gates

| Gate | Evidence required |
| --- | --- |
| Clean pip install | Base and selected extras install from the built wheel; required resources work outside a source checkout |
| Core-only production | No Qt import, window, listener, or UI dependency in the base production path |
| Source distribution | Fresh build succeeds and contains license, schemas, docs, templates, and intended source files |
| Upgrade preservation | Old-to-candidate upgrade leaves all authored workspace files and model-lock bytes unchanged |
| Stable graph behavior | Locked fixtures retain expected identities, edge multiplicity, properties, and path outcomes, or a documented change blocks promotion |
| Module isolation | Updating one selected pack leaves unrelated pack locks and custom module files unchanged; required transitive changes are reported |
| Compatibility refusal | Unsupported formats, engine ranges, source fields, and conflicting property ownership fail before graph writes |
| Publication integrity | PyPI, GitHub assets, release provenance, and versioned docs reference the tested artifact digests |
| Recovery | Interrupted publication resumes per destination; a previous compatible runtime can be restored without editing model sources |

These are implementation gates. The current deliverable remains a design package and native offline UI mockup, not a published distribution or an executed upgrade test suite.

# Open source structure and decisions

Keep engine code, schemas, tests, authored documentation, changelog fragments, and release workflows together in the engine repository. Keep organization model projects and reusable model packs in separately owned repositories/distributions. Publish the engine through PyPI with optional native UI/docs extras; installable examples must work from packaged resources outside a checkout. Engine upgrade and model dependency update are separate operations, with no writes to authored workspace files during installation.

Provide a license selected by the maintainer, contribution guide, code of conduct, security reporting process, issue templates, dependency update process, and a documented release/support policy. Publish a compatibility matrix only after integration tests pass. Keep engine version, YAML format version, IR format version, and model package version distinct.

The proposed decisions that implementation can proceed with are standalone delivery, YAML authority, Python core, optional native desktop, headless production, one writer per scope, upsert-only initial loading, static generated docs, and synthetic examples. Before live deployment, confirm Nautobot version and installed custom models, GraphQL exposure and pagination, Neo4j version/edition, expected record volumes, source visibility, desired retention, CSI uniqueness, MAC identity semantics, and whether WIP means Wide IP. Product naming and public namespace availability remain release decisions rather than blockers for the contract prototype.
