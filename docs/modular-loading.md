# Modular YAML loading and validation

The first core-engine increment loads an explicitly selected set of modules and
checks their composition offline. It does not execute GraphQL, transform source
rows, write to Neo4j, or change authored files. The desktop remains the separate
synthetic prototype; this increment is available through the CLI and Python API.

## Run a check

From an installed environment, run:

```sh
graph-engine project check --project /path/to/network-models/project.yaml
```

For the source checkout, use the bundled two-module example:

```sh
.venv/bin/graph-engine project check --project src/graph_engine/resources/demo/modular/project.yaml
```

The example composes `core_inventory` and `acme_mac`. The core owns Device and
Interface; the custom module owns MACAddress and HAS_MAC, and adds the optional
`acme_mac_inventory_id` property to an exported interface. All source content is
synthetic. The custom GraphQL query illustrates a possible custom API shape;
compatibility with an actual Nautobot instance has not been established.

The JSON result includes the engine version, project metadata, selected module
versions/origins, definition counts, file hashes, a content digest, and a model
digest. Draft checks report `locked: false`; locked checks report `locked: true`
only after full lock/cache verification. Both report `release_ready: false` and
checks not performed. Success exits 0; invalid composition or lock checks exit 1. Errors identify a file, JSON pointer, and the nearest known
line/column; malformed-input errors may point to the document root. The loader
stops on the first error so it never reports a partially loaded project as valid.

`graph-engine validate file.yaml` remains a structural check of one document. It
now recognizes GraphProject and GraphModule, but does not load their fragments.
Use `project check` when checking relationships between files and modules.

## Explicit module selection

A project uses `apiVersion: graphmodel-project/v1alpha1` and `kind: GraphProject`.
Its `modules` list selects each stable module ID once. All dependencies, including
transitive dependencies, must also appear in this list; a dependency is a
constraint on that explicit selection, not permission to install another pack.

```yaml
modules:
  - id: core_inventory
    path: modules/core_inventory/module.yaml
  - id: acme_mac
    path: modules/acme_mac/module.yaml
```

An alternative entry selects an already installed data-pack distribution:

```yaml
modules:
  - id: core_inventory
    distribution: example-model-pack
    version: ">=1.2,<2"
    resource: example_model_pack/packs/core_inventory/module.yaml
```

That name is illustrative, not a package to install. The entry's `version`
constrains the installed **distribution** version. A module's own
`metadata.version` is checked against other modules' `requires.modules` ranges;
the two versions need not be equal. Metadata and resources are read without
importing the pack's Python modules or loading entry points. Only unpacked
filesystem distributions with a file manifest are supported. Every referenced
resource must be listed by that selected distribution. No pip/index operation
or remote fetch occurs. File membership and current hashes do not authenticate
a wheel or establish its original artifact hash.

Versions and ranges use PEP 440. Arbitrary `===` equality and empty ranges are
rejected. Prereleases must be explicitly allowed by a range that names a
prerelease; the engine example uses `>=0.1.0a0,<0.2`. This explicit policy avoids
changes in dependency-library default prerelease handling.

## Owned fragments and references

Modules use `graphmodel-module/v1alpha1` / `GraphModule`. Required fields are
`metadata`, `requires`, `exports`, and `files`. `requires` explicitly declares
`engine`, `modules` (possibly `{}`), and `sources` (possibly `[]`). File sections
are `datasets`, `nodes`, `relationships`, `mappings`, `views`, and optional
`property_extensions`. Each listed file contains definitions keyed by local ID,
without a repeated outer section wrapper. Unknown fields and duplicate keys fail.

Module IDs and local definition IDs use lowercase letters, digits, and
underscores, starting with a letter. Qualified references use
`module_id::local_id`. Local IDs resolve within their declaring module. External
references require a direct declared dependency and an exported definition.
Exports may list datasets, nodes, relationships, mappings, or views. A dependency
does not automatically export all its definitions or grant access to its own
dependencies. Duplicate module selections, duplicate definitions, missing
dependencies, incompatible versions, and dependency cycles fail.

The loader qualifies only typed reference fields: relationship endpoints,
mapping dataset/type references, explicit reference endpoints, and view members.
It preserves literal values, query text, expressions, and authored documentation.
Definition ownership, identity namespaces, and reserved `_ngm_` conventions remain
unchanged. This does not migrate a deployed flat graph to qualified modular IDs.

An owner can expose an exported node through
`extension_points.node_properties`. Extensions can add only optional properties
prefixed with the extending module ID and `_`. Existing properties, identity,
labels, and relationship contracts cannot be overridden. Each property retains
one owning module; at most one mapping writes a given definition/property.
An external node emission must be an authorized augmentation of owned extension
properties. A later runtime must find that upstream entity; the validated draft
does not authorize creation of incomplete placeholders. Other external entities
are referenced through endpoints, not emitted by another module.

Static checks also cover identity-expression field sets, declared source aliases,
expansion aliases and expression roots, local endpoint aliases, endpoint types,
required-property policies, derived-writer refusal, cardinality bound ordering,
and complete bounded view selections. Source field types, transform chains,
required values after row aggregation, and actual graph cardinalities are later
compiler/runtime checks.

## File closure and limits

Every path is explicit, case-sensitive, and relative to its declaring project or
module root. Parent traversal, absolute/URL paths, Windows drive/backslash paths,
glob syntax, symlinks, reparse points, and nonregular files are rejected. The
initial implementation deliberately rejects internal symlinks as well as escapes.
POSIX reads use no-follow directory handles. Other platforms verify path types
and the opened file identity; authors must not concurrently replace project files
during a check. A draft read is not an atomic filesystem snapshot.

Queries, authored docs, suites, dataset manifests, expected graphs, captured source
schemas, and nested fixture/query-result files enter the recorded closure when
explicitly referenced. Suite/dataset/expected-graph structures are checked.
Fixture file hashes and declared hashes for referenced captured-schema files are
verified. Suite references currently use the existing flat test contracts:
qualified expected-graph/assertion references and offline suite execution are
now supported by the [offline fixture runner](offline-tests.md). Composition
checking itself continues to check structure/file closure only. A suite's `model` pointer is read for containment/existence;
it does not select another model. Tests and Cypher are never executed here.

Each file is limited to 1 MiB. Structured documents retain the existing limits of
64 nesting levels, 512 sequence items, 1,024 mapping entries, and 20,000 parser
events. Projects allow at most 64 modules, 256 unique files, 16 MiB of file data,
100,000 structured document nodes, and 4,096 definitions. These are conservative
authoring limits, not limits on a future loaded graph's entity count.

Each file is read once per check. The content digest covers the selected origins,
module versions/dependencies, and actual file bytes. The model digest covers the
canonical qualified definition maps, property owners, sources, and sync policy;
it is not a database entity-key algorithm or release identity. Module/file
enumeration and installation directory changes do not alter the composed model.
Editing authored text can alter the content digest without altering the model.

## Locks and public API

A declared `lockfile` path is syntax-checked but neither read nor modified by an
unlocked check. Explicit resolution, proposed lock generation, and cached locked
validation are described in the [cache and lock guide](module-locks.md). Artifact
import, cross-engine upgrade replay, and release bundles remain future increments. Installing/upgrading the engine
does not resolve modules or rewrite projects, fixtures, expected results, or locks.

```python
from pathlib import Path
from graph_engine.project import load_project
from graph_engine.project_files import ProjectError

try:
    result = load_project(Path("network-models/project.yaml"))
except ProjectError as error:
    print(error.diagnostic)
else:
    print(result.report())
    interface = result.model["nodes"]["core_inventory::interface"]
    print(result.source_map["nodes/core_inventory::interface"])
```

The returned composition and definition source map support later compiler and UI
work. They are pre-alpha Python interfaces, not a frozen executable IR format.
