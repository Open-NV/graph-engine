# Nautobot model workspaces

Use Python 3.11 or later and your normal approved Python package index. Install
in a new virtual environment. The model distribution brings in the engine.

```sh
python -m pip install "opennv-nautobot-models==0.1.0a1" "opennv-graph-engine==0.1.0a8"
graph-engine init --pack nautobot --output inventory
graph-engine project check --project inventory/project.yaml --locked
graph-engine model-docs --model inventory/project.yaml --locked --output reference
```

Open reference/index.html locally. The private project selects the eleven
standard modules from a data-only distribution and has a modules directory for
extensions. The destination must be new, with an existing parent. Creation
compiles a locked model against the installed pack, caching exact bytes under
.graph-engine/cache. It runs project-level offline suites when declared.
No install hook, credentials, network service or live ingestion is involved.

## Inspect a complete synthetic example

```sh
graph-engine init --pack nautobot --example --output sandbox
cd sandbox
graph-engine test --model project.yaml --locked --suite tests/suite.yaml
graph-engine preview --model project.yaml --locked --dataset tests/dataset.yaml
graph-engine model-docs --model project.yaml --locked --output diagrams
```

With the engine's optional neo4j extra and local Docker on Linux or macOS,
run `graph-engine test --model project.yaml --locked --suite tests/suite.yaml --profile neo4j --target disposable`
in sandbox. This applies the synthetic graph twice and compares the readback.
See [disposable testing](neo4j-tests.md).

Read company/module.yaml, company/property_extensions.yaml and company/views.yaml.
The example adds a NIC identifier to nb_dcim::interface and links declared services
and observed network evidence to scoped records. Its queries are fictional.
The standard operations target the stock Nautobot 3.0.11 schema. Class coverage
and omissions are in the [model catalog](https://github.com/Open-NV/graph-engine/tree/main/packs/nautobot/src/opennv_nautobot_models).
Validate permissions and fields against your installation before collecting data.

## Add a private module

Keep the example separate from your actual workspace. In inventory, create a
file named modules/team/module.yaml with this initial content.

```yaml
apiVersion: graphmodel-module/v1alpha1
kind: GraphModule
metadata:
  id: team
  version: 0.1.0
  description: Private interface annotations
requires:
  engine: '>=0.1.0a8,<0.2'
  modules: {nb_dcim: '>=0.1,<0.2'}
  sources: [nautobot]
exports: {}
files:
  property_extensions: [properties.yaml]
```

Save modules/team/properties.yaml beside it.

```yaml
nic:
  target: nb_dcim::interface
  properties:
    team_nic_id:
      type: string
      description: Private NIC identifier
      required: false
```

Append `- {id: team, path: modules/team/module.yaml}` to the modules list
in project.yaml. This declares a property. Add a dataset and mapping to populate
it, following the example. After authored edits, compile, run your suites and
[resolve a new lock](module-locks.md) before upgrading. Keep project.yaml and
model-lock.yaml together in private version control. Treat the cache and diagrams
as private data. On a new machine, reinstall matching versions, resolve and compare
the proposed lock before replaying. Keep a copy of the original cache for upgrades.

## Upgrade to a later release

From the project directory, retain the old Python environment and create another
with the desired newer pack. These commands target the latest eligible prerelease
on your configured index. Pin specific tested versions for repeatability.

```sh
python -m pip install --upgrade --pre opennv-nautobot-models
graph-engine modules upgrade --plan
graph-engine modules upgrade --apply
graph-engine project check --locked
graph-engine model-docs --model project.yaml --locked --output updated-reference
```

Both modes require project.yaml, model-lock.yaml and the old cache. Supply
`--cache PATH` for a non-default cache. Plan uses temporary storage. Apply
recomputes the proposal against installed packages and updates only selected
Nautobot distribution pins and the lock. No new modules are selected automatically.
Both modes reject stale local files, downgrades, incompatible model identities,
removed nodes, relationships and properties, and changed unrelated packages.
A changed version triggers compilation and declared project-level offline suites.
Run module-specific suites and optional Neo4j tests separately. A matching
version is a no-op. A definition diff cannot establish semantic equivalence of
queries, transformations or data. Inspect source changes and test representative
records before promotion.

Use an exclusive working copy. Replacements are individually atomic. A failed
second replacement triggers rollback, but an interruption can split the pair.
Apply reports a backup under .graph-engine/before-upgrade-*. Restore both files
together and reactivate the old Python environment to roll back. Cache entries
are retained. This operation never modifies Neo4j.
