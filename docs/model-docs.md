# Model diagrams and references

```sh
graph-engine model-docs --model project.yaml --output generated-model-docs
graph-engine model-docs --model project.yaml --view acme_mac::addresses --output address-docs
```

Open index.html for diagrams and reference.html for the complete catalog. Node,
relationship, dataset, mapping, view, property, identity, ownership and synchronization
contracts come from the same compiler as preview/tests. Unpopulated types are marked.
Dataset entries include frozen GraphQL text and its byte fingerprint.
Source links open escaped original definition YAML with line anchors and pointers.
Every property has its own source link, including separately authored extensions.
Model configuration and mapping literals are included; outputs are private.
Raw captures, expected graphs, runtime bindings and arbitrary files are not copied.

Every diagram has native Python SVG and inert Mermaid text. No Graphviz, JavaScript,
browser, web server or Qt is required. Open linked SVG opens the SVG itself, where
node/edge hyperlinks navigate to references; thumbnails are static. Mermaid labels
are safely bounded and IDs are hashed. Configured views preserve membership, LR/TB
orientation and semantic direction. Filtering diagrams never filters the catalog.
By default all views and a bounded overview are generated; size/density-limited overviews are
reported. SCC/layer ordering handles cycles. The basic deterministic curve layout
is not a collision-free optimizer; use focused views for crowded domains. Full
identifiers remain in tooltips/reference pages when visual labels are abbreviated.

The output directory must be new and its parent must exist. Existing destinations,
including symlinks, are never replaced. Rendering finishes before publication.
Caller-owned parents are resolved as trusted anchors; hostile concurrent ancestor
replacement is unsupported. I/O failure can leave an explicit incomplete directory;
use a new destination. The manifest is written last. Authored sources/locks are
never changed. --locked/--cache/--lockfile use exact cached compilation; flat models
remain draft-only. Invalid views, XML text or source provenance fail before writes.

Limits are 200 node types/500 relationship types per diagram, eight relationships
per unordered endpoint pair, 64 configured views, 4,096 catalog definitions,
10,000 lines per source view, 1,024 files and 16 MiB aggregate output. All HTML/XML
text is escaped. Source assets are immutable snapshots. catalog.json and the
output hash manifest record the semantic digest separately from documentation
hashes: source formatting/line changes may affect documentation without changing
model semantics. These are documentation artifacts, not recompilable model release
bundles, live instance graphs or release-ready evidence.

Python APIs are model_doc_files(compiled, view=None) and
generate_model_docs(compiled, output, view=None). They raise ProjectError on errors.
Versioned site assembly, narrative publication, evidence summaries and private CI
previews are the next increment; no public hosting is performed here.
