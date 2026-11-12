# ADR 0006 Compiler-driven diagrams and reference output

Status: accepted for the diagram/reference increment.

Generate a complete linked catalog from immutable compiler IR. Configured views
filter presentation only. Use native Python SVG with deterministic SCC/layer layout;
Mermaid is an inert text export. Hashed IDs remain independent of abbreviated labels.

Render definition YAML as escaped source views. Exclude raw captures, bindings and
arbitrary package members. Keep artifacts private and distinguish schema types from
instance graphs. No new dependency or web/JS runtime is introduced.

Bound and validate output before claiming a new directory. Never replace existing
destinations. Write the manifest last; I/O failure leaves an explicit incomplete
artifact without deleting unknown authored content. Caller-owned output parents are
trusted anchors; hostile concurrent replacement is unsupported. Versioned publication
is a separate step, and documentation does not establish release safety.
