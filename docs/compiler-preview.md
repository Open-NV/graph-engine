# Compiler and offline preview

Compile either a GraphModel or GraphProject, then preview verified stored inputs:

```sh
graph-engine compile --model model.yaml
graph-engine preview --model model.yaml --dataset tests/datasets/core/manifest.yaml
```

From a checkout, the flat example is at
`src/graph_engine/resources/demo/core/model.yaml`. Paths in its dataset manifest
are relative to the model root. For modular fixtures, `--module MODULE_ID` selects
the declaring module root and qualifies its dataset aliases. Without that option,
each unqualified dataset alias must be unique across the whole project. Every
compiled dataset must be supplied; a module-only fixture cannot silently stand in
for a complete project fixture.

Both commands accept `--locked`, `--cache` and project-relative `--lockfile` for
GraphProject inputs. Flat locked compilation is explicitly unsupported. Flat
definitions receive the internal qualifier `model::`; authored IDs and identity
namespaces are preserved. The synthetic adapter reuses the modular validator in
memory, retaining original YAML pointers and locations, and writes no adapter files.

The `ngm-preview-ir/v1alpha1` Python IR uses frozen dataclasses for node types,
relationships, properties, identities and mapping plans, with immutable canonical
JSON instructions and byte assets. No mutable YAML objects are retained. Reported
semantic digests replace query locators with query-byte fingerprints and exclude
source-map locations and raw YAML formatting. This is a pre-alpha
preview interface, not a deployable compiled release bundle. The source map points
to original definitions. Mapping-associated diagnostics include row, mapping,
dataset and a YAML pointer with the nearest mapping's line/column. Expression
failures additionally identify their source expression path.

Expressions support explicit object paths, ordered list expansions, literals, and
the nine declared built-ins. Known incompatible transform chains and invalid
literal transforms fail compilation. Unknown source field types are validated at
runtime. Missing and null remain distinct; no implicit truthiness, string-to-number
property coercion, wildcard traversal or code evaluation occurs. MAC normalization
accepts 12 hex digits, colon/hyphen pairs, or dotted groups. Scoped IPv6 addresses
are rejected. Datetimes require an offset and normalize to UTC. Integer properties
must fit signed 64-bit storage; floats must be finite and normalize negative zero.

Node keys follow the documented `ngm-node-v1` array contract, compact JSON encoded
as UTF-8 with unescaped Unicode. Source aliases/URLs are not key components: source
instance IDs and graph scope are explicit fixture context. Relationship keys hash
`["ngm-rel-v1", scope, qualified_definition, from_key, to_key, ...discriminators]`.
Changing labels or package versions does not change entity keys. Flat and modular
relationship definition qualifiers are distinct symbolic identities.

Repeated values must agree after normalization. Missing optional properties preserve;
null follows the declared policy, defaulting to removal. Preview intents report
property removals separately. Required values are checked after aggregation.
External property augmentations must find an owner-emitted node. Explicit references
resolve after all datasets are staged; references never create placeholders.
Required properties, endpoint existence/types, and cardinality are checked against
the emitted projection only. Derived relationships remain documentation-only;
retained database graph conformance is not evaluated.

Preview reports sorted node/edge intents, a graph digest, per-entity row provenance,
and reasons for conditional suppression. The graph digest excludes provenance, so
row reordering/duplicate rows do not change graph outcomes. It never writes a graph.
All outputs retain `release_ready: false`.

Stored GraphDataset files use the existing schema. Replay verifies file/query/schema
hashes, variables, record counts, transport completion and source bindings. Fixture
context must bind every compiled source alias, including aliases used by node and
endpoint overrides. Captured schemas require both artifact and hash, but source GraphQL compatibility remains
unchecked. GraphQL error responses or missing/null record arrays fail as fixture
input errors. `records_jsonl` and ordered GraphQL pages are supported. Compiled
closure assets are immutable snapshots; draft-only external fixture files are read
with the bounded reader. Locked replay refuses files outside its cached closure.

Limits are 10,000 source rows, 1,000 expanded contexts per row, 50,000 attempted
emissions, and 100,000 aggregate record/expansion work units, plus existing file and
parser budgets. Attempted intent/provenance bytes have a conservative 16 MiB
aggregate budget, counted before serialization even when deduplication could share
values. Repeated fixture file consumption also counts against a 16 MiB budget.
Malformed stored records and blank context IDs are harness errors. Overflow fails
without partial success. No query, Cypher, network
access, Qt import, baseline update, or authored-file write occurs.

Python API: `compile_model(path, locked=False, cache=None, lockfile=None)`,
`load_dataset(compiled, model_path, manifest, module=None)`, and
`preview(compiled, datasets, context)`. FixtureInput stores canonical JSON rows and
context. Harness/input errors raise ProjectError; domain transformation/conformance
errors raise PreviewError with a structured diagnostic. The [offline fixture runner](offline-tests.md) uses the same compiler to compare
independently authored expected graphs and assert domain outcomes.
