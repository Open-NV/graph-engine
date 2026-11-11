"""Synthetic UX data and a deliberately limited core-fixture evaluator.

No network clients, GUI dependencies, or production execution code live here.
"""

import json
from collections import deque
from importlib.resources import files

CORE = files("graph_engine.resources").joinpath("demo", "core")

PROFILES = {
    "dev": {
        "label": "Development",
        "uri": "bolt://localhost:7687",
        "database": "neo4j",
        "username": "graph_reader",
        "secret_env": "NEO4J_DEV_PASSWORD",
        "scope": "development-infrastructure",
    },
    "uat": {
        "label": "UAT",
        "uri": "neo4j+s://uat.example.invalid:7687",
        "database": "neo4j",
        "username": "graph_reader",
        "secret_env": "NEO4J_UAT_PASSWORD",
        "scope": "uat-infrastructure",
    },
    "prod": {
        "label": "Production",
        "uri": "neo4j+s://prod.example.invalid:7687",
        "database": "neo4j",
        "username": "graph_reader",
        "secret_env": "NEO4J_PROD_PASSWORD",
        "scope": "production-infrastructure",
    },
}

NODES = {
    "application": {
        "label": "Application",
        "domain": "Applications",
        "description": "Business application identity, independent of its deployed instances.",
        "identity": "source record · applications.application",
        "properties": {"name": "string", "csi_id": "string"},
        "source": "applications.graphql → application_rows",
    },
    "deployment": {
        "label": "ApplicationDeployment",
        "domain": "Applications",
        "description": "An application deployed into a particular environment and location.",
        "identity": "source record · applications.deployment",
        "properties": {"name": "string", "environment": "string"},
        "source": "deployments.graphql → deployment_rows",
    },
    "server": {
        "label": "Server",
        "domain": "Physical",
        "description": "A compute host. Address reuse must never merge two server identities.",
        "identity": "source record · dcim.device",
        "properties": {"name": "string", "role": "string"},
        "source": "servers.graphql → server_rows",
    },
    "interface": {
        "label": "Interface",
        "domain": "Physical",
        "description": "A network interface owned by one device. Can have multiple address assignments.",
        "identity": "source record · dcim.interface",
        "properties": {"name": "string", "enabled": "boolean"},
        "source": "interfaces.graphql → interface_rows",
    },
    "mac": {
        "label": "MACAddress",
        "domain": "Addressing",
        "description": "A normalized address value. Shared or virtual MACs can appear on several interfaces.",
        "identity": "composite · normalized address",
        "properties": {"address": "string"},
        "source": "interfaces.graphql → interface_mac",
    },
    "ip": {
        "label": "IPAddress",
        "domain": "Addressing",
        "description": "An IP address within an explicit namespace. Equal address text does not imply equal identity.",
        "identity": "composite · namespace + address",
        "properties": {"address": "string", "namespace": "string"},
        "source": "ip_addresses.graphql → address_rows",
    },
    "virtual_service": {
        "label": "VirtualService",
        "domain": "Load balancing",
        "description": "A frontend listener with its own configuration identity, protocol, and port.",
        "identity": "source record · load_balancing.virtual_service",
        "properties": {"name": "string", "port": "integer"},
        "source": "virtual_services.graphql → listener_rows",
    },
    "pool": {
        "label": "Pool",
        "domain": "Load balancing",
        "description": "A configured collection of backend members for a virtual service.",
        "identity": "source record · load_balancing.pool",
        "properties": {"name": "string", "method": "string"},
        "source": "pools.graphql → pool_rows",
    },
    "pool_member": {
        "label": "PoolMember",
        "domain": "Load balancing",
        "description": "An endpoint's membership in a specific pool. Weight and health belong to this association.",
        "identity": "source record · load_balancing.pool_member",
        "properties": {"name": "string", "weight": "integer"},
        "source": "pool_members.graphql → member_rows",
    },
    "endpoint": {
        "label": "ServiceEndpoint",
        "domain": "Load balancing",
        "description": "A backend service identified by network context, IP, port, and protocol.",
        "identity": "composite · namespace + IP + port + protocol",
        "properties": {"name": "string", "port": "integer", "protocol": "string"},
        "source": "endpoints.graphql → endpoint_rows",
    },
}
EDGES = [
    ("deployment", "application", "INSTANCE_OF"),
    ("deployment", "server", "RUNS_ON"),
    ("server", "interface", "HAS_INTERFACE"),
    ("interface", "mac", "HAS_MAC"),
    ("interface", "ip", "HAS_IP"),
    ("deployment", "endpoint", "USES_ENDPOINT"),
    ("virtual_service", "pool", "ROUTES_TO"),
    ("pool", "pool_member", "HAS_MEMBER"),
    ("pool_member", "endpoint", "TARGETS"),
    ("endpoint", "server", "SERVED_BY"),
    ("endpoint", "ip", "AT_IP"),
]
VIEWS = {
    "Application path": ["application", "deployment", "server", "interface", "mac", "ip"],
    "Network identity": ["server", "interface", "mac", "ip"],
    "Load balancing": ["virtual_service", "pool", "pool_member", "endpoint", "server", "ip"],
    "All types": list(NODES),
}
RECORDS = {
    "application": {"name": "Payments", "csi_id": "CSI-1042"},
    "deployment": {"name": "payments-east", "environment": "demo"},
    "server": {"name": "srv-app-01", "role": "application"},
    "interface": {"name": "eth0", "enabled": True},
    "mac": {"address": "52:54:00:12:34:56"},
    "ip": {"address": "10.42.8.21", "namespace": "demo-blue"},
    "virtual_service": {"name": "payments-https", "port": 443},
    "pool": {"name": "payments-pool", "method": "round-robin"},
    "pool_member": {"name": "payments-member-01", "weight": 1},
    "endpoint": {"name": "10.42.8.21:8443", "port": 8443, "protocol": "tcp"},
}


def neighborhood(start, hops=4, limit=30):
    """Bounded undirected traversal of the synthetic example only."""
    queue = deque([(start, 0)])
    visited = []
    while queue and len(visited) < limit:
        node, depth = queue.popleft()
        if node in visited:
            continue
        visited.append(node)
        if depth < hops:
            for a, b, _ in EDGES:
                if a == node:
                    queue.append((b, depth + 1))
                elif b == node:
                    queue.append((a, depth + 1))
    return visited


def query_preview(kind, value, hops, limit, scope):
    safe = {
        "application": ("Application", "csi_id"),
        "server": ("Server", "name"),
        "ip": ("IPAddress", "address"),
        "mac": ("MACAddress", "address"),
    }
    label, prop = safe[kind]
    # Labels/properties are allowlisted; values remain parameters.
    query = f"MATCH (start:{label} {{{prop}: $value}})\nMATCH p=(start)-[*0..{max(1, min(int(hops), 6))}]-(n)\nWHERE all(v IN nodes(p) WHERE v._ngm_scope = $scope)\nWITH DISTINCT n LIMIT $node_limit\nRETURN n"
    return (
        query
        + "\n\nParameters: "
        + json.dumps({"value": value, "scope": scope, "node_limit": int(limit)}, indent=2)
        + "\n\nNode-selection preview only; a later bounded edge read would join selected nodes.\nNo query is sent by this prototype."
    )


def run_fixture_checks():
    """Evaluate only the documented two-type example, not the proposed DSL."""

    def canon(values):
        return sorted(json.dumps(value, sort_keys=True) for value in values)

    expected = json.loads((CORE / "fixtures/expected.json").read_text())
    cases = [
        ("core_graph", "Core inventory", CORE / "fixtures/interfaces.json", False),
        (
            "duplicate_row",
            "Repeated interface row",
            CORE / "tests/datasets/duplicate-row/interfaces.json",
            False,
        ),
        (
            "missing_device",
            "Missing device identity",
            CORE / "tests/datasets/missing-device/interfaces.json",
            True,
        ),
    ]
    results = []
    for case_id, title, path, expects_error in cases:
        raw = json.loads(path.read_text())
        nodes, edges, diagnostics = {}, {}, []
        for row in raw["data"]["interfaces"]:
            if not row.get("device") or not row["device"].get("id"):
                diagnostics.append("IDENTITY_MISSING")
                continue
            a, b = row["device"]["id"], row["id"]
            nodes[("device", a)] = {
                "definition": "device",
                "source_id": a,
                "properties": {"name": row["device"]["name"]},
            }
            nodes[("interface", b)] = {
                "definition": "interface",
                "source_id": b,
                "properties": {"name": row["name"]},
            }
            edges[(a, b)] = {
                "definition": "has_interface",
                "from_definition": "device",
                "from_source_id": a,
                "to_definition": "interface",
                "to_source_id": b,
                "properties": {},
            }
        actual = {"nodes": list(nodes.values()), "relationships": list(edges.values())}
        passed = (
            diagnostics == ["IDENTITY_MISSING"]
            if expects_error
            else not diagnostics
            and canon(actual["nodes"]) == canon(expected["nodes"])
            and canon(actual["relationships"]) == canon(expected["relationships"])
        )
        results.append(
            {
                "id": case_id,
                "title": title,
                "status": "Passed" if passed else "Failed",
                "path": str(path),
                "input": raw,
                "expected": {"diagnostic": "IDENTITY_MISSING"} if expects_error else expected,
                "actual": {"diagnostics": diagnostics} if expects_error else actual,
                "summary": "Expected identity error matched"
                if expects_error and passed
                else f"{len(nodes)} nodes · {len(edges)} relationships",
            }
        )
    return results
