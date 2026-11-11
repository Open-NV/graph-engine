# ADR 0001 Project foundation

Status: accepted for the initial private scaffold.

The system is named **Graph Engine** and is owned by the OpenNV organization in
`Open-NV/graph-engine`. Use Apache 2.0, matching the inspected OpenNV Contracts
repository. Public release is a separate maintainer decision.

The application has a Python core, an explicit optional native Qt Widgets UI,
and a headless production mode. Model packs and organization workspaces remain
separate from the installed engine. Package resources are read-only inputs;
exports require an explicit user-selected destination.

Use `opennv-graph-engine` for the proposed distribution, `graph_engine` for the
Python import, and `graph-engine` for the CLI. Keep existing `graphmodel/...`
format identifiers, `ngm-node-v1` identity prefixes, and reserved `_ngm_` fields
unchanged. Branding alone must not change graph keys or invalidate examples.

Three provider-neutral role files define the primary writer, project steward,
and technical reviewer. Only the human maintainer owns merge and release
decisions. No reviewer account, external service, API key, or automatic AI review
runner is installed by adding these files.

The scaffold retains the native offline prototype and design while implementing
only small verifiable foundations. Structural checks explicitly report their
scope. Live extraction, graph writes, modular composition, and publishing remain
separate work items.
