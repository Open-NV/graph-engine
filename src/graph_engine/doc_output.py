"""Bounded, escaped static outputs and exclusive publication to caller-owned storage."""

import hashlib
import html
from pathlib import Path

from .project_files import ProjectError, relative_path

MAX_OUTPUT_BYTES = 16 * 1024 * 1024


def error(code, message):
    raise ProjectError(code, message, "model-docs")


def text(value):
    value = str(value)
    if any(
        not (
            c in "\t\n\r"
            or 0x20 <= ord(c) <= 0xD7FF
            or 0xE000 <= ord(c) <= 0xFFFD
            or 0x10000 <= ord(c) <= 0x10FFFF
        )
        for c in value
    ):
        error("DOC_TEXT_INVALID", "Documentation text must be valid XML/UTF-8 text")
    return html.escape(value, quote=True)


def anchor(section, identifier):
    return section + "-" + hashlib.sha256(identifier.encode("utf-8")).hexdigest()


STYLE = """body{font:16px system-ui,sans-serif;margin:2rem auto;padding:0 1rem;max-width:78rem;
line-height:1.5;color:#182b3a;background:#fff}a{color:#075a9c}h1,h2,h3{line-height:1.25}
table{border-collapse:collapse;display:block;overflow:auto}td,th{padding:.5rem;border:1px solid #bccbd6;
text-align:left;vertical-align:top}pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:1rem;
background:#f0f5f8}code{overflow-wrap:anywhere}section{margin:2rem 0}img{max-width:100%;height:auto}
.muted{color:#456} .source-line{display:block} :target{background:#fff5cd}nav{display:flex;gap:1rem;flex-wrap:wrap}
@media(max-width:40rem){body{margin:1rem auto}td,th{padding:.25rem}}"""


def page(title, body):
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
        f'style-src &#39;unsafe-inline&#39;; img-src &#39;self&#39; data:; base-uri &#39;none&#39;">'
        f"<title>{text(title)}</title><style>{STYLE}</style></head><body>{body}</body></html>"
    )


class Outputs:
    def __init__(self):
        self.files = {}
        self.total = 0

    def add(self, name, value):
        relative_path(name)
        raw = value.encode("utf-8") if isinstance(value, str) else value
        if name in self.files:
            error("DOC_OUTPUT_DUPLICATE", "Generated paths must be unique")
        if len(self.files) >= 1024 or self.total + len(raw) > MAX_OUTPUT_BYTES:
            error("DOC_LIMIT", "Documentation exceeds 1,024 files or 16 MiB")
        self.files[name] = raw
        self.total += len(raw)


def publish_outputs(files, destination):
    """No existing destination is accepted. Manifest is written last; I/O failure stays explicit."""
    destination = Path(destination).absolute()
    try:
        relative_path(destination.name)
        parent = destination.parent.resolve(strict=True)
        destination = parent / destination.name
        destination.mkdir(mode=0o700)
    except FileExistsError as exc:
        raise ProjectError(
            "DOC_OUTPUT_EXISTS", "Output must be a new directory", destination.name
        ) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise ProjectError(
            "DOC_OUTPUT_INVALID", "Output parent must exist and be writable", destination.name
        ) from exc
    try:
        for name in sorted(files, key=lambda name: (name == "manifest.json", name)):
            relative = relative_path(name)
            target = destination.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(files[name])
    except (OSError, ValueError) as exc:
        raise ProjectError(
            "DOC_OUTPUT_INCOMPLETE",
            "Publication failed; partial output remains, use a new directory",
            destination.name,
        ) from exc
    return destination
