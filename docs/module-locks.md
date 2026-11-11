# Offline caches and model locks

Resolution is an explicit authoring action; checks and package installation never
resolve or upgrade dependencies. Start from a valid modular project:

```sh
graph-engine modules resolve --project project.yaml
# Inspect model-lock.yaml.proposed, then explicitly accept it:
mv model-lock.yaml.proposed model-lock.yaml
graph-engine project check --project project.yaml --locked
```

The default cache is `.graph-engine/cache` next to the project. Use `--cache PATH`
on both commands to select another cache. `modules resolve --output PATH` selects
a new proposal destination; its parent must exist. Existing outputs, including
symlinks, are never replaced. Without `--output`, the proposal is the project's
declared lockfile plus `.proposed` (default `model-lock.yaml.proposed`). Accepting
or replacing a reviewed lock is a deliberate filesystem/version-control action.
Resolution creates cache files and a proposal only, leaving authored inputs and
accepted locks byte-identical. It can leave verified reusable blobs behind if
proposal publication fails. It does not install packages or contact an index.

The `GraphModelLock` document uses `graphmodel-lock/v1alpha1`. Its strict bundled
schema records the exact resolver/engine version, project manifest SHA-256,
selected module IDs/versions/origins/dependencies, sorted portable path/hash
manifest, per-module manifest digests, composed content digest, and model digest.
Module manifests in the closure retain the format identifiers. A module digest
covers recorded files under its root; nested roots can share recorded content.
Distribution origins contain the normalized distribution name/version and relative
resource locator, never environment installation paths. Original wheel hashes
are not inferred from installed metadata. This is integrity/reproducibility data,
not a signature or proof of package authenticity; review locks as source inputs.

The cache stores deduplicated file bytes at `blobs/<sha256>`, including module
manifests, queries, docs, suites, and fixtures from the validated closure. Entries
are published exclusively from complete temporary files and marked read-only.
An existing entry must verify; resolution never silently repairs it. Cache files
are rehashed during locked reads, so read-only permissions are not trusted as an
integrity boundary. Use caller-owned cache/output directories; symlinks and
reparse points in their paths are rejected. Concurrent hostile replacement of
cache/output ancestors is unsupported. Concurrent blob publication uses an
exclusive winner; each loser verifies the existing content.

Locked validation requires the exact engine version recorded in the lock and an
unchanged project manifest. It verifies every authored local/project file against
the lock, then recomposes exclusively from verified cached bytes. Installed packs
may be upgraded or removed: their cached closure is used without distribution
discovery, code imports, or fallback. All recorded files must be present, hash
correctly, and match the recomposed closure, module selection, and digests. Missing
local files, missing/corrupt blobs, stale metadata, and unknown lock fields fail
with structured diagnostics. A locked check writes nothing.

To restore a cache, copy its verified `blobs` directory from a trusted backup.
If original sources/packs remain available, resolve to a **new** proposal using
the original engine, and compare that proposal with the accepted lock before
using the regenerated cache. A missing cache never triggers an automatic fetch.
For an engine upgrade, explicitly resolve and review a new proposal with the new
engine. Cross-engine lock compatibility, archive import/export, dependency-update
selection and semantic diffs, cache pruning, and release bundles remain planned.

Existing loader budgets apply: 256 files, 16 MiB aggregate, 1 MiB per file, and
bounded structured parsing; the lock itself is also bounded to 1 MiB. Hashes bind
exact bytes, so even whitespace changes to authored inputs require a new proposal.
Outputs continue to report `release_ready: false`: locked composition does not
execute fixtures, GraphQL, transformations, or Neo4j operations.

Python entry points are `resolve_modules(project, cache, output=None)` and
`check_locked(project, cache, lockfile=None)` in `graph_engine.module_lock`.
The optional lockfile argument is project-relative, as is CLI `--lockfile`.
Both raise `ProjectError` on validation/storage errors; successful locked checks
return the same `Project` interface as draft checks, with `locked=True`.
