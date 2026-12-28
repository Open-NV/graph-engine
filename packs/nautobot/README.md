# OpenNV Nautobot models

Offline reference model for Nautobot 3.0.11. Python 3.11 or newer.
Installing this data package also installs the Graph Engine CLI. Use your usual pip index.

```sh
python -m pip install "opennv-nautobot-models==0.1.0a1"
graph-engine init --pack nautobot --output my-graph
graph-engine project check --project my-graph/project.yaml --locked
graph-engine model-docs --model my-graph/project.yaml --locked --output my-reference
```

Open my-reference/index.html locally. For synthetic service data, run separately:

```sh
graph-engine init --pack nautobot --example --output sandbox
graph-engine test --model sandbox/project.yaml --suite tests/suite.yaml --locked
```

The standard model defines 103 nodes, 346 mapped relationships and seven
diagram-only cable paths. Its 103 GraphQL operations cover DCIM, circuits,
cloud, IPAM, load balancers, tenancy, virtualization, VPN, wireless and shared
role, status and tag data. Of 160 Nautobot-owned registered classes, six need
selective adapters and 51 are out of scope. The models, fields and graphql CSV
tables in the wheel record coverage and omissions. These files and the reviewed
YAML and queries are the source for this release. Review the tables and update
affected queries, paths and tests together when changing supported schemas.

The optional example adds six synthetic types and nine links for applications,
deployments, Wide IPs, configured MACs and observed neighbors. Its fictional
queries illustrate private extensions. It checks 22 nodes, 24 relationships
and four paths, including a negative test for overlapping addresses.
Live synchronization, production Neo4j writes and automatic app discovery
are outside this alpha. Keep your custom modules in a private workspace.

See the [upgrade and extension guide](https://github.com/Open-NV/graph-engine/blob/main/docs/nautobot-pack.md).
