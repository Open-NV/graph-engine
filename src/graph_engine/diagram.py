"""Deterministic layered schema diagrams; no browser, Graphviz, or JavaScript runtime."""

import re
import textwrap
from collections import Counter, defaultdict

from .doc_output import anchor, error, text

WIDTH, HEIGHT = 300, 108


def layers(nodes, edges):
    """Condense strongly connected components, then rank the resulting DAG."""
    adjacency = {name: [] for name in nodes}
    for edge in edges:
        adjacency[edge["from"]].append(edge["to"])
    indices, low, stack, active, components = {}, {}, [], set(), []

    def visit(node):
        indices[node] = low[node] = len(indices)
        stack.append(node)
        active.add(node)
        for target in sorted(set(adjacency[node])):
            if target not in indices:
                visit(target)
                low[node] = min(low[node], low[target])
            elif target in active:
                low[node] = min(low[node], indices[target])
        if low[node] == indices[node]:
            component = []
            while True:
                value = stack.pop()
                active.remove(value)
                component.append(value)
                if value == node:
                    break
            components.append(sorted(component))

    for node in sorted(nodes):
        if node not in indices:
            visit(node)
    owners = {node: min(component) for component in components for node in component}
    ranks = {min(component): 0 for component in components}
    links, indegrees = defaultdict(set), defaultdict(int)
    for edge in edges:
        start, end = owners[edge["from"]], owners[edge["to"]]
        if start != end and end not in links[start]:
            links[start].add(end)
            indegrees[end] += 1
    ready = sorted(name for name in ranks if not indegrees[name])
    while ready:
        start = ready.pop(0)
        for end in sorted(links[start]):
            ranks[end] = max(ranks[end], ranks[start] + 1)
            indegrees[end] -= 1
            if not indegrees[end]:
                ready.append(end)
                ready.sort()
    rows = defaultdict(list)
    for node in sorted(nodes):
        rows[ranks[owners[node]]].append(node)
    return rows


def label(value, width=36, lines=2):
    result = textwrap.wrap(
        str(value), width=width, break_long_words=True, break_on_hyphens=False
    ) or [""]
    if len(result) > lines:
        result = result[:lines]
        result[-1] = result[-1][: width - 3] + "..."
    return result


def render_diagram(model, node_ids, edge_ids, direction="LR", title="Model overview"):
    nodes = {name: model["nodes"][name] for name in sorted(node_ids)}
    edges = [{"id": name, **model["relationships"][name]} for name in sorted(edge_ids)]
    if len(nodes) > 200 or len(edges) > 500:
        error(
            "DIAGRAM_LIMIT",
            "Diagram exceeds 200 node types or 500 relationship types; select a smaller view",
        )
    if any(edge[side] not in nodes for edge in edges for side in ("from", "to")):
        error("DIAGRAM_ENDPOINT", "Every displayed relationship must include both endpoint types")
    pairs = Counter(tuple(sorted((edge["from"], edge["to"]))) for edge in edges)
    maximum_lane = max(pairs.values(), default=1) - 1
    if maximum_lane >= 8:
        error("DIAGRAM_DENSITY", "Select views with at most eight relationships per endpoint pair")
    ranked = layers(nodes, edges)
    ranks = {node: rank for rank, names in ranked.items() for node in names}
    intra_counts = Counter(
        ranks[edge["from"]]
        for edge in edges
        if edge["from"] != edge["to"] and ranks[edge["from"]] == ranks[edge["to"]]
    )
    extra = max(intra_counts.values(), default=0) * 30
    positions = {}
    for rank, names in sorted(ranked.items()):
        for row, name in enumerate(names):
            positions[name] = (
                (
                    60 + rank * (490 + extra),
                    110 + maximum_lane * 24 + row * (195 + maximum_lane * 40),
                )
                if direction == "LR"
                else (
                    60 + row * (490 + maximum_lane * 40),
                    110 + maximum_lane * 24 + rank * (240 + extra + maximum_lane * 30),
                )
            )
    max_x = (
        max((x + WIDTH for x, _ in positions.values()), default=440)
        + 220
        + maximum_lane * 110
        + extra
    )
    max_y = (
        max((y + HEIGHT for _, y in positions.values()), default=150)
        + 120
        + maximum_lane * 30
        + extra
    )
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {max_x} {max_y}" role="img" aria-labelledby="diagram-title diagram-description">',
        f'<title id="diagram-title">{text(title)}</title>',
        '<desc id="diagram-description">Declared node types and directed relationships. Full labels, properties and source locations are in the linked reference.</desc>',
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#536c7f"/></marker></defs>',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="40" y="42" font-family="monospace" font-size="20" fill="#182b3a">{text(label(title, 70, 1)[0])}</text>',
    ]
    pair_counts = defaultdict(int)
    intra_lanes = defaultdict(int)
    for edge in edges:
        start, end = positions[edge["from"]], positions[edge["to"]]
        pair = tuple(sorted((edge["from"], edge["to"])))
        lane = pair_counts[pair]
        pair_counts[pair] += 1
        if start == end:
            x, y = start
            bend = x + WIDTH + 100 + lane * 30
            path = f"M {x + WIDTH} {y + 30} C {bend} {y - 60 - lane * 20} {bend} {y + HEIGHT + 60 + lane * 20} {x + WIDTH} {y + HEIGHT - 25}"
            tx, ty = x + WIDTH + 18, y + HEIGHT // 2 - lane * 20
        elif direction == "LR" and start[0] != end[0]:
            sx, sy, ex, ey = start[0] + WIDTH, start[1] + HEIGHT // 2, end[0], end[1] + HEIGHT // 2
            middle = (sx + ex) // 2
            path = f"M {sx} {sy} C {middle} {sy - lane * 18} {middle} {ey - lane * 18} {ex} {ey}"
            tx, ty = middle - 65, (sy + ey) // 2 - 12 - lane * 20
        elif direction == "TB" and start[1] != end[1]:
            sx, sy, ex, ey = start[0] + WIDTH // 2, start[1] + HEIGHT, end[0] + WIDTH // 2, end[1]
            middle = (sy + ey) // 2
            path = f"M {sx} {sy} C {sx + lane * 20} {middle} {ex + lane * 20} {middle} {ex} {ey}"
            tx, ty = (sx + ex) // 2 + 12 + lane * 20, middle
        elif direction == "TB":
            lane = intra_lanes[start[1]]
            intra_lanes[start[1]] += 1
            sx, sy, ex, ey = (
                start[0] + WIDTH // 2,
                start[1] + HEIGHT,
                end[0] + WIDTH // 2,
                end[1] + HEIGHT,
            )
            bend = max(sy, ey) + 80 + lane * 25
            path = f"M {sx} {sy} C {sx} {bend} {ex} {bend} {ex} {ey}"
            tx, ty = (sx + ex) // 2 - 65, bend - 12
        else:
            lane = intra_lanes[start[0]]
            intra_lanes[start[0]] += 1
            sx, sy, ex, ey = (
                start[0] + WIDTH,
                start[1] + HEIGHT // 2,
                end[0] + WIDTH,
                end[1] + HEIGHT // 2,
            )
            bend = max(sx, ex) + 80 + lane * 25
            path = f"M {sx} {sy} C {bend} {sy} {bend} {ey} {ex} {ey}"
            tx, ty = bend - 30, (sy + ey) // 2 - 12
        svg.append(
            f'<a href="../reference.html#{anchor("relationships", edge["id"])}"><title>{text(edge["id"])}: {text(edge["from"])} to {text(edge["to"])}</title><path d="{path}" fill="none" stroke="#536c7f" stroke-width="2" marker-end="url(#arrow)"/><text x="{tx}" y="{ty}" font-family="monospace" font-size="12" fill="#284c68" stroke="#fff" stroke-width="4" paint-order="stroke">{text(label(edge["type"], 24, 1)[0])}</text></a>'
        )
    for name, node in nodes.items():
        x, y = positions[name]
        svg.append(
            f'<a href="../reference.html#{anchor("nodes", name)}"><title>{text(name)} — {text(", ".join(node["labels"]))}</title><rect x="{x}" y="{y}" width="{WIDTH}" height="{HEIGHT}" rx="10" fill="#edf5fa" stroke="#487b9b" stroke-width="2"/>'
        )
        lines = label(name) + label(", ".join(node["labels"]), lines=1)
        for index, line in enumerate(lines):
            svg.append(
                f'<text x="{x + 14}" y="{y + 26 + index * 23}" font-family="monospace" font-size="13" fill="#182b3a">{text(line)}</text>'
            )
        svg.append("</a>")
    svg.append("</svg>")
    mermaid = [f"flowchart {direction}"]

    def safe(value):
        return re.sub(r"[^A-Za-z0-9_: .-]", " ", value)[:100]

    for name, node in nodes.items():
        identifier = anchor("n", name).replace("-", "_")
        mermaid.append(f'  {identifier}["{safe(name)}: {safe(", ".join(node["labels"]))}"]')
        mermaid.append(
            f'  click {identifier} "../reference.html#{anchor("nodes", name)}" "Reference"'
        )
    for edge in edges:
        start = anchor("n", edge["from"]).replace("-", "_")
        end = anchor("n", edge["to"]).replace("-", "_")
        mermaid.append(f"  {start} -->|{safe(edge['type'])}| {end}")
    return "\n".join(svg), "\n".join(mermaid) + "\n"
