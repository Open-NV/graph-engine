# Implementation plan

Current increment: project/module schemas, bounded read-only local/installed
module loading, dependency/export checks, controlled property extensions, typed
reference validation, and file/source provenance are implemented. See the
[modular loading guide](../modular-loading.md). C08/C09 remain partial until
executable IR and release bundles are delivered. Offline content-addressed caches,
proposed locks, and locked composition validation are now implemented; see
[cache and locks](../module-locks.md).

C02–C05 now support offline typed preview compilation and stored dataset execution;
see [compiler and preview](../compiler-preview.md) for limits. C07 now executes offline fixture suites and graph assertions; see
[offline tests](../offline-tests.md). Compiled release artifacts and portable
bundles remain planned.

The implementation proceeds through six milestones with working artifacts and exit criteria. Milestones are dependency gates, not calendar promises. The [initial evaluation alpha](../releasing.md) ships a narrower subset. The full workbench milestone includes the compiler, safe upsert runtime, optional native desktop workbench, generated diagrams, versioned documentation, PyPI distribution, and modular model projects isolated from engine upgrades. It does not include automatic deletion, live change capture, or transparent data rollback.

The documents, sample YAML, fixture, and structural JSON Schema are design artifacts. The included offline native UI mockup demonstrates the proposed interactions and limited fixture checks. It does not establish that the compiler, loader, deployment pipeline, or live integration already exists.

## Milestone 0 Contract and repository foundation

Review the offline UI mockup before implementing the full workbench. Settle the interchange contract before integrating the UI or writer. Preserve the core example as a compatibility fixture and add a synthetic custom-model example representing MAC, server, deployment, application, and load-balancer records.

| Work item | Deliverable | Acceptance criteria |
| --- | --- | --- |
| F01 Repository | Python core package, optional desktop extra, schemas, examples, docs, CI | A clean checkout has documented commands and no private dependencies |
| F02 Format contract | Flat model, project/module/lock schemas, runtime bindings, fixture assertions, semantic rules | Positive examples pass; unknown keys, duplicate YAML keys, unsupported modes, and unsafe paths fail |
| F03 Identity vectors | Frozen node/relationship key examples | Independent implementations produce identical keys for the vectors; namespace/scope changes produce different keys |
| F04 Compatibility harness | Pinned source schema fixtures and selected Neo4j test images | Versions are explicitly tested; unsupported features produce diagnostics rather than silent fallback |
| F05 Project conventions | License selection, contribution/security docs, formatting, release version policy | A new contributor can run offline checks without Nautobot credentials |
| F06 Dataset and test contracts | GraphDataset, GraphTestSuite, ExpectedGraph, local storage/retention conventions | Hashes, identities, paths, and source bindings are validated; expectations remain independent of generated actual output |
| F07 Distribution foundation | pyproject metadata, version source, base/UI/docs extras, packaged resources, source docs | A built wheel installs through pip outside the checkout; base mode has no Qt dependency; default SVG export needs no external executable |
| F08 Module contract | Module exports, qualified references, extension ownership, lock/cache rules | No order-dependent deep merge; flat-format semantics remain unchanged; custom files live outside engine installations |

Exit gate: freeze the first alpha contract and label which rules require semantic validation beyond JSON Schema. Confirm the real deployment's Nautobot schema separately from the synthetic demonstration. Public namespace/name selection can proceed independently of the core implementation.

## Milestone 1 Compiler and offline preview

| Work item | Deliverable | Acceptance criteria |
| --- | --- | --- |
| C01 Package parser | Bounded safe YAML loader with source locations | Duplicate keys, aliases, custom tags, traversal, and nonfinite values are rejected |
| C02 Semantic compiler | Typed model IR and ownership/reference validation | Every invalid reference points to the relevant YAML path and a corrective action |
| C03 Expression engine | Bounded path lookup, explicit expansion, built-in transforms | Missing/null/empty values remain distinct; invalid MAC/IP/time values fail predictably |
| C04 Intent builder | Streaming normalized node and relationship intents | Shared devices deduplicate; identities remain stable across row ordering and repeated datasets |
| C05 Preview and assertions | CLI preview plus fixture comparison | Core fixture yields 3 nodes and 2 edges; custom fixture explains each emitted entity |
| C06 Artifact build | Source manifest, compiled model, semantic digest, source maps | Same package compiles reproducibly; timestamps and absolute paths do not alter semantic digest |
| C07 Offline suite runner | Dataset replay, model conformance, exact graph comparison, expected diagnostics | Normal and duplicate fixtures match the same expected graph; missing device yields the declared error; failing comparisons cannot overwrite baselines |
| C08 Module resolution | Local/installed data-pack discovery, dependency checks, immutable cache, proposed lock | Cycles/conflicts/private exports fail; locked compilation performs no network calls or dependency changes |
| C09 Module composition | Qualified references, controlled property extensions, module source maps, portable bundle | Reordering files does not change semantics; duplicate ownership fails; bundle includes the verified dependency closure |

Exit gate: users can author a model, inspect the graph it would emit from synthetic data, and receive precise diagnostics without either external system running. Compiler tests cover cycles in graph references without requiring cyclic query execution.

## Milestone 2 Extraction planning and Neo4j loading

R04/R08 now have a bounded atomic writer and disposable Community test profile;
see [Neo4j tests](../neo4j-tests.md). Production bindings, multi-transaction
planning/recovery, leases/fencing and raw Cypher assertions remain planned.


| Work item | Deliverable | Acceptance criteria |
| --- | --- | --- |
| R01 Nautobot adapter | Read-only query execution, imported schema validation, pagination, bounded retries | HTTP 200 with GraphQL errors fails; nested unbounded collections are rejected or split |
| R02 Staging store | Disk-backed datasets, identity indexes, page receipts, snapshot digest | Extraction budgets are enforced and peak memory is bounded by configuration |
| R03 Target planner | Scope inspection, intent comparison, projected integrity checks | A sampled preview cannot be applied as a full plan; stale plans are rejected |
| R04 Neo4j writer | Managed uniqueness, batched node/edge upserts, ownership-preserving property changes | A repeated apply creates no duplicate domain data and leaves unmanaged properties unchanged |
| R05 Leases and receipts | Target-side scope lock/fencing, transaction receipts, durable ledger | Two installations cannot concurrently mutate one scope; lost-response retries do not double-apply |
| R06 Recovery | Resume and cancel at transaction boundaries | A crash after node batches resumes to the expected graph without claiming an atomic rollback |
| R07 Integrity report | Post-apply cardinality, required fields, references, counts | Failure after a commit is shown as partial failure, with a reproducible recovery path |
| R08 Neo4j test profile | Disposable target provisioning, readback, query assertions, repeat apply, receipts | Tests cannot use production target bindings; persisted business state matches offline expectations and repeated applies do not duplicate entities |
| R09 Upgrade preflight | Engine/model/ledger compatibility report, explicit ledger migration and backup | Installing the wheel performs no migration; incompatible candidates preserve current deployment and workspace |

Exit gate: a fresh target can load the synthetic model, rerun it idempotently, survive injected failures, and preserve unrelated graph content. A permission-reduced or empty extraction retains existing objects. Interface ownership changes that would leave two owners are blocked pending an explicit transition.

## Milestone 3 Automated diagrams and documentation

D01–D03 now generate bounded schema SVG/Mermaid diagrams, complete references and
source views from preview IR. See [model documentation](../model-docs.md) for
implemented scope. D06/D08/D09 now build private versioned sites with narratives and summarized
offline evidence. CI verifies the synthetic site and discards it on the runner.
D07 hosting and retention remain planned. See [site builds](../model-sites.md).
This milestone does not depend on a live source or a finished desktop UI.

| Work item | Deliverable | Acceptance criteria |
| --- | --- | --- |
| D01 Diagram model | Schema-to-diagram JSON with stable IDs and links | Every displayed edge resolves to a declared relationship and both endpoints |
| D02 Static exports | Python SVG layout, optional Graphviz/DOT backend and Mermaid text; overview, domain, neighborhood, lineage views | Rendered diagrams are readable, deterministic under pinned tools, and have text equivalents |
| D03 Reference generator | Node, relationship, dataset, mapping, policy, and example pages | Every declared type/property is covered; unpopulated definitions are labeled |
| D04 Model comparison | Semantic change classifier and diagram/text difference report | Identity and normalization changes are breaking even when display labels stay unchanged |
| D05 Cookbook | Scope-aware Cypher examples tested against synthetic Neo4j data | Example results match fixtures; variable values are parameterized |
| D06 Site builder | Strict Python static-docs build with a script-free theme, manifest, downloads, file preview | No live source access is required; broken links and missing descriptions fail the build |
| D07 Publication workflow | PR preview artifacts and versioned release publication | Previous versions remain available; package digest in docs matches release artifact |
| D08 Validation evidence publication | Synthetic coverage, profile status, artifact-bound reports | Public docs identify tested model versions and exclude private captures and raw sensitive differences |
| D09 Module and release docs | Module ownership/provenance, engine and pack release histories, upgrade instructions | Source docs ship with the sdist; generated pages preserve authored files and identify the exact resolved closure |

Exit gate: changing a declared relationship updates the reference page, diagram, difference report, and compiled model from one source change. A public build cannot include a runtime binding or raw extraction snapshot. Renderer tests cover narrow screens, long labels, and crowded domains.

## Milestone 4 Optional native workbench

| Work item | Deliverable | Acceptance criteria |
| --- | --- | --- |
| U01 Python services and jobs | Typed service calls, worker tasks, durable jobs, idempotency keys, Qt progress signals | Closing/reopening a window preserves durable job state; duplicate submission returns the same job |
| U02 Source panel in Model | Native GraphQL text editor, schema explorer, saved-query import, bounded preview | Imported query text is frozen into the package; secrets never enter model content |
| U03 Model editor | YAML completion and diagnostics plus structured property forms | Edits round-trip through the same compiler; external changes are detected before overwriting |
| U04 Mapping inspector | Row-to-entity trace with normalized identities and provenance | A user can explain where a node, property, and edge came from |
| U05 Diagram viewer | Search, filters, zoom, selection details, downloadable static exports | View filtering changes presentation only; hidden types remain in the catalog |
| U06 Plan and export actions | Plan artifacts, CLI/CI command handoff, progress/results, exact-version docs links | Published, planned, applying, failed-partial, and deployed states are distinguishable; no UI process is needed for deployment |
| U07 Optional UI boundary | UI off by default, lazy Qt imports, core-only production image, independent target profiles | Base install passes without Qt/display; production rejects UI; local Prod inspection uses reader credentials |
| U08 Validate workspace | Capture/import library, saved bundles, profile execution, expected/actual graph view | Users can replay one dataset against two model versions and inspect precise outcome differences without reconnecting to the source |
| U09 Module context | Owner/version/source in Model; current/candidate dependency comparison in Validate | Users identify upstream versus local fields and review proposed changes within the existing three areas |

Exit gate: a user can import a query, define a mapping, preview a fixture, inspect its diagram, explore a bounded development graph, run saved tests, and export docs through the native workbench. Deployment runs through the same CLI/CI plan/apply contract. GUI and CLI compilation/testing produce equivalent semantic results. Windows, macOS, Linux, keyboard access, cancellation, and headless packaging pass their release checks.

## Milestone 5 Full workbench alpha

These exit criteria are future targets beyond the initial 0.1.0a7 evaluation release.

| Work item | Deliverable | Acceptance criteria |
| --- | --- | --- |
| Q01 End-to-end examples | Core inventory and synthetic application/MAC/load-balancer packages | Both can be reproduced from a clean checkout and an optional local demo database |
| Q02 Fault suite | Crash, lease loss, rate limit, source drift, conflict, and pagination tests | Failure modes preserve receipts and never present partial work as success |
| Q03 Measured scale | 10k-node functional and 100k-node/500k-edge stress reports | Report hardware and dataset shape; bounded memory and documented operating limits |
| Q04 Distribution | PyPI wheel/sdist, GitHub artifacts, core-only container, optional extras, packaged demo | Clean pip installations and sdist rebuilds work outside the source tree; resources and docs are included correctly |
| Q05 Maintainer docs | Release process, support matrix, triage guide, migration policy | Maintainers can build and publish exactly the tested artifact |
| Q06 Public documentation | Framework site and immutable sample-model documentation | Source links, downloads, diagrams, version index, and package digests are verified |
| Q07 Outcome validation gate | Required offline/Neo4j evidence, asserted relationship/identity coverage, failure-detection checks | Failed, error, skipped, or unknown required checks block release; deliberately incorrect edges/properties are detected |
| Q08 GitHub/PyPI pipeline | Protected release tags/environments, OIDC publishing, attestations, artifact hashes, publication ledger | Publishing consumes tested bytes; candidate/final artifacts are separately validated; failed destinations can resume without rebuilding |
| Q09 Upgrade preservation | Old-to-candidate environment tests against unchanged organization workspace and module lock | Authored files and lock remain byte-identical; graph outcome differences block promotion unless explicitly accepted |
| Q10 Independent model releases | Standalone data-pack/archive build, provenance/license metadata, compatibility report | Pack upgrades are separately selected and tested; no engine fork or direct site-packages edits are required |

Exit gate: the released alpha satisfies the end-to-end acceptance scenario below and documents every feature deferred to subsequent releases. No live production deployment is implied by the release milestone.

## Subsequent releases

| Capability | Prerequisite | Required design work |
| --- | --- | --- |
| Scoped reconciliation | Reliable receipts and source visibility contracts | Grace periods, thresholds, scope changes, shared attachments, relationship-first retirement |
| Migration execution | Stable identity keys and model difference classification | Rename/rewire plans, replay/backup strategy, interrupted migration recovery |
| Incremental extraction | Baseline full-scan correctness | Source change cursor, deletes/tombstones, cursor expiry, periodic repair scans |
| Derived relationships | Explicit fact classes and lineage | Rule contracts, invalidation, freshness, confidence and provenance |
| Shared headless execution | Stable Python service and CLI/job contracts | Shared durable jobs/artifacts, leases, audit and retention; any remote control interface requires a separately approved design |
| Visual mapping authoring | Proven YAML round-trip behavior | Canvas actions expressed as semantic document edits, conflict handling, accessible editor |
| Additional connectors | Stable source/target adapter interfaces | Capability declarations and conformance tests; avoid lowest-common-denominator semantics |
| Atomic reader cutover | Measured requirement for strict consistency | Separate graph generations and explicit reader routing/cutover behavior |

## Test matrix

Tests establish domain behavior and recovery guarantees, rather than merely repeating implementation details. The Automated validation and local datasets section defines the product-level replay system; these checks must be runnable by model authors, not only by core developers. Every test binds immutable input data to separately reviewed outcomes and reports model-rule coverage.

| Test area | Required cases | Success condition |
| --- | --- | --- |
| Identity | Same source UUID across queries; same UUID across source instances; reordered composite fields | Declared equivalent entities merge; distinct identities stay separate; schema field order controls composite identity |
| MAC and IP semantics | Alternate MAC notation; duplicate MAC across NICs; equal private IP in different namespaces | MAC normalization merges address values only; NICs and scoped IPs remain distinct |
| Properties | Missing, explicit null, empty string, false, zero, invalid list/map | Policies are honored without truthiness bugs or accidental property loss |
| Mapping | Nested list expansion, empty list, missing list, repeated device, cross-dataset references | Deterministic output with explicit errors for unsupported or ambiguous shapes |
| Graph integrity | Interface with two owners; missing required endpoint; unpopulated documented type | No invalid plan is silently accepted; coverage limitations are visible |
| Source API | Authentication failure, field drift, HTTP 200 errors, repeated pages, silent server cap | Extraction fails or adjusts through verified adapter behavior; no false complete snapshot |
| Permissions | Fewer visible rows, null related object, empty collection | No deletion; required missing references produce diagnostics |
| Target scope | Foreign properties, foreign nodes, overlapping writer attempt | Unowned content survives; target lease rejects concurrent mutation |
| Retry | Commit succeeds but response is lost; crash before/after receipt checkpoint | Retry uses the committed receipt and converges without duplicate domain entities |
| Concurrency | Lease expiry plus old worker retry; plan revision changes | Fencing blocks stale writes and stale plans fail before changes |
| Diagram | Zero-instance type, parallel relationship definitions, long labels, over-budget view | Schema remains accurate and every intentional truncation is visible |
| Documentation | Missing descriptions, broken links, internal package to public target, prior release archive | Build/publish fails appropriately and older versions remain accessible |
| Versioning | Label rename, identity normalization change, required-property addition | Change classifier distinguishes data migration from additive documentation changes |
| Dataset integrity | Changed bytes, missing bundle, wrong query hash, incompatible capture schema | Fail before transformation with a harness error; do not refresh from production implicitly |
| Expected outcomes | Wrong edge direction, duplicate edge, altered property, missing application path | Exact comparison or typed assertions detect the defect even when entity counts match |
| Test evidence | Changed expectation or engine version; required profile skipped | Stale evidence cannot pass release gates and unknown/skipped required checks remain blocking |
| Optional native UI | Core-only install, missing display, explicit production UI request, local Prod profile | No Qt import by default; production remains headless; target choice does not enable UI |
| Desktop responsiveness | Slow query, cancellation, target switch, stale result, keyboard inspection | No frozen event loop or cross-target result display; equivalent text access to graph details |
| Distribution | Wheel/sdist install outside checkout, missing optional extra, absent Graphviz | Base workflow works through pip; optional dependency errors identify only the requested capability |
| Modular composition | Diamond/cyclic dependencies, collisions, qualified refs, private exports, property extensions | One compatible dependency version; deterministic IR; owner/identity conflicts fail before writes |
| Engine upgrade | Existing custom modules/docs/tests/bindings and model lock under old/new engines | Authored bytes remain unchanged; fixtures verify semantic compatibility; ledger changes require explicit migration |
| Model update | Selected pack update, transitive constraint change, stale/corrupt cache | Proposed lock shows every change; unrelated custom sources remain unchanged; no hidden network fallback |

## End to end acceptance scenario

Start with synthetic inventory containing one switch, two interfaces, one server/NIC, one MAC value, one scoped IP address, one application and deployment, one frontend VIP listener, one pool, and one backend endpoint. Exact counts beyond the core fixture are defined when the expanded model package is added; counts must not be inferred from labels because one entity may carry several labels.

1. Validate the YAML and source schema fixture, compile the package, and render the schema diagrams without network access.
2. Preview a server/NIC row and inspect the exact identities, normalized MAC, IP context, and relationship provenance it produces.
3. Load the complete fixture into an isolated managed Neo4j scope. Verify the server-to-application and virtual-service-to-backend paths.
4. Apply the same snapshot again. Business properties and entity counts remain unchanged; only documented operational metadata may change.
5. Change an application description and confirm that the plan updates the intended owned field while preserving unrelated target properties.
6. Remove an interface from the source fixture. The initial loader reports it missing and retains it.
7. Attempt a relationship change that would violate ownership cardinality. The plan blocks it and identifies the required transition.
8. Inject a crash after a committed batch but before the local checkpoint. Resume and verify the target receipt prevents duplicate application.
9. Change a relationship description and add an optional property. Regenerate model differences, diagrams, and reference pages from the new package.
10. Publish the sample model under a new immutable documentation version. Verify the old version still resolves and the graph run links to its own package version.
11. Install the released wheel into a new core-only environment and use the same organization workspace and model lock. Verify all authored file hashes are unchanged and fixture outcomes remain compatible.
12. Propose a core model-pack update while retaining custom MAC/application modules. Inspect the candidate lock, semantic difference, and test results before selecting the new closure.

## Implementation completion criteria

The alpha is complete when a contributor can install the application through pip, compose core and custom modules without forking engine source, upgrade the engine while preserving authored files and locked model dependencies, run both sample packages, inspect source-to-graph mappings, load and retry them safely, and generate/publish accurate versioned model documentation using the documented workflows. The engine must report its limitations through explicit errors and capability reports. Feature checkboxes alone do not satisfy the identity, provenance, completeness, and recovery contracts. Model authors must also be able to retain local datasets, execute offline and isolated Neo4j suites, compare actual graph outcomes with independent expectations, and use matching evidence to gate a release.

The first implementation task is F01/F02/F03 together: establish the repository, freeze the format and identity vectors, and make the core example pass offline structural and semantic validation. The next task is C03/C04/C05: demonstrate the full source-row-to-graph transformation before building target writes or a polished UI.
