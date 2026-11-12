# ADR 0005 Offline graph outcome validation

Status: accepted for the offline suite runner.

Execute explicit GraphTestSuite selections through the shared immutable compiler
and preview engine. Independently authored ExpectedGraph records determine
business outcomes; never replace baselines with actual results. Typed selectors
use the documented identity functions without applying mapping transforms to the
expectations. Extend only typed test references to qualified module IDs.

Separate harness failures from domain expectations. Validate input fingerprints,
context, expected records and assertion selectors before transformation. Only
PreviewError can satisfy a response/transform diagnostic case. Unsupported profiles,
invalid artifacts and unexpected runner exceptions must fail as harness errors.

Compare exact graphs by default, retaining multiplicity and all business properties.
Subgraph mode reports ignored portions. Negative path/edge checks require present
selector endpoints. Bound rows, input bytes, comparison cells, typed traversal and
reports across the suite, in addition to per-preview limits. Offline success is not
writer idempotence, retained-database conformance or release-ready evidence.
