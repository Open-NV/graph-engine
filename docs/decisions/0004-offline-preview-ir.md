# ADR 0004 Offline preview IR and deterministic graph intents

Status: accepted for compiler/preview implementation.

Use one immutable typed preview IR for flat and modular models. Adapt flat models
in memory through the existing static validator, qualifying definitions as `model`;
do not write temporary module sources. Retain original source pointers. Frozen
dataclasses and canonical JSON prevent mutation of compiled instructions/assets.

Evaluate a bounded expression DSL and produce normalized graph intents with
independent lineage. Keys follow architecture identity contracts; relationship
keys use the versioned ngm-rel-v1 array with qualified definition IDs. Compare
repeated property values after normalization; preserve missing/null/remove intent.
Resolve references and extensions only after staging all inputs. Validate the
emitted projection without implying retained database coverage or release safety.

Stored input loading is a harness boundary, distinct from transformation failures.
The next suite runner must not allow corrupt fixtures or unsupported assertions
to satisfy expected domain diagnostics. Tests may not regenerate their baselines.
No live adapters, writer, generic executable plugins or new dependencies are added.
