# Versioned model sites and private previews

From an activated source-checkout environment ([setup](https://github.com/Open-NV/graph-engine#development)),
install the documentation extra, then build into a dedicated existing parent:

```sh
python -m pip install -e '.[docs]'
mkdir -p .graph-engine/model-sites
graph-engine docs build --model project.yaml --suite tests/suite.yaml --output .graph-engine/model-sites --version 0.1.0
graph-engine docs verify .graph-engine/model-sites/0.1.0
```

Open the version's index.html locally or use your own authorized static hosting.
The engine starts no server and enables no public site. Version labels are 1–64
letters/digits/dots/underscores/hyphens, starting with a letter/digit. Each label
creates a new directory; existing versions are never replaced or pruned. Older
self-contained pages remain available alongside new versions. Keep them under
source-independent ignored output storage. No application install/upgrade rewrites
them. Publication parents are caller-owned trusted anchors; concurrent hostile
replacement is unsupported. Incomplete I/O outputs fail and require a new label.

The site includes the diagrams/reference/catalog/source views, declared Markdown
or text narratives, build metadata, an offline test summary and a hash receipt.
Only explicit documentation.include files from project/module manifests are used;
there is no file discovery or remote include. Markdown uses the docs extra's Python
renderer with a small sanitized HTML vocabulary. Scripts, images and unsupported
raw markup are displayed as text rather than activated. Authored inline styles and
event attributes are discarded. Code fences/tables/headings and local source links
are supported. Links to declared narrative/source files are rewritten; generated
files may be named directly (for example reference.html). Local fragments must
exist. Only credential-free HTTP(S) external hyperlinks are allowed and counted;
they are never fetched. Embedded remote resources are forbidden.

Markdown rendering has conservative preflight budgets: 10,000 lines, 10,000
characters per expanded line, 256 leading spaces and 64 leading quote levels.
For each nonblank block, its line count times its largest pipe-delimited column
count contributes to a 10,000-cell budget across the narrative. This includes code
examples and literal pipes. Use inline links; reference definitions (the literal
sequence `]:`, including in examples) are unsupported to prevent link expansion.
Heading anchors are generated, but `[TOC]` expansion is disabled. Each rendered
narrative is capped at 2 MiB and narratives share the overall output budget.

Builds require a passing explicitly selected offline suite. --module selects the
suite's declaring root; --view selects diagram presentation only. --locked/--cache/
--lockfile retain exact project cache rules. Documentation and tests must have the
same semantic **and source-content** digests; concurrent input drift fails before
publication. An external draft suite's own consumed files remain hash-bound in the
evidence summary. Neo4j cases/profiles remain explicitly unexecuted and all metadata
retains release_ready=false. Passing diagnostic-only cases are labeled as such;
they do not imply graph or database coverage.

evidence.json contains statuses, graph digests/counts, assertion totals, requested/
unexecuted profiles, input-file hashes and a digest of the full in-memory test report.
It excludes raw rows, raw diagnostics and sensitive difference payloads. Build errors
publish no valid site. Authored model configuration, literals, queries and narratives
are intentionally visible; these artifacts are **private**, not redacted public
exports. Declared project audience is recorded separately from effective private
audience. Runtime bindings/captures are not copied automatically.

manifest.json hashes every generated file except itself and is written last.
docs verify rejects missing/changed/unlisted files, links/reparse points, active
markup, broken internal links/fragments and inconsistent version/digest/evidence
metadata. It is read-only and offline. Hash receipts establish internal integrity,
not publisher authenticity or proof that an untrusted author actually ran tests.
Only trust artifacts from an authorized build. Verification uses the generating
engine/theme contract; archive the recorded tool versions for reproducible checks.
Only generated entry pages, hashed source/narrative HTML, overview/hashed-view
SVG and Mermaid exports, and the four named JSON metadata files are accepted.
Other paths/extensions are rejected, including uppercase variants. Every JSON
file must parse as a bounded JSON object; Mermaid accepts only the generator's
static flowchart statements and local reference links, without directives or HTML.
HTML requires a balanced generated document shell, the canonical metadata/CSP and
one exact generated theme. Duplicate attributes and self-closing non-void elements
are rejected to avoid differences between Python and browser parsing.

Limits include the existing model-doc/preview/suite budgets, 16 MiB total site,
1,024 files, 1 MiB for each JSON metadata document and 2,048 filesystem entries
during verification. Tool versions are recorded. The same model/assets/engine/tools,
site version and suite produce byte-identical output; timestamps, checkout paths
and output-directory names are excluded from artifact metadata.

Before publication, builds apply the same complete receipt, metadata, hash and
markup checks as verification. Metadata also follows the bounded document reader:
64 nesting levels, 512 sequence items, 1,024 mapping entries and 20,000 parser
events per document. A model that exceeds the aggregate catalog budget fails
before creating a version directory; select smaller independently versioned models.

CI's required Model docs preview job runs the optional-doc tests, builds/verifies
the bundled synthetic inventory/MAC site and uploads an artifact named with commit,
run and attempt. The manual candidate workflow includes a versioned synthetic site
under site/model-sites. Both require a private repository before running, use read-only
repository permissions and pinned actions, and have no Pages, public release or PyPI
publication job. They publish no production inputs or raw test reports. Preview and
candidate artifacts have **14-day retention**, so download/archive versions you need
longer. Local version directories are never automatically expired. Permanent release
hosting, public export review and version-index promotion remain future work.

Python APIs: build_site(model_path, output_parent, version, suite, ...) and
verify_site(version_directory). Errors are ProjectError diagnostics; CLI exits 1 on
invalid builds/verifications. Core diagram generation and site verification require
no Markdown dependency; Markdown narrative builds require [docs].
