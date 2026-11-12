"""Versioned private static sites, safe narratives, and matching offline evidence."""

import hashlib
import json
import posixpath
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from . import __version__
from .compiler import canonical, compile_model
from .doc_output import Outputs, anchor, error, page, publish_outputs, text
from .model_docs import model_doc_files
from .site_checks import check_files, check_site, split_link
from .suite_runner import run_suite
from .validation import parse_document

MAX_NARRATIVE_BYTES = 2 * 1024 * 1024


def check_markdown_budget(source):
    """Conservatively bound renderer expansion before it allocates an HTML tree."""
    lines = source.splitlines()
    if len(lines) > 10_000:
        error("DOC_LIMIT", "Narratives must fit 10,000 lines")
    cells = rows = columns = 0
    for line in [*lines, ""]:
        expanded = line.expandtabs(4)
        quote_prefix = re.match(r"^(?:\s*>)+", expanded)
        if (
            len(expanded) > 10_000
            or len(expanded) - len(expanded.lstrip()) > 256
            or (quote_prefix and quote_prefix.group().count(">") > 64)
        ):
            error("DOC_LIMIT", "Narrative line length or nesting exceeds the rendering budget")
        if "]:" in line:
            error("DOC_NARRATIVE_FORMAT", "Use inline links; reference definitions are unsupported")
        if line.strip():
            rows += 1
            columns = max(columns, line.count("|") + 1)
        else:
            cells += rows * columns
            rows = columns = 0
        if cells + rows * columns > 10_000:
            error("DOC_LIMIT", "Narrative blocks exceed the 10,000 potential table-cell budget")


class SafeMarkdown(HTMLParser):
    """Keep a small Markdown HTML vocabulary; raw active markup becomes visible text."""

    allowed = set(
        "p h1 h2 h3 h4 h5 h6 ul ol li pre code strong em blockquote hr br a div span table thead tbody tr th td".split()
    )

    def __init__(self, resolve):
        super().__init__(convert_charrefs=True)
        self.resolve, self.parts = resolve, []
        self.total = 0

    def append(self, part):
        self.total += len(part.encode("utf-8"))
        if self.total > MAX_NARRATIVE_BYTES:
            error("DOC_LIMIT", "Rendered narrative exceeds 2 MiB")
        self.parts.append(part)

    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed:
            self.append(text(self.get_starttag_text()))
            return
        values = dict(attrs)
        safe = {}
        for name in ("id", "title", "class"):
            if name in values and values[name] is not None:
                safe[name] = values[name]
        if tag == "a":
            if "href" not in values or values["href"] is None:
                error("DOC_LINK_INVALID", "Narrative anchors require an href")
            safe["href"] = self.resolve(values["href"])
        self.append(
            "<"
            + tag
            + "".join(f' {name}="{text(value)}"' for name, value in sorted(safe.items()))
            + ">"
        )

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in self.allowed and tag not in {"hr", "br"}:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in {"hr", "br"}:
            return
        self.append("</" + tag + ">" if tag in self.allowed else text("</" + tag + ">"))

    def handle_data(self, data):
        self.append(text(data))


def narrative_files(compiled, generated):
    assets = {asset.path: asset.raw for asset in compiled.assets}
    roots = dict(compiled.roots)
    narratives = {}
    for owner, entrypoint in compiled.entrypoints:
        manifest = parse_document(assets[entrypoint])
        prefix = "" if owner == "@project" else roots[owner]
        for name in manifest.get("documentation", {}).get("include", []):
            logical = prefix + name
            if logical not in assets:
                error(
                    "DOC_SOURCE_MISSING", "Declared narrative is missing from the verified closure"
                )
            if not logical.lower().endswith((".md", ".txt")):
                error("DOC_NARRATIVE_FORMAT", "Narratives must be declared Markdown or text files")
            narratives[logical] = "narratives/" + anchor("doc", logical) + ".html"
    sources = {
        location["file"]: "sources/" + anchor("file", location["file"]) + ".html"
        for location in json.loads(compiled.source_map_json).values()
    }
    sources.update(
        {name: "sources/" + anchor("file", name) + ".html" for _, name in compiled.entrypoints}
    )
    result = Outputs()
    markdown_version = "not-used"
    for logical, target in sorted(narratives.items()):
        try:
            source = assets[logical].decode("utf-8")
        except UnicodeDecodeError:
            error("DOC_TEXT_INVALID", "Narratives must be UTF-8")
        text(source)  # Validate controls/XML text before processing it.
        if logical.lower().endswith(".md"):
            try:
                import markdown
            except ModuleNotFoundError:
                error(
                    "DOCS_EXTRA_REQUIRED",
                    "Install opennv-graph-engine[docs] for Markdown site builds",
                )
            markdown_version = markdown.__version__
            check_markdown_budget(source)

            def resolve(value):
                parsed = split_link(value)
                if parsed.scheme:
                    return value
                if not parsed.path:
                    return "#" + parsed.fragment if parsed.fragment else "#"
                path = unquote(parsed.path)
                name = posixpath.normpath(posixpath.join(posixpath.dirname(logical), path))
                destination = narratives.get(name) or sources.get(name)
                if destination is None and path in generated:
                    destination = path
                if destination is None:
                    error(
                        "DOC_LINK_INVALID",
                        "Narrative link must target a declared narrative/source or generated file",
                    )
                relative = posixpath.relpath(destination, posixpath.dirname(target))
                return relative + ("#" + parsed.fragment if parsed.fragment else "")

            parser = SafeMarkdown(resolve)
            rendered = markdown.markdown(
                source,
                extensions=["fenced_code", "tables", "toc"],
                extension_configs={"toc": {"marker": ""}},
            )
            if len(rendered.encode("utf-8")) > MAX_NARRATIVE_BYTES:
                error("DOC_LIMIT", "Rendered narrative exceeds 2 MiB")
            parser.feed(rendered)
            parser.close()
            content = "".join(parser.parts)
        else:
            content = "<pre>" + text(source) + "</pre>"
        if len(content.encode("utf-8")) > MAX_NARRATIVE_BYTES:
            error("DOC_LIMIT", "Rendered narrative exceeds 2 MiB")
        result.add(
            target,
            page(
                "Narrative: " + logical,
                '<nav><a href="../index.html">Version overview</a><a href="../reference.html">Reference</a></nav>'
                + content,
            ),
        )
    return result.files, narratives, markdown_version


def evidence_summary(report, suite, module):
    cases = []
    for case in report["cases"]:
        result = {"id": case["id"], "status": case["status"]}
        if "graph_digest" in case:
            result.update(
                outcome="graph",
                graph_digest=case["graph_digest"],
                counts=case["counts"],
                comparison=case["comparison"]["match"],
                assertions_passed=sum(value["passed"] for value in case["assertions"]),
                assertions_total=len(case["assertions"]),
            )
        elif case["status"] == "passed":
            result["outcome"] = "expected_diagnostic"
        cases.append(result)
    return {
        "format": "ngm-doc-evidence/v1alpha1",
        "profile": "offline",
        "status": report["status"],
        "semantic_digest": report["semantic_digest"],
        "content_digest": report["model_content_digest"],
        "suite": str(suite),
        "module": module,
        "locked": report["locked"],
        "cases": cases,
        "required_profiles": report["required_profiles"],
        "unexecuted_profiles": report["unexecuted_profiles"],
        "input_files": report["files"],
        "report_sha256": hashlib.sha256(canonical(report).encode()).hexdigest(),
        "release_ready": False,
    }


def build_site(
    model_path,
    output,
    version,
    suite,
    *,
    module=None,
    locked=False,
    cache=None,
    lockfile=None,
    view=None,
):
    if not isinstance(version, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version
    ):
        error("DOC_VERSION_INVALID", "Version must be a portable 1–64 character label")
    compiled = compile_model(model_path, locked=locked, cache=cache, lockfile=lockfile)
    report = run_suite(
        model_path, suite, module=module, locked=locked, cache=cache, lockfile=lockfile
    )
    if not report["valid"]:
        error(
            "DOC_TEST_FAILED",
            "A passing offline suite is required; inspect graph-engine test output",
        )
    if (
        report["semantic_digest"] != compiled.semantic_digest
        or report["model_content_digest"] != compiled.content_digest
    ):
        error(
            "DOC_EVIDENCE_STALE",
            "Model inputs changed between documentation compilation and testing",
        )
    generated = model_doc_files(compiled, view)
    generated.pop("manifest.json")
    generated["diagrams.html"] = generated.pop("index.html")
    # Reserve new entry points for narrative links before rendering them.
    narrative, names, markdown_version = narrative_files(
        compiled,
        set(generated) | {"index.html", "evidence.json", "site-info.json", "manifest.json"},
    )
    outputs = Outputs()
    for name, value in sorted({**generated, **narrative}.items()):
        outputs.add(name, value)
    evidence = evidence_summary(report, suite, module)
    assets = {asset.path: asset.raw for asset in compiled.assets}
    root_manifest = parse_document(assets[dict(compiled.entrypoints)["@project"]])
    info = {
        "format": "ngm-model-site-info/v1alpha1",
        "version": version,
        "engine_version": __version__,
        "semantic_digest": compiled.semantic_digest,
        "content_digest": compiled.content_digest,
        "locked": compiled.locked,
        "audience": "private",
        "declared_audience": root_manifest.get("documentation", {}).get("audience", "internal"),
        "model_version": root_manifest["metadata"]["version"],
        "modules": json.loads(compiled.modules_json),
        "tools": {"python": sys.version.split()[0], "markdown": markdown_version},
        "release_ready": False,
    }
    outputs.add("evidence.json", canonical(evidence) + "\n")
    outputs.add("site-info.json", canonical(info) + "\n")
    body = f'<h1>Model documentation · {text(version)}</h1><nav><a href="diagrams.html">Diagrams</a><a href="reference.html">Reference</a><a href="catalog.json">Catalog</a><a href="evidence.json">Test summary</a><a href="site-info.json">Build metadata</a><a href="manifest.json">Hash manifest</a></nav>'
    body += f"<p>Private artifact. Model version {text(info['model_version'])}. Semantic digest <code>{text(compiled.semantic_digest)}</code>. Locked: {str(compiled.locked).lower()}.</p>"
    body += "<p>Offline suite passed. This is not release-ready evidence or Neo4j validation. Raw records and diagnostics are not included.</p><h2>Narratives</h2><ul>"
    body += "".join(
        f'<li><a href="{target}">{text(logical)}</a></li>'
        for logical, target in sorted(names.items())
    )
    body += "</ul><h2>Offline cases</h2><table><thead><tr><th>Case</th><th>Status</th><th>Outcome</th></tr></thead><tbody>"
    body += "".join(
        f"<tr><td>{text(case['id'])}</td><td>{text(case['status'])}</td><td>{text(case.get('outcome', 'not executed'))}</td></tr>"
        for case in evidence["cases"]
    )
    body += (
        "</tbody></table><p>Unexecuted profiles: "
        + text(", ".join(evidence["unexecuted_profiles"]) or "none requested beyond offline")
        + "</p>"
    )
    outputs.add("index.html", page("Model documentation " + version, body))
    # Manifest link targets are checked using a placeholder before the receipt is finalized.
    checks = check_files({**outputs.files, "manifest.json": b"{}"})
    receipt = {
        "format": "ngm-model-site/v1alpha1",
        "version": version,
        "audience": "private",
        "engine_version": __version__,
        "semantic_digest": compiled.semantic_digest,
        "content_digest": compiled.content_digest,
        "locked": compiled.locked,
        "release_ready": False,
        "checks": checks,
        "files": [
            {"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
            for name, raw in sorted(outputs.files.items())
        ],
    }
    outputs.add("manifest.json", canonical(receipt) + "\n")
    # Use the verifier's complete bounded contract before consuming a version directory.
    check_site(outputs.files)
    destination = publish_outputs(outputs.files, Path(output) / version)
    return {
        "valid": True,
        "phase": "docs-build",
        "version": version,
        "output": str(destination),
        "semantic_digest": compiled.semantic_digest,
        "checks": checks,
        "release_ready": False,
    }
