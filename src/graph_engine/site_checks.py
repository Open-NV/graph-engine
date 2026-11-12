"""Strict local links, inert markup and bounded artifact hash verification; never fetch."""

import hashlib
import json
import posixpath
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .doc_output import CSP, MAX_OUTPUT_BYTES, STYLE, error, text
from .project_files import _open_regular, relative_path
from .validation import DocumentError, parse_document

HTML_TAGS = set(
    "html head meta title style body nav main footer section div span h1 h2 h3 h4 h5 h6 p a img pre code table thead tbody tr th td ul ol li strong em blockquote hr br details summary".split()
)
HTML_ATTRS = set(
    "lang charset name content http-equiv id href src alt title class role aria-label aria-labelledby aria-describedby scope colspan rowspan".split()
)
SVG_ATTRS = set(
    "viewBox role aria-labelledby id href d x y width height rx fill stroke stroke-width marker-end font-family font-size paint-order refX refY markerWidth markerHeight orient".split()
)
SVG_TAGS = set("svg title desc defs marker path rect text a".split())
JSON_FILES = {"manifest.json", "catalog.json", "site-info.json", "evidence.json"}
HTML_PATH = r"(?:index|diagrams|reference)\.html|(?:sources/file|narratives/doc)-[a-f0-9]{64}\.html"
DIAGRAM_PATH = r"diagrams/(?:overview|view-[a-f0-9]{64})\."


def _json_object(raw):
    try:
        value = parse_document(raw)
        json.loads(raw)  # The bounded reader also supports YAML; artifacts require JSON.
        if not isinstance(value, dict):
            raise DocumentError("Expected an object")
        return value
    except (DocumentError, ValueError, UnicodeError):
        error("DOC_MANIFEST_INVALID", "Site metadata must be bounded JSON objects")


def _mermaid_links(raw):
    """Accept only the generator's static text grammar, with no directives or HTML."""
    lines = raw.decode("utf-8").splitlines()
    if not lines or lines[0] not in {"flowchart LR", "flowchart TB"} or len(lines) > 901:
        error("DOC_MARKUP_INVALID", "Unsupported Mermaid diagram")
    nodes, referenced, links = set(), set(), []
    for line in lines[1:]:
        node = re.fullmatch(r'  (n_[a-f0-9]{64})\["[A-Za-z0-9_: .-]{0,202}"\]', line)
        click = re.fullmatch(
            r'  click (n_[a-f0-9]{64}) "(\.\./reference\.html#nodes-[a-f0-9]{64})" "Reference"',
            line,
        )
        edge = re.fullmatch(
            r"  (n_[a-f0-9]{64}) -->\|[A-Za-z0-9_: .-]{0,100}\| (n_[a-f0-9]{64})", line
        )
        if node:
            if node[1] in nodes:
                error("DOC_LINK_INVALID", "Mermaid node IDs must be unique")
            nodes.add(node[1])
        elif click:
            referenced.add(click[1])
            links.append(click[2])
        elif edge:
            referenced.update(edge.groups())
        else:
            error("DOC_MARKUP_INVALID", "Unsupported Mermaid statement")
    if not referenced.issubset(nodes):
        error("DOC_LINK_INVALID", "Mermaid reference has no node")
    return links


def split_link(value):
    if any(ord(c) < 32 for c in value) or "\\" in value:
        error("DOC_LINK_INVALID", "Links cannot contain controls or backslashes")
    try:
        parsed = urlsplit(value)
    except ValueError:
        error("DOC_LINK_INVALID", "Link URL syntax is invalid")
    if parsed.scheme or parsed.netloc:
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
        ):
            error("DOC_LINK_INVALID", "Only credential-free HTTP(S) external links are supported")
    elif parsed.query or unquote(parsed.path).startswith("/"):
        error("DOC_LINK_INVALID", "Static links must be relative and have no query parameters")
    return parsed


class HtmlFacts(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.ids, self.links, self.style_text, self.in_style = set(), [], [], False
        self.stack, self.shell, self.metadata = [], set(), set()
        self.doctype = self.style_count = 0
        text(raw.decode("utf-8"))
        self.feed(raw.decode("utf-8"))
        self.close()
        if (
            self.stack
            or self.shell != {"html", "head", "body"}
            or self.metadata != {"charset", "viewport", "csp"}
            or self.doctype != 1
            or self.style_count != 1
        ):
            error("DOC_MARKUP_INVALID", "HTML requires the complete generated document structure")

    def handle_starttag(self, tag, attrs):
        if tag not in HTML_TAGS or any(name not in HTML_ATTRS for name, _ in attrs):
            error("DOC_MARKUP_INVALID", "Active or unsupported HTML markup is forbidden")
        values = dict(attrs)
        if len(values) != len(attrs) or any(value is None for value in values.values()):
            error("DOC_MARKUP_INVALID", "HTML attributes require unique names and explicit values")
        if tag in {"html", "head", "body"}:
            expected = [] if tag == "html" else ["html"]
            if (
                self.stack != expected
                or self.doctype != 1
                or tag in self.shell
                or (tag == "body" and "head" not in self.shell)
            ):
                error("DOC_MARKUP_INVALID", "Unsupported HTML document structure")
            self.shell.add(tag)
        elif tag in {"meta", "title", "style"}:
            if self.stack != ["html", "head"]:
                error("DOC_MARKUP_INVALID", "Generated head elements must be inside the head")
        elif "body" not in self.stack:
            error("DOC_MARKUP_INVALID", "Content must be inside the generated body")
        if tag not in {"meta", "img", "hr", "br"}:
            self.stack.append(tag)
            if len(self.stack) > 128:
                error("DOC_LIMIT", "HTML nesting exceeds 128 levels")
        for name, value in attrs:
            if name == "id":
                if value in self.ids:
                    error("DOC_LINK_INVALID", "HTML IDs must be unique within a page")
                self.ids.add(value)
            if name in {"href", "src"}:
                self.links.append((value, tag == "a"))
        if tag == "style":
            if attrs:
                error("DOC_MARKUP_INVALID", "Only the generated style element is supported")
            self.style_count += 1
            self.in_style = True
        if tag == "meta":
            if values == {"charset": "utf-8"}:
                kind = "charset"
            elif values == {"name": "viewport", "content": "width=device-width,initial-scale=1"}:
                kind = "viewport"
            elif values == {"http-equiv": "Content-Security-Policy", "content": CSP}:
                kind = "csp"
            else:
                error("DOC_MARKUP_INVALID", "Only canonical generated metadata is supported")
            if kind in self.metadata:
                error("DOC_MARKUP_INVALID", "Generated metadata must be unique")
            self.metadata.add(kind)

    def handle_startendtag(self, tag, attrs):
        if tag not in {"meta", "img", "hr", "br"}:
            error("DOC_MARKUP_INVALID", "Non-void HTML elements cannot be self-closing")
        self.handle_starttag(tag, attrs)

    def handle_data(self, data):
        if not self.stack and data.strip():
            error("DOC_MARKUP_INVALID", "Text must be inside the generated document")
        if self.in_style:
            self.style_text.append(data)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            error("DOC_MARKUP_INVALID", "HTML elements must be explicitly balanced")
        if tag == "style":
            self.in_style = False

    def handle_decl(self, decl):
        if decl.lower() != "doctype html" or self.stack or self.doctype:
            error("DOC_MARKUP_INVALID", "Only the generated HTML doctype is supported")
        self.doctype += 1

    def handle_pi(self, data):
        error("DOC_MARKUP_INVALID", "HTML processing instructions are unsupported")

    def handle_comment(self, data):
        error("DOC_MARKUP_INVALID", "HTML comments are unsupported")

    def unknown_decl(self, data):
        error("DOC_MARKUP_INVALID", "Unsupported HTML declaration")


def check_files(files):
    ids, links = {}, []
    html_count = svg_count = 0
    try:
        for name, raw in sorted(files.items()):
            relative_path(name)
            if re.fullmatch(HTML_PATH, name):
                facts = HtmlFacts(raw)
                if "".join(facts.style_text) != STYLE:
                    error("DOC_MARKUP_INVALID", "Only the generated script-free theme is supported")
                ids[name] = facts.ids
                links.extend((name, value, external) for value, external in facts.links)
                html_count += 1
            elif re.fullmatch(DIAGRAM_PATH + "svg", name):
                source = raw.decode("utf-8")
                text(source)  # Require XML-compatible UTF-8, including no UTF-16 NUL bypass.
                if any(token in source.upper() for token in ("<!DOCTYPE", "<!ENTITY", "<?")):
                    error(
                        "DOC_MARKUP_INVALID", "SVG declarations/entities/instructions are forbidden"
                    )
                root = ET.fromstring(source)
                known = set()
                local_urls = []
                for element in root.iter():
                    if element.tag not in {
                        "{http://www.w3.org/2000/svg}" + tag for tag in SVG_TAGS
                    }:
                        error("DOC_MARKUP_INVALID", "Unsupported SVG elements are forbidden")
                    for attr, value in element.attrib.items():
                        if attr not in SVG_ATTRS:
                            error("DOC_MARKUP_INVALID", "Active SVG attributes are forbidden")
                        if attr == "id":
                            if value in known:
                                error("DOC_LINK_INVALID", "SVG IDs must be unique")
                            known.add(value)
                        if attr == "href":
                            links.append((name, value, False))
                        if attr in {"fill", "stroke"} and not re.fullmatch(
                            r"none|#[a-fA-F0-9]{3}|#[a-fA-F0-9]{6}", value
                        ):
                            error("DOC_MARKUP_INVALID", "SVG paint must be a canonical solid color")
                        if attr == "font-family" and value != "monospace":
                            error("DOC_MARKUP_INVALID", "Only the generated SVG font is supported")
                        if attr == "paint-order" and value != "stroke":
                            error("DOC_MARKUP_INVALID", "Unsupported SVG paint order")
                        if attr == "marker-end":
                            matched = re.fullmatch(r"url\(#([A-Za-z0-9_-]+)\)", value)
                            if not matched:
                                error("DOC_LINK_INVALID", "SVG resources must use local fragments")
                            local_urls.append(matched[1])
                        elif re.search(r"url\s*\(", value, re.IGNORECASE):
                            error("DOC_MARKUP_INVALID", "Unsupported SVG resource attribute")
                if not set(local_urls).issubset(known):
                    error("DOC_LINK_INVALID", "SVG resource fragment is missing")
                ids[name] = known
                svg_count += 1
            elif re.fullmatch(DIAGRAM_PATH + "mmd", name):
                links.extend((name, value, False) for value in _mermaid_links(raw))
            elif name in JSON_FILES:
                _json_object(raw)
            else:
                error("DOC_MARKUP_INVALID", "Unsupported generated artifact path or file type")
    except (UnicodeError, ET.ParseError, ValueError) as exc:
        from .project_files import ProjectError

        if isinstance(exc, ProjectError):
            raise
        error("DOC_MARKUP_INVALID", "Generated text or markup cannot be parsed")
    internal = external = 0
    for name, value, allow_external in links:
        parsed = split_link(value)
        if parsed.scheme:
            if not allow_external:
                error("DOC_LINK_INVALID", "Embedded remote resources are forbidden")
            external += 1
            continue
        target = (
            posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(parsed.path)))
            if parsed.path
            else name
        )
        if target not in files or target.startswith("../"):
            error("DOC_LINK_INVALID", "An internal link has no generated target")
        if parsed.fragment and unquote(parsed.fragment) not in ids.get(target, set()):
            error("DOC_LINK_INVALID", "An internal fragment has no generated target")
        internal += 1
    return {
        "html_pages": html_count,
        "svg_diagrams": svg_count,
        "internal_links": internal,
        "external_links_not_fetched": external,
    }


def _receipt(raw):
    manifest = _json_object(raw)
    if (
        not isinstance(manifest, dict)
        or manifest.get("format") != "ngm-model-site/v1alpha1"
        or manifest.get("audience") != "private"
    ):
        error("DOC_MANIFEST_INVALID", "Expected a private versioned site receipt")
    if set(manifest) != {
        "format",
        "version",
        "audience",
        "engine_version",
        "semantic_digest",
        "content_digest",
        "locked",
        "release_ready",
        "checks",
        "files",
    }:
        error("DOC_MANIFEST_INVALID", "Unexpected receipt fields")
    for field in ("semantic_digest", "content_digest"):
        if not isinstance(manifest[field], str) or not re.fullmatch(
            r"[a-f0-9]{64}", manifest[field]
        ):
            error("DOC_MANIFEST_INVALID", "Receipt digest fields are invalid")
    entries = manifest.get("files")
    if not isinstance(entries, list) or len(entries) > 1023:
        error("DOC_MANIFEST_INVALID", "Receipt must contain a bounded file list")
    seen = {"manifest.json"}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"path", "sha256", "bytes"}:
            error("DOC_MANIFEST_INVALID", "File entries require path/hash/bytes")
        if (
            type(entry["bytes"]) is not int
            or entry["bytes"] < 0
            or not isinstance(entry["sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"])
        ):
            error("DOC_MANIFEST_INVALID", "File size/hash fields are invalid")
        name = entry["path"]
        relative_path(name)
        if name in seen:
            error("DOC_MANIFEST_INVALID", "Receipt paths must be unique")
        seen.add(name)
    return manifest


def check_site(files):
    """Validate the finalized in-memory artifact before publication or after safe reads."""
    try:
        manifest = _receipt(files["manifest.json"])
        if len(files) > 1024 or sum(map(len, files.values())) > MAX_OUTPUT_BYTES:
            error("DOC_LIMIT", "Site exceeds 1,024 files or 16 MiB")
        listed = {"manifest.json"}
        for entry in manifest["files"]:
            name = entry["path"]
            listed.add(name)
            data = files[name]
            if hashlib.sha256(data).hexdigest() != entry["sha256"] or len(data) != entry["bytes"]:
                error("DOC_HASH_MISMATCH", "Site content differs from its receipt")
        if listed != set(files):
            error("DOC_MANIFEST_INVALID", "Unlisted or missing files invalidate the site")
        metadata = {
            name: _json_object(files[name])
            for name in ("catalog.json", "site-info.json", "evidence.json")
        }
        if any(not isinstance(value, dict) for value in metadata.values()):
            error("DOC_MANIFEST_INVALID", "Site metadata must be objects")
        info, evidence = metadata["site-info.json"], metadata["evidence.json"]
        if type(manifest.get("locked")) is not bool or any(
            data.get("locked") != manifest["locked"] for data in (info, evidence)
        ):
            error("DOC_MANIFEST_INVALID", "Locked-state metadata disagrees")
        if (
            not isinstance(manifest.get("engine_version"), str)
            or info.get("engine_version") != manifest["engine_version"]
        ):
            error("DOC_MANIFEST_INVALID", "Engine metadata disagrees")
        cases = evidence.get("cases")
        if (
            not isinstance(cases, list)
            or not cases
            or len(cases) > 64
            or not all(
                isinstance(case, dict) and case.get("status") in {"passed", "not_run"}
                for case in cases
            )
            or not any(case["status"] == "passed" for case in cases)
        ):
            error("DOC_MANIFEST_INVALID", "Offline evidence must contain passing cases")
        if (
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", manifest["version"])
            or info.get("version") != manifest["version"]
        ):
            error("DOC_MANIFEST_INVALID", "Site version metadata disagrees")
        for name, data in metadata.items():
            if not isinstance(data, dict) or data.get("semantic_digest") != manifest.get(
                "semantic_digest"
            ):
                error("DOC_MANIFEST_INVALID", "Artifact semantic identities disagree")
        if info.get("content_digest") != manifest.get("content_digest") or evidence.get(
            "content_digest"
        ) != manifest.get("content_digest"):
            error("DOC_MANIFEST_INVALID", "Evidence/model content identities disagree")
        if (
            evidence.get("status") != "passed"
            or evidence.get("profile") != "offline"
            or info.get("audience") != "private"
        ):
            error("DOC_MANIFEST_INVALID", "Artifact policy/evidence metadata is invalid")
        if manifest.get("release_ready") is not False or any(
            data.get("release_ready") is not False for data in (info, evidence)
        ):
            error("DOC_MANIFEST_INVALID", "Documentation cannot claim release readiness")
        checks = check_files(files)
        if checks != manifest.get("checks"):
            error("DOC_MANIFEST_INVALID", "Receipt validation counts disagree")
        return {
            "valid": True,
            "phase": "docs-verify",
            "version": manifest["version"],
            "semantic_digest": manifest["semantic_digest"],
            "checks": checks,
            "release_ready": False,
        }
    except (DocumentError, KeyError, TypeError, ValueError) as exc:
        from .project_files import ProjectError

        if isinstance(exc, ProjectError):
            raise
        error("DOC_MANIFEST_INVALID", "Site receipt/content is missing, unsafe, or malformed")


def verify_site(path):
    """Receipt integrity, not publisher authenticity. Reject unlisted files and links."""
    root = Path(path).absolute()
    try:
        with _open_regular(root, ("manifest.json",)) as stream:
            raw = stream.read(1024 * 1024 + 1)
        manifest = _receipt(raw)
        files = {"manifest.json": raw}
        total = len(raw)
        for entry in manifest["files"]:
            name = entry["path"]
            relative = relative_path(name)
            with _open_regular(root, relative.parts) as stream:
                data = stream.read(MAX_OUTPUT_BYTES + 1)
            total += len(data)
            if total > MAX_OUTPUT_BYTES:
                error("DOC_LIMIT", "Site exceeds 16 MiB")
            files[name] = data
        # Do not traverse links, including unexpected directory links.
        import os
        import stat

        actual = set()
        pending = [root]
        seen = 0
        while pending:
            directory = pending.pop()
            with os.scandir(directory) as children:
                for child in children:
                    seen += 1
                    if seen > 2048:
                        error("DOC_LIMIT", "Site exceeds 2,048 filesystem entries")
                    info = child.stat(follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                        error("DOC_PATH_INVALID", "Site must not contain symlinks/reparse points")
                    candidate = Path(child.path)
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(candidate)
                    elif stat.S_ISREG(info.st_mode):
                        actual.add(candidate.relative_to(root).as_posix())
                    else:
                        error("DOC_PATH_INVALID", "Site members must be regular files/directories")
        if actual != set(files):
            error("DOC_MANIFEST_INVALID", "Unlisted or missing files invalidate the site")
        return check_site(files)
    except (OSError, DocumentError, KeyError, TypeError, ValueError) as exc:
        from .project_files import ProjectError

        if isinstance(exc, ProjectError):
            raise
        error("DOC_MANIFEST_INVALID", "Site receipt/content is missing, unsafe, or malformed")
