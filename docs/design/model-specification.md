# YAML specification

Implementation status: project/module structure, explicit draft loading, and
static composition checks are implemented as described in the
[modular loading guide](../modular-loading.md). Offline cache/lock generation and validation are implemented in the
[cache and lock guide](../module-locks.md); [offline preview compilation](../compiler-preview.md) is implemented; live execution remains planned. The [offline suite runner](../offline-tests.md) executes stored expectations.
The guide identifies current limits and unsupported
checks; the broader contracts below are design requirements.

This is the proposed `graphmodel/v1alpha1` contract. In this section, MUST identifies a conformance requirement for the planned implementation. The accompanying JSON Schema checks document structure; semantic validation, execution behavior, and compatibility checks also remain required. Passing the schema alone does not establish that a package can run against a particular Nautobot instance.

The flat format supports static query files, offset-paginated datasets, typed graph definitions, explicit list expansion, built-in transformations, cross-dataset references, upsert-only writes, static diagram views, and synthetic documentation examples. Modular composition is specified separately below through explicit GraphProject, GraphModule, and GraphModelLock contracts. Remote includes, arbitrary Cypher transformations, generic package inheritance, executable code plugins, destructive migration, reconciliation deletion, and change-data capture remain outside the initial contracts. Unknown fields and formats fail rather than being silently reinterpreted.

## Package layout and versioning

```text
model.yaml
queries/
  interfaces.graphql
docs/
  overview.md
fixtures/
  interfaces.json
  expected.json
```

Paths are package-relative, UTF-8, and case-sensitive. Referenced files MUST resolve within the package root. URLs, absolute paths, parent traversal, and symlink escapes are rejected. A released package includes every referenced file and a checksum manifest. Runtime bindings and secrets are not package members. Files not listed by the compiler's manifest are not implicitly published.

`apiVersion` versions the YAML language. `metadata.version` versions the particular graph model. The engine and IR have independent versions. An engine must reject an unknown format version. Model releases use major/minor/patch semantics after stabilization; pre-1.0 changes still require explicit change reports and migration classification.

| Top-level field | Required | Contract |
| --- | --- | --- |
| apiVersion | Yes | Exactly `graphmodel/v1alpha1` |
| kind | Yes | Exactly `GraphModel` |
| metadata | Yes | Model name, version, and description |
| sources | Yes | Stable local aliases and their adapter types; no credentials |
| datasets | Yes | Query, variables, response path, pagination, and coverage |
| schema | Yes | Node and relationship definitions |
| mappings | Yes | Dataset-to-entity transformation rules |
| sync | Yes | Explicit runtime behavior supported by this format |
| views | Yes | Named static diagram views |
| documentation | Yes | Audience, included narrative, and synthetic examples |
| testing | Optional for draft authoring; required for release | Local suite files and required validation profiles |

Unknown keys are errors at every modeled level, including property descriptors and transformation definitions. Arbitrary GraphQL variable objects and explicit literal values are the intentional exceptions. Duplicate YAML keys, unsafe constructors, anchors/aliases, nonfinite numbers, and excessive nesting are rejected before JSON Schema validation. Preserve file/line/column information for diagnostics.

Stable definition IDs use lowercase letters, digits, and underscores, beginning with a letter. Neo4j labels use validated identifiers beginning with a letter. Relationship types use uppercase letters, digits, and underscores. `_NGMEntity` and the `_ngm_` property prefix are reserved. Schema property names use the same stable-ID grammar; mapping keys must reference declared properties exactly.

## Modular project and model pack contract

A `GraphProject` composes independently owned `GraphModule` packages. These are new explicit contracts, `graphmodel-project/v1alpha1` and `graphmodel-module/v1alpha1`; they do not add unrecognized fields to the existing flat `graphmodel/v1alpha1` format. The flat format remains supported. The modular compiler emits a versioned compiled bundle with source maps and module provenance. No generic YAML deep merge or order-dependent override is permitted.

The engine distribution, model-pack distributions, and local workspace have separate lifecycles. Upgrading the engine replaces installed application files. It neither resolves newer model packs nor writes into the workspace. The project owns which modules are active and the reviewed exact dependency lock.

### Project manifest

The project manifest declares model release metadata, an engine compatibility range, named source contracts, enabled modules, common sync policy, documentation inputs, and required test suites. Runtime target profiles and secrets remain separate. Module selection uses stable IDs; changing a friendly name or dependency version must not change graph identity.

```yaml
apiVersion: graphmodel-project/v1alpha1
kind: GraphProject
metadata:
  name: enterprise_infrastructure
  version: 0.1.0
  description: Organization-owned infrastructure graph
requires:
  engine: ">=0.1,<0.2"
sources:
  nautobot:
    adapter: nautobot_graphql
modules:
  - id: core_inventory
    distribution: ngm-models-core
    version: ">=0.1,<0.2"
    resource: ngm_models_core/packs/core_inventory/module.yaml
  - id: acme_mac
    path: modules/acme_mac/module.yaml
lockfile: model-lock.yaml
sync:
  mode: upsert
  missing_records: retain
  on_unresolved: error
  on_conflict: error
  batch_size: 1000
documentation:
  audience: internal
  include: [docs/overview.md]
testing:
  suites: [tests/project-suite.yaml]
  required_profiles: [offline, neo4j]
```

Distribution names above are illustrative and unreserved. A module entry uses exactly one source: a workspace-relative manifest `path`, or an already installed `distribution` plus a version requirement and package-resource path. Local paths cannot escape the project root. Resource paths must resolve inside the explicitly selected distribution's file manifest. No implicit search of the working directory, remote URL includes, filesystem glob imports, or executable entry-point loading is allowed.

The resolver reads distribution metadata and data resources without importing the pack's Python modules. Installation through pip is an operator action; compile/test/apply never invokes pip or accesses an index. An installed pack is available, not automatically enabled. Source distributions can execute build code when installed, so calling a pack data-only describes the runtime contract rather than making arbitrary package installation a sandbox.

### Module manifest and files

```yaml
apiVersion: graphmodel-module/v1alpha1
kind: GraphModule
metadata:
  id: acme_mac
  version: 0.1.0
  description: MAC identities and configured interface assignments
requires:
  engine: ">=0.1,<0.2"
  modules:
    core_inventory: ">=0.1,<0.2"
  sources: [nautobot]
exports:
  nodes: [mac_address]
  relationships: [has_mac]
files:
  datasets: [datasets/mac_addresses.yaml]
  nodes: [schema/nodes.yaml]
  relationships: [schema/relationships.yaml]
  mappings: [mappings/mac_addresses.yaml]
  views: [views/addresses.yaml]
documentation:
  include: [docs/overview.md]
testing:
  suites: [tests/suite.yaml]
```

Every file is explicitly listed. Each section file contains a mapping keyed by local definition ID, using that section's existing typed contracts. For example, a `nodes` file contains node definitions, without a repeated `schema.nodes` wrapper. Dataset queries and all nested file references resolve relative to the declaring module root, including suite and fixture files. Project-level files resolve relative to the project root. Compilation records the owning root and original file/line so a diagnostic always points back to the authored file.

Module-local IDs retain the lowercase identifier grammar. Cross-module references use `module_id::local_id`, for example `core_inventory::interface`. They may appear only in typed reference fields, such as relationship endpoints, mapping node references, and views. The compiler resolves parsed reference fields; it never performs global text replacement in GraphQL, literal values, identity expressions, or docs. Only explicitly exported definitions can be referenced by another module, and the dependency must be declared in `requires.modules`.

An organization can declare `has_mac` from `core_inventory::interface` to its own `mac_address`, then add independent application, server, and load-balancer modules. This reuses the core interface identity without duplicating its node definition. Referencing a node does not transfer ownership of its properties or authorize creation of incomplete placeholder nodes.

Namespaces isolate definitions, but they do not automatically isolate domain entities. Existing semantic checks still reject duplicate entity identity namespaces, conflicting property writers, contradictory endpoint types, and incompatible cardinality. Two definitions that happen to share a Neo4j label must not be assumed to represent one entity. Two models intentionally describing the same physical record need one canonical definition and explicit references or an allowed extension.

### Extension and conflict rules

The initial composition contract supports adding new types, relationships, mappings, views, tests, and docs, and referencing exported types. It does not silently replace existing definitions. An extension to a shared type is explicit: the owner declares an allowed `node_properties` extension point for that exported node, and the consuming module declares additions in a `property_extensions` section file. Each extension entry names the qualified target and new optional property descriptors. Added property names begin with the extending module ID plus `_`; its mappings own only those added fields.

Property extensions cannot change identity, labels, existing properties, requiredness, endpoints, fact class, cardinality, or upstream writer ownership. They cannot create a missing upstream entity. Duplicate property additions and conflicting writers fail compilation. The composed reference documentation shows each field's owning module. More invasive customization uses a separately maintained model definition and an explicit migration plan, not an automatic deep override.

For example, the owner manifest can declare `extension_points: {node_properties: [interface]}`. The consuming manifest adds `files.property_extensions: [schema/interface_extensions.yaml]`. That section file contains an entry such as:

```yaml
interface_inventory_tag:
  target: core_inventory::interface
  properties:
    acme_mac_inventory_id:
      type: string
      required: false
      description: Organization-owned interface inventory identifier
```

Resolve the module dependency graph before compilation. Cycles, missing dependencies, conflicting version requirements, duplicate local IDs, duplicate module IDs with different content, and private-reference access are errors. A shared transitive dependency resolves to one compatible version and digest. Sort definitions canonically; changing module/file enumeration order must not change graph semantics. Disabled or removed modules are reported in the model difference; the first-release retain policy does not silently delete their previously loaded entities.

The modular bundle uses stable qualified definition IDs. Version numbers, display aliases, installation directories, and module file locations are excluded from graph identity inputs. Node identity uses the declared source/composite namespace as before; relationship definition identity remains stable across pack patch updates. Converting an already deployed flat model to qualified modular IDs requires an explicit identity-preservation/migration plan, particularly for relationship keys. Existing flat packages keep their IDs until that transition is approved.

### Resolution lock and release artifact

`model-lock.yaml` uses a distinct `graphmodel-lock/v1alpha1` contract. It records the project manifest digest, resolver version, and for every module: stable ID, exact version, format, declared dependencies, origin kind, source/resource locator without credentials, canonical file-content manifest digest, and ordered file path/hash entries. Record the original wheel/archive hash when the artifact is available; installed metadata alone is not proof of an original wheel hash. Store only portable project-relative paths, never a developer's virtual-environment path.

Resolution copies verified pack data to a read-only cache keyed by its content digest. Local module changes are hashed and reported; release/apply rejects a lock that no longer matches them. Development checks may report an unlocked draft, but cannot claim release-ready evidence. Ordinary locked compilation uses the exact cached closure rather than choosing whatever newer pack happens to be installed. Missing cached content is a reproducibility error with an explicit restore/import action; it does not trigger a network update.

The distributable project release contains the complete verified module closure, queries, approved docs, schemas, synthetic fixtures, original module manifests, lock, file manifest, and compiled model. It excludes runtime bindings and private captures. This artifact can run on a target that has no model-pack wheels installed. Copyright/license notices from included packs are retained. Project visibility is the most restrictive included audience unless an explicit reviewed public export removes internal content.

There are three separate locks: Python dependency pins/hashes reconstruct the engine environment; `model-lock.yaml` freezes data-model dependencies; the deployment ledger binds a particular resolved model and engine execution to a graph scope. They are linked in release evidence but are not interchangeable.

### Upgrade behavior and diagnostics

| Operation | Files it may change | Files it must preserve |
| --- | --- | --- |
| pip engine upgrade | Installed engine/dependency files in its environment | Project YAML, modules, GraphQL, authored docs/tests, model lock, bindings |
| Install a model-pack wheel | That distribution in the Python environment | Existing selected model closure and workspace |
| Initial project resolution | Proposed lock and verified cache | Authored module content |
| Explicit dependency update | Candidate lock, cache, semantic difference report | Existing lock until accepted; all custom sources |
| Test/diagram/docs build | Dedicated output and evidence directories | Authored files, baselines, dependency lock |
| Migration command | A proposed patch/plan in a new file | Active project and graph until explicit application |

Proposed commands are `graph-engine project check --locked`, `graph-engine modules resolve`, `graph-engine modules update core_inventory --propose`, `graph-engine modules inspect`, and `graph-engine project bundle`. An update proposes a separate lock and includes any necessary transitive changes; it never silently adopts every available pack update. The native Model inspector adds module owner/version and source location, and Validate can compare the current and candidate dependency sets without adding another top-level UI area.

Diagnostics include `MODULE_VERSION_CONFLICT`, `MODULE_CYCLE`, `MODULE_NOT_EXPORTED`, `MODULE_CONTENT_CHANGED`, `LOCK_STALE`, `LOCK_ARTIFACT_MISSING`, `EXTENSION_NOT_ALLOWED`, and `PROPERTY_OWNER_CONFLICT`. Each names both owners or versions where applicable and the affected YAML locations. Compatibility failure preserves the current files and deployment; it does not promise that all future custom models will run unchanged.

### Required contract tests

Test local-only projects, installed data-pack resources, diamond dependencies, cycles, duplicate IDs, private exports, qualified references, property extension ownership, path/symlink escapes, corrupt cache entries, stale locks, and enumeration-order invariance. Replay an organization fixture under the old and candidate engine while holding module digests fixed. Verify node/edge identity, properties, multiplicity, and path outcomes, not just counts. Hash authored files and the accepted lock before and after upgrade/check/test/build operations. Require exact preservation.

Separate project/module schemas and typed fragment references are now implemented
for draft checking and locked cached replay. The current lock contract uses
per-file content-addressed blobs and exact engine-version validation, as described
in the [cache and lock guide](../module-locks.md). Release bundles remain planned.
The flat GraphModel schema does not validate modular manifests; the offline UI
sketch editor remains separate from the module loader.

## Source and dataset definitions

`sources.<alias>.adapter` is `nautobot_graphql` in this format. A runtime source binding supplies the endpoint, stable instance ID, authentication reference, TLS settings, and request limits. A source alias is a local handle, not a global identity.

| Dataset field | Semantics |
| --- | --- |
| source | Existing source alias |
| query | Package-relative `.graphql` file |
| operation | Named query operation to execute |
| variables | JSON-compatible non-secret variable values |
| records | Object path to the top-level result array, such as `data.interfaces` |
| pagination.mode | `offset` for the initial adapter |
| pagination.limit_variable | GraphQL variable receiving the page size |
| pagination.offset_variable | GraphQL variable receiving the current offset |
| pagination.page_size | Positive integer, at most 10,000; source capability can impose a smaller maximum |
| pagination.max_pages | Positive page budget; reaching it before completion fails extraction |
| pagination.max_records | Positive record budget; exceeding it fails extraction |
| coverage.mode | `partial` in v1alpha1; no deletion authority |
| coverage.description | Human explanation of projection and visibility limits |

Pagination variables MUST be declared by the selected operation and compatible with its argument types. Users cannot also supply them in `variables`. Start at offset zero; increment by the requested page size only after a successful page. The adapter must verify that the server honors the requested page size or account for a known cap before using short-page termination. Reaching an exact full page requires another request to establish completion. The final allowed page can still be successful if it proves completion.

The result at `records` must be an array. A missing or null result collection is an extraction error, not an empty dataset. Pagination completion does not confer authoritative visibility. A live source schema fingerprint is compared with the imported fingerprint; an additive source change may warn, while changes affecting the query or mapping block the run.

## Node definitions

Each node definition contains `labels`, `domain`, `description`, `identity`, and `properties`. Multiple labels describe one entity; they do not create multiple entities. The stable node definition ID remains independent of its display labels.

| Identity strategy | Required schema fields | Required mapping fields |
| --- | --- | --- |
| source_record | `strategy`, `namespace` | Exactly `identity.id` |
| composite | `strategy`, `namespace`, ordered unique `fields` | Exactly those named identity fields |

The source-record namespace normally names the originating model. Composite fields are explicit semantic identity components; they need not all be displayed properties. Identity normalization occurs before hashing. Every component must become a nonempty string. Null, missing, list, or object components fail; implicit type conversion is forbidden. Different identity namespaces keep unrelated entities separate.

Composite identities deliberately share across source aliases within the managed scope. Include a source or network-context field in the composite key when that sharing is not appropriate. A MAC key based on a normalized address represents an address value. It must not be used as a server or NIC key. IP keys need namespace or equivalent routing context in addition to the host address.

Property descriptors require `type` and `description`; `required` defaults to false. Supported types are `string`, `integer`, `float`, `boolean`, `date`, `datetime`, and `list`. Lists require an `items` scalar type and homogeneous, non-null values. Nested maps, nested arrays, and arbitrary JSON are not graph properties in this format. Dates use ISO calendar dates. Datetimes require an offset and normalize to UTC. Floating-point values must be finite. Booleans are not accepted as integers.

`required: true` means that the aggregated newly emitted entity must contain a non-null valid value. Required source fields must be available for the emitting mapping; conflicting preserve/remove policies on a required field are compile errors. Optional fields use `on_missing: preserve` and `on_null: remove` by default. Explicit `error` policies can require stricter source behavior. A missing optional field on a new node creates no property. An empty string is a present value unless the domain adds a separate validator; identity strings may never be empty.

## Relationship definitions

Each relationship definition contains `type`, `from`, `to`, `description`, `fact`, `identity`, `cardinality`, and `properties`. `from` and `to` refer to stable node definition IDs. Direction is semantic and appears identically in diagrams, reference pages, and emitted Cypher.

`fact` is `configured`, `observed`, or `derived`. The first two can be emitted by mappings. Derived definitions are documentation-only in v1alpha1; the compiler rejects mappings that populate them. A future derivation subsystem must record rule version, inputs, freshness, and invalidation behavior.

Endpoint identity creates one relationship for each definition and directed endpoint pair. Discriminated identity adds ordered `fields` whose expressions are supplied by the mapping. Relationship keys always include their definition ID and endpoint keys. An independent observation with several participants should be a node rather than a discriminated edge when other entities need to reference it.

Cardinality has `outgoing` and `incoming` bounds, each with a nonnegative `min` and a nonnegative integer or null `max`. Null means unbounded; finite max must be at least min. Outgoing bounds apply per source node for this definition; incoming bounds apply per destination node. Thus incoming `{min: 1, max: 1}` for `has_interface` means that each included Interface has exactly one owning Device through this relationship.

Validate maximum bounds against the planned post-apply managed graph, including retained edges. Validate minimum bounds for newly emitted nodes within the declared projection; mark checks unknown for portions of retained/source inventory whose coverage is not established. Do not claim enterprise-wide completeness from a filtered package. A failing required check blocks apply; diagnostics distinguish failed, passed, and unknown.

## Mapping and expression language

A mapping selects one dataset. Each record establishes `row`. Optional `for_each` entries expand explicitly named list paths in order and bind an alias. An entry can refer to `row` or a previously bound alias. An empty array emits no expanded rows. Missing or null arrays fail by default. Aliases must be unique, cannot shadow `row`, and must reference arrays. Multiple expansions can form a Cartesian product; compilation displays the expansion plan and runtime enforces a per-record expansion limit. Prefer separate mappings to accidental cross-products.

Expressions are objects containing exactly one of `path` or `literal`, plus an optional ordered `transforms` array. Paths use dot-separated object keys, with no wildcards, function calls, or implicit list traversal. At runtime only `row` and declared expansion aliases are roots. `records` is evaluated against the response envelope instead. Literal values are JSON scalars or flat arrays. Transform evaluation never invokes Python, Jinja, shell, or Cypher.

| Transform | Input and output contract |
| --- | --- |
| trim | String to string with leading/trailing whitespace removed |
| lower / upper | String case transformation; only use when identity semantics allow it |
| uuid | Parse UUID text and return canonical lowercase hyphenated text |
| mac | Parse supported 48-bit MAC notation and return lowercase colon-separated text |
| ip_host | Parse IPv4/IPv6 host or host/prefix input and return canonical host text; namespace remains separate |
| integer | Integer or signed decimal integer text to integer; reject truncating floats and booleans |
| boolean | Boolean or case-insensitive `true`/`false` text to boolean; no truthiness coercion |
| datetime_utc | Offset-aware ISO datetime to normalized UTC representation |

Missing and null are preserved as sentinels until the target field's policy is applied. A transform does not turn missing into a default value. Transform order is meaningful. The compiler type-checks chains where source types are available; the runtime validates actual values.

`nodes.<local_alias>` declares the stable schema node ID, optional source alias override, identity expressions, and property expressions. The default source is the mapping's dataset source. `when_present` can explicitly suppress an optional node emission when its expression is missing or null. It is not a general condition language. The preview counts suppressed emissions and shows why they were omitted.

`relationships.<local_alias>` refers to a relationship definition, two endpoints, optional discriminator identity expressions, and property expressions. A local endpoint is `{local: alias}` and references a node emitted in the same expanded row. An explicit reference supplies `{node: definition_id, source: optional_alias, identity: expressions}` and resolves across datasets using the normal identity rules. The source override applies only to source-record identity. References never create nodes by themselves.

If an optional node was suppressed, a relationship referring to it must also be explicitly suppressed with `when_present`; otherwise the unresolved reference is an error. This avoids silently losing required relationships. Reference resolution occurs after all required datasets have been staged, allowing cyclic graph relationships without cyclic execution dependencies.

For each node definition and property, at most one mapping owns value production in v1alpha1. Repetition within that mapping must agree after normalization. References from other mappings are unrestricted. Initial required properties are checked after deduplication. A node definition may be documentation-only, but the compiler marks it unpopulated; documentation distinguishes declared types from types populated by this package.

## Address mapping fragment

This fragment illustrates a custom MAC mapping; it must be placed inside a full package with a dataset exposing the selected field. It is not a claim about a particular installed custom Nautobot schema.

```yaml
# schema.nodes.mac_address
labels: [MACAddress]
domain: addressing
description: A MAC address value that may be assigned to multiple interfaces.
identity:
  strategy: composite
  namespace: mac_address
  fields: [address]
properties:
  address:
    type: string
    required: true
    description: Canonical lowercase colon-separated MAC address.
```

```yaml
# mappings.<mapping_id>.nodes.mac
node: mac_address
when_present: {path: row.mac_address}
identity:
  address:
    path: row.mac_address
    transforms: [{op: mac}]
properties:
  address:
    path: row.mac_address
    transforms: [{op: mac}]
```

An interface-to-MAC relationship must be suppressed under the same optional-field condition when no MAC is present. An IP composite identity should similarly normalize address text while retaining a separate namespace component. Removing an IP prefix length is a presentation/identity choice and must not remove its address-space context.

## Sync policy and environment bindings

The initial sync contract requires `mode: upsert`, `missing_records: retain`, `on_unresolved: error`, `on_conflict: error`, and `batch_size` from 1 to 10,000. Unknown modes are rejected. These explicit constants prevent a package from appearing to request deletion, conflict suppression, or quarantine behavior that the first implementation does not provide.

Runtime binding structure is separate from the model schema. The following is the proposed binding shape; no secret values appear in the package:

```yaml
apiVersion: graphmodel-runtime/v1alpha1
graph_scope_id: demo-infrastructure
sources:
  nautobot:
    instance_id: demo-nautobot
    url_env: NAUTOBOT_URL
    token_env: NAUTOBOT_TOKEN
target:
  adapter: neo4j
  uri_env: NEO4J_URI
  username_env: NEO4J_USERNAME
  password_env: NEO4J_PASSWORD
  database: neo4j
```

The final runtime schema must additionally define TLS configuration, request budgets, artifact storage, retention, and optional publishing destinations during the foundation milestone. It is intentionally not accepted by the GraphModel JSON Schema. Runtime secrets are resolved immediately before use and excluded from artifacts and diagnostics. Dataset variables that change projection scope contribute to snapshot and plan digests.

## Views and documentation configuration

Each static view declares `title`, `description`, explicit `nodes`, explicit `relationships`, `direction` of `LR` or `TB`, and `max_nodes`. All selected relationships must have both endpoints selected. Layout is presentation configuration; it does not alter graph semantics. Automatic neighborhood, lineage, and difference views are compiler-generated products rather than additional mapping rules in v1alpha1.

`documentation.audience` is `public` or `internal`. `include` is an explicit list of local narrative files. `examples` contains stable IDs, descriptions, `synthetic: true`, dataset-to-fixture file bindings, and an expected-result file. Dataset references and file existence are semantic checks. Public builds may only consume files in the approved package manifest. Audience policy does not replace hosting access control.

Documentation fixtures contain GraphQL-style response envelopes and use the same mapping semantics as live data. The original simplified expected-result file remains a documentation illustration. Automated suites use the separate ExpectedGraph contract below, with explicit identity fields and local endpoint references; it supports both source-record and composite keys. Generated actual results are never used as an automatically accepted expected baseline.

## Automated test suite contract

`testing.suites` lists package-relative GraphTestSuite files. `testing.required_profiles` lists `offline` and/or `neo4j`; every required profile must have applicable cases and passing evidence for release. Draft compilation can omit testing, but release validation cannot. The first release requires both profiles for the bundled examples. A test case that expects a transformation rejection does not provide writer coverage merely because it was selected under the Neo4j profile.

Three companion contracts share `apiVersion: graphmodel-tests/v1alpha1`: GraphDataset describes local inputs, GraphTestSuite describes cases and assertions, and ExpectedGraph describes independently reviewed graph outcomes. Their structural JSON Schemas are included in the design package. In flat packages, paths in all three are relative to the model package root, not the suite file's directory. In modular projects, module-owned suites use their declaring module root and project-owned suites use the project root; compiled bundles preserve this ownership through explicit source maps. Compiler checks additionally enforce containment, unique case/ref IDs, source/model references, hash validity, profile compatibility, and expected property types.

A dataset alias resolves to a manifest. Each manifest binds source aliases to stable fixture instance IDs and a fixed graph scope. Each dataset entry names its representation, ordered files and SHA-256 hashes, logical record count before deduplication, query hash, variables, transport completion, and source-schema status. The selected query and variable digests must match the model execution contract; mismatches require explicit fixture migration, not silent relabeling. Captured schemas require a resolvable artifact matching their hash. Capture-specific metadata and pagination receipts remain part of the adapter capture contract. Secrets are excluded.

An example manifest is:

```yaml
apiVersion: graphmodel-tests/v1alpha1
kind: GraphDataset
metadata:
  id: core
  description: Synthetic core interface response.
  origin: synthetic
  visibility: public
context:
  graph_scope_id: fixture-infrastructure
  source_instances:
    nautobot: fixture-nautobot
datasets:
  interfaces:
    format: graphql_pages
    files:
    - path: fixtures/interfaces.json
      sha256: 0882de38af6a71a10e1de0ced77c6e809aa7793ae2e04c5e37814b3c76005585
    record_count: 2
    query_sha256: c9c2a8e1ef219cebf2e6df8603bf5058fbdcc3f6358161be26e40ecd45cc772d
    variables: {}
    transport_complete: true
    source_schema_status: unverified
```

A successful case names an exact or subgraph expected result, requires model-conformance checks, and can add explicit assertions. A diagnostic case names expected phase/code pairs and optional mapping/path context. Expected diagnostics match exactly for deterministic fixtures; unrelated additional errors fail the case. Missing artifacts, hash failures, inability to start Neo4j, and runner crashes are harness errors and cannot satisfy an expected domain diagnostic.

The suite includes normal data, duplicate data, a missing required relation, and a repeated-apply writer case:

```yaml
apiVersion: graphmodel-tests/v1alpha1
kind: GraphTestSuite
metadata:
  name: core_inventory
  description: Local replay, model conformance, exact outcomes, and writer idempotence.
model: model.yaml
datasets:
  core: tests/datasets/core/manifest.yaml
  duplicate_row: tests/datasets/duplicate-row/manifest.yaml
  missing_device: tests/datasets/missing-device/manifest.yaml
cases:
- id: core_graph
  dataset: core
  profiles:
  - offline
  - neo4j
  expect:
    outcome: success
    graph:
      path: tests/expected/core.graph.json
      match: exact
    model_conformance: required
    assertions:
    - kind: node_count
      node: device
      equals: 1
    - kind: node_count
      node: interface
      equals: 2
    - kind: relationship_count
      relationship: has_interface
      equals: 2
- id: duplicate_row_is_one_entity
  dataset: duplicate_row
  profiles:
  - offline
  - neo4j
  expect:
    outcome: success
    graph:
      path: tests/expected/core.graph.json
      match: exact
    model_conformance: required
    assertions:
    - kind: node_count
      node: device
      equals: 1
    - kind: node_count
      node: interface
      equals: 2
    - kind: relationship_count
      relationship: has_interface
      equals: 2
- id: required_device_identity
  dataset: missing_device
  profiles:
  - offline
  - neo4j
  expect:
    outcome: diagnostic
    diagnostics:
    - phase: transform
      code: IDENTITY_MISSING
      mapping: interface_rows
      path: row.device.id
- id: repeat_apply
  dataset: core
  profiles:
  - neo4j
  expect:
    outcome: success
    graph:
      path: tests/expected/core.graph.json
      match: exact
    model_conformance: required
    assertions:
    - kind: node_count
      node: device
      equals: 1
    - kind: node_count
      node: interface
      equals: 2
    - kind: relationship_count
      relationship: has_interface
      equals: 2
    - kind: idempotence
      applications: 2
```

ExpectedGraph nodes declare a local `ref`, schema node ID, optional source alias, normalized identity field values, labels, and business properties. Source-record nodes require a source alias. Composite identities require exactly their declared fields. Relationships declare schema relationship ID, `from`/`to` local refs, discriminator identity fields when required, and properties. Local refs are comparison handles, not database identities. Duplicate local refs and unresolved endpoints are errors. Exact comparison includes multiplicity and all business properties while excluding only documented runtime metadata.

The suite assertion vocabulary is `node_count`, `relationship_count`, `property_equals`, `relationship_exists`, `path_exists`, `query_result`, and `idempotence`. Entity selectors use schema node ID, optional source alias, and literal normalized identity fields. Path assertions declare an ordered `via` list of relationship IDs and traversal direction (`out` or `in`), with explicit source/destination identities and `exists: true` or `false`. They use bounded traversal and never infer reachability from an untyped edge.

`query_result` names a package-local Cypher file, parameters, expected JSON rows, and ordered or unordered exact comparison. It is Neo4j-profile-only and runs against the disposable fixture graph, never the deployment target. The runner rejects write/procedure operations and applies transaction/time/result budgets; target permissions must provide an additional read-only boundary where supported. `idempotence` is also Neo4j-profile-only and requires at least two applications to the same test scope. Selecting an incompatible assertion/profile combination is a suite compilation error.

A full test evidence record identifies the package, dataset, expectation, suite, runtime, and target versions. Draft suite schemas validate shape only; replay execution, expected-error matching, profile enforcement, graph comparison, coverage, and report generation remain planned runtime capabilities.

## Complete minimal model

The following complete document is the canonical core example shipped with this design package. Its structure is checked against the accompanying draft JSON Schema. Live query compatibility still requires source schema validation.

```yaml
apiVersion: graphmodel/v1alpha1
kind: GraphModel

metadata:
  name: example.infrastructure
  version: 0.1.0
  description: A minimal device and interface graph for a synthetic inventory.

sources:
  nautobot:
    adapter: nautobot_graphql

datasets:
  interfaces:
    source: nautobot
    query: queries/interfaces.graphql
    operation: Interfaces
    variables: {}
    records: data.interfaces
    pagination:
      mode: offset
      limit_variable: limit
      offset_variable: offset
      page_size: 500
      max_pages: 1000
      max_records: 500000
    coverage:
      mode: partial
      description: The visible interface projection is not deletion authority.

schema:
  nodes:
    device:
      labels: [Device]
      domain: physical
      description: A physical device represented by a Nautobot device record.
      identity:
        strategy: source_record
        namespace: dcim.device
      properties:
        name:
          type: string
          required: true
          description: The inventory name of the device.

    interface:
      labels: [Interface]
      domain: physical
      description: An interface owned by one physical device.
      identity:
        strategy: source_record
        namespace: dcim.interface
      properties:
        name:
          type: string
          required: true
          description: The inventory name of the interface.

  relationships:
    has_interface:
      type: HAS_INTERFACE
      from: device
      to: interface
      description: The source device owns the destination interface.
      fact: configured
      identity:
        strategy: endpoints
      cardinality:
        outgoing: {min: 0, max: null}
        incoming: {min: 1, max: 1}
      properties: {}

mappings:
  interface_rows:
    dataset: interfaces
    nodes:
      device:
        node: device
        identity:
          id: {path: row.device.id}
        properties:
          name: {path: row.device.name}
      interface:
        node: interface
        identity:
          id: {path: row.id}
        properties:
          name: {path: row.name}
    relationships:
      device_interface:
        relationship: has_interface
        from: {local: device}
        to: {local: interface}
        properties: {}

sync:
  mode: upsert
  missing_records: retain
  on_unresolved: error
  on_conflict: error
  batch_size: 500

views:
  physical_inventory:
    title: Devices and interfaces
    description: Device ownership of physical interfaces.
    nodes: [device, interface]
    relationships: [has_interface]
    direction: LR
    max_nodes: 30

documentation:
  audience: public
  include: [docs/overview.md]
  examples:
    - id: two_interfaces
      description: One synthetic switch with two synthetic interfaces.
      synthetic: true
      fixtures:
        interfaces: fixtures/interfaces.json
      expected: fixtures/expected.json

testing:
  suites: [tests/suite.yaml]
  required_profiles: [offline, neo4j]
```

The query file is:

```graphql
query Interfaces($limit: Int!, $offset: Int!) {
  interfaces(limit: $limit, offset: $offset) {
    id
    name
    device {
      id
      name
    }
  }
}
```

The fixture repeats one device across two interface rows. The expected result is three nodes and two relationships. All examples are synthetic; the application itself has not been implemented by this design package.

## Compiler stages and validation boundary

| Stage | Checks | Output |
| --- | --- | --- |
| Parse | Safe YAML, duplicate keys, supported scalar values | Source-located syntax tree |
| Structural | JSON Schema, known fields, format version | Typed document |
| Package | Local paths, manifest, included files | Closed file set |
| Semantic | Namespaces, references, identities, endpoint types, property ownership, bounds | Validated model |
| Source contract | Query AST, variables, schema paths, pagination capabilities | Source compatibility report |
| Compile | Canonical defaults, normalized definitions, source maps | Deterministic IR and digests |
| Fixture | Transform records, deduplicate, resolve references, assert graph | Example evidence |
| Target preflight | Version/edition, permissions, managed state, constraints | Deployment capabilities |
| Plan | Actual target differences and projected integrity | Immutable plan |

Semantic validation MUST reject undeclared mappings, incompatible identity shapes, duplicate identity namespaces, invalid local references, undeclared properties, conflicting owners, unsupported derived writers, ambiguous expansions, and diagram references with missing endpoints. JSON Schema deliberately cannot establish all of these cross-document conditions.

IR records preserve stable definition IDs, labels/types, field contracts, resolved expression trees, ownership, source locations, and view selections. Instance intents preserve logical keys, mutation intent for each property, and lineage. Both have their own format versions. The CLI and UI must consume the same diagnostics and compiled representation; editor validation is advisory until the shared Python compiler accepts the package.
