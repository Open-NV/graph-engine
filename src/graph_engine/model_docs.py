"""Schema diagrams, complete model references and escaped source views from one IR."""

import hashlib
import json

from . import __version__
from .compiler import canonical
from .diagram import render_diagram
from .doc_output import MAX_OUTPUT_BYTES, Outputs, anchor, error, page, publish_outputs, text
from .project_files import ProjectError


class Body:
    def __init__(self):
        self.parts, self.size = [], 0

    def add(self, value):
        self.size += len(value.encode("utf-8"))
        if self.size > MAX_OUTPUT_BYTES:
            error("DOC_LIMIT", "Reference exceeds 16 MiB")
        self.parts.append(value)

    def finish(self):
        return "".join(self.parts)


def link(section, identifier):
    return f'<a href="reference.html#{anchor(section, identifier)}">{text(identifier)}</a>'


def model_doc_files(compiled, view=None):
    model = json.loads(compiled.model_json)
    locations = json.loads(compiled.source_map_json)
    if (
        sum(
            len(model[section])
            for section in ("nodes", "relationships", "datasets", "mappings", "views")
        )
        > 4096
    ):
        error("DOC_LIMIT", "Reference exceeds 4,096 definitions")
    output = Outputs()
    assets = {asset.path: asset.raw for asset in compiled.assets}
    source_names = sorted(
        {location["file"] for location in locations.values()}
        | {name for _, name in compiled.entrypoints}
    )
    for name in source_names:
        if name not in assets:
            error("DOC_SOURCE_MISSING", "Compiled source map has no matching verified asset")
        try:
            raw = assets[name].decode("utf-8")
        except UnicodeDecodeError:
            error("DOC_TEXT_INVALID", "Source text must be UTF-8")
        lines = raw.splitlines()
        if len(lines) > 10_000:
            error("DOC_LIMIT", "Source view exceeds 10,000 lines")
        body = f'<nav><a href="../index.html">Overview</a><a href="../reference.html">Reference</a></nav><h1>Source: {text(name)}</h1><pre>'
        body += "\n".join(
            f'<span class="source-line" id="L{index}">{index:5}  {text(line)}</span>'
            for index, line in enumerate(lines, 1)
        )
        body += "</pre>"
        output.add(f"sources/{anchor('file', name)}.html", page("Model source", body))

    def source(section, identifier):
        location = locations.get(f"{section}/{identifier}")
        if location is None:
            error("DOC_SOURCE_MISSING", "Definition is missing source provenance")
        target = f"sources/{anchor('file', location['file'])}.html#L{location['line']}"
        return (
            f'<p class="muted">Source: <a href="{target}">{text(location["file"])}:{location["line"]}</a> '
            f"<code>{text(location['path'])}</code></p>"
        )

    views = model["views"]
    if view is not None:
        selected = [
            key
            for key in views
            if key == view or ("::" not in view and key.split("::")[-1] == view)
        ]
        if len(selected) != 1:
            error("DOC_VIEW_UNRESOLVED", "Select exactly one qualified compiled view ID")
    else:
        selected = sorted(views)
    if len(selected) > 64:
        error("DOC_LIMIT", "Generate at most 64 configured views, or select --view")
    diagrams = []
    omitted = []
    if view is None:
        if len(model["nodes"]) <= 200 and len(model["relationships"]) <= 500:
            diagrams.append(
                (
                    "overview",
                    "Model overview",
                    sorted(model["nodes"]),
                    sorted(model["relationships"]),
                    "LR",
                )
            )
        else:
            omitted.append(
                {
                    "view": "overview",
                    "reason": "Overview exceeds 200 nodes or 500 relationships; configured views remain available",
                }
            )
    for name in selected:
        value = views[name]
        diagrams.append(
            (
                anchor("view", name),
                value["title"],
                value["nodes"],
                value["relationships"],
                value["direction"],
            )
        )
    if not diagrams:
        error("DIAGRAM_LIMIT", "No bounded view is available; configure/select a smaller view")
    rendered = []
    for identifier, title, nodes, edges, direction in diagrams:
        try:
            svg, mermaid = render_diagram(model, nodes, edges, direction, title)
        except ProjectError as exc:
            if identifier != "overview" or exc.diagnostic["code"] not in {
                "DIAGRAM_LIMIT",
                "DIAGRAM_DENSITY",
            }:
                raise
            omitted.append({"view": "overview", "reason": exc.diagnostic["message"]})
            continue
        rendered.append((identifier, title, nodes, edges, direction))
        output.add(f"diagrams/{identifier}.svg", svg)
        output.add(f"diagrams/{identifier}.mmd", mermaid)
    diagrams = rendered
    if not diagrams:
        error("DIAGRAM_LIMIT", "No bounded diagram is available; configure a focused view")

    body = Body()
    body.add(
        '<nav><a href="index.html">Overview</a><a href="catalog.json">JSON catalog</a></nav><h1>Model reference</h1>'
    )
    body.add(
        f"<p>Semantic digest: <code>{text(compiled.semantic_digest)}</code>. Locked: {str(compiled.locked).lower()}. Private generated documentation.</p>"
    )
    body.add(
        "<nav>"
        + "".join(
            f'<a href="#{section}">{section.title()}</a>'
            for section in (
                "nodes",
                "relationships",
                "datasets",
                "mappings",
                "views",
                "modules",
                "policies",
            )
        )
        + "</nav>"
    )
    unpopulated = set(compiled.report()["unpopulated_nodes"])
    for section in ("nodes", "relationships", "datasets", "mappings", "views"):
        body.add(f'<h2 id="{section}">{section.title()}</h2>')
        for name, value in sorted(model[section].items()):
            body.add(f'<section id="{anchor(section, name)}"><h3>{text(name)}</h3>')
            body.add(
                f"<p>Owner: {text(name.split('::')[0])}</p><p>{text(value.get('description', value.get('title', '')))}</p>"
            )
            body.add(source(section, name))
            if section == "nodes":
                body.add(f"<p>Domain: {text(value['domain'])}</p>")
                body.add(
                    f"<p>Labels: {text(', '.join(value['labels']))}. Population: {'declared only (unpopulated)' if name in unpopulated else 'mapping-emitted'}.</p>"
                )
            if section in {"nodes", "relationships"}:
                body.add(
                    f"<h4>Identity</h4><pre>{text(json.dumps(value['identity'], sort_keys=True, indent=2))}</pre>"
                )
                if section == "relationships":
                    body.add(
                        f"<p>{text(value['type'])}: {link('nodes', value['from'])} → {link('nodes', value['to'])}. Fact: {text(value['fact'])}.</p>"
                    )
                    body.add(
                        f"<h4>Cardinality</h4><pre>{text(json.dumps(value['cardinality'], sort_keys=True, indent=2))}</pre>"
                    )
                body.add(
                    "<h4>Properties</h4><table><thead><tr><th>Name</th><th>Type</th><th>Required</th><th>Missing / null</th><th>Owner</th><th>Description</th><th>Source</th></tr></thead><tbody>"
                )
                for prop, descriptor in sorted(value["properties"].items()):
                    owner = (
                        model["property_owners"][name][prop]
                        if section == "nodes"
                        else name.split("::")[0]
                    )
                    kind = descriptor["type"] + (
                        "[" + descriptor["items"] + "]" if descriptor["type"] == "list" else ""
                    )
                    body.add(
                        "<tr>"
                        + "".join(
                            f"<td>{text(cell)}</td>"
                            for cell in (
                                prop,
                                kind,
                                str(descriptor.get("required", False)).lower(),
                                descriptor.get("on_missing", "preserve")
                                + " / "
                                + descriptor.get("on_null", "remove"),
                                owner,
                                descriptor["description"],
                            )
                        )
                        + f"<td>{source('properties/' + section, name + '/' + prop)}</td></tr>"
                    )
                body.add("</tbody></table>")
            if section == "mappings":
                body.add(f"<p>Dataset: {link('datasets', value['dataset'])}</p>")
            if section == "datasets":
                query_name = dict(compiled.roots)[name.split("::")[0]] + value["query"]
                if query_name not in assets:
                    error(
                        "DOC_SOURCE_MISSING", "Dataset query is missing from the compiled closure"
                    )
                try:
                    query = assets[query_name].decode("utf-8")
                except UnicodeDecodeError:
                    error("DOC_TEXT_INVALID", "Query source must be UTF-8")
                body.add(
                    f"<h4>Frozen GraphQL source</h4><p><code>{text(query_name)}</code> · SHA-256 <code>{hashlib.sha256(assets[query_name]).hexdigest()}</code></p><pre>{text(query)}</pre>"
                )
            if section == "views":
                for field, target in (("nodes", "nodes"), ("relationships", "relationships")):
                    body.add(
                        "<p>"
                        + text(field.title())
                        + ": "
                        + ", ".join(link(target, item) for item in value[field])
                        + "</p>"
                    )
            if section in {"datasets", "mappings", "views"}:
                body.add(f"<pre>{text(json.dumps(value, sort_keys=True, indent=2))}</pre>")
            body.add("</section>")
    body.add('<h2 id="modules">Modules</h2><ul>')
    modules = {item["id"]: item for item in json.loads(compiled.modules_json)}
    for owner, prefix in compiled.roots:
        body.add(
            f"<li><pre>{text(json.dumps(modules[owner], sort_keys=True, indent=2))}</pre></li>"
        )
        body.add(f"<li>{text(owner)} — resource root <code>{text(prefix or '.')}</code></li>")
    body.add('</ul><h2 id="policies">Synchronization policies</h2>')
    body.add(
        f"<h3>Source adapters</h3><pre>{text(json.dumps(model['sources'], sort_keys=True, indent=2))}</pre>"
    )
    body.add(f"<pre>{text(json.dumps(model['sync'], sort_keys=True, indent=2))}</pre>")
    output.add("reference.html", page("Model reference", body.finish()))
    index = '<h1>Model diagrams and reference</h1><nav><a href="reference.html">Complete reference</a><a href="catalog.json">JSON catalog</a><a href="manifest.json">Artifact manifest</a></nav><p>Schema diagrams show declared types, not live graph instances. This private artifact is not release evidence.</p>'
    for identifier, title, _, _, _ in diagrams:
        index += (
            f'<section><h2>{text(title)}</h2><p><a href="diagrams/{identifier}.svg">Open linked SVG</a> · '
            f'<a href="diagrams/{identifier}.mmd">Mermaid text</a></p><img src="diagrams/{identifier}.svg" alt="{text(title)} schema diagram"/></section>'
        )
    for item in omitted:
        index += f"<p>{text(item['reason'])}</p>"
    output.add("index.html", page("Model diagrams", index))
    output.add(
        "catalog.json",
        canonical(
            {
                "format": "ngm-model-catalog/v1alpha1",
                "semantic_digest": compiled.semantic_digest,
                "model": model,
                "source_map": locations,
                "unpopulated_nodes": sorted(unpopulated),
            }
        )
        + "\n",
    )
    manifest = {
        "format": "ngm-model-docs/v1alpha1",
        "engine_version": __version__,
        "audience": "private",
        "semantic_digest": compiled.semantic_digest,
        "locked": compiled.locked,
        "release_ready": False,
        "omitted_views": omitted,
        "diagrams": [{"id": identifier, "title": title} for identifier, title, *_ in diagrams],
        "files": [
            {"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
            for name, raw in sorted(output.files.items())
        ],
    }
    output.add("manifest.json", canonical(manifest) + "\n")
    return output.files


def generate_model_docs(compiled, output, view=None):
    files = model_doc_files(compiled, view)
    destination = publish_outputs(files, output)
    return {
        "valid": True,
        "phase": "model-docs",
        "output": str(destination),
        "semantic_digest": compiled.semantic_digest,
        "release_ready": False,
        "files": len(files),
    }
