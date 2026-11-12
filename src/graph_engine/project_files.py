"""Read-only module roots, bounded file snapshots, and source locations."""

import hashlib
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from .validation import MAX_BYTES, DocumentError, StrictLoader, parse_document

MAX_FILES = 256
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_DOCUMENT_NODES = 100_000


def pointer(parts):
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in parts)


class ProjectError(ValueError):
    def __init__(self, code, message, file, parts=(), line=1, column=1):
        self.diagnostic = {
            "code": code,
            "severity": "error",
            "message": message,
            "file": file,
            "path": pointer(parts),
            "line": line,
            "column": column,
        }
        super().__init__(message)


@dataclass
class Document:
    data: object
    file: str
    locations: dict
    path_prefix: tuple = ()

    def fail(self, code, parts, message):
        location = tuple(parts)
        while location not in self.locations and location:
            location = location[:-1]
        line, column = self.locations.get(location, (1, 1))
        raise ProjectError(code, message, self.file, (*self.path_prefix, *parts), line, column)


def relative_path(value, max_length=512):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > max_length
        or any(character in value for character in '\\:*?[]<>|"\x00\r\n')
        or any(part in {"", ".", ".."} for part in value.split("/"))
        or PurePosixPath(value).is_absolute()
    ):
        raise ValueError("Expected a portable relative file path without traversal or glob syntax")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("File paths must be valid UTF-8 text") from exc
    return PurePosixPath(value)


def _open_regular(root, parts):
    """Use no-follow directory handles on POSIX; verify paths and handles elsewhere."""
    if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for index, part in enumerate(parts):
                with os.scandir(directory) as entries:
                    if not any(entry.name == part for entry in entries):
                        raise FileNotFoundError("A listed file or directory is missing")
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                if index < len(parts) - 1:
                    child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
                    os.close(directory)
                    directory = child
                else:
                    handle = os.open(part, flags, dir_fd=directory)
        finally:
            os.close(directory)
    else:
        path = root
        for part in parts:
            if not any(child.name == part for child in path.iterdir()):
                raise FileNotFoundError("A listed file or directory is missing")
            path /= part
            attributes = path.lstat()
            if (
                stat.S_ISLNK(attributes.st_mode)
                or getattr(attributes, "st_file_attributes", 0) & 0x400
            ):
                raise OSError("Symlinks and reparse points are unsupported")
        if not stat.S_ISREG(attributes.st_mode):
            raise OSError("Only regular files are supported")
        handle = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        opened = os.fstat(handle)
        if (attributes.st_dev, attributes.st_ino) != (opened.st_dev, opened.st_ino):
            os.close(handle)
            raise OSError("File changed during open")
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise OSError("Only regular files are supported")
    return os.fdopen(handle, "rb")


@dataclass(frozen=True)
class Root:
    base: Path
    prefix: PurePosixPath = PurePosixPath()
    label: str = ""
    allowed: frozenset | None = None

    def child(self, prefix):
        return Root(self.base, self.prefix / prefix, self.label, self.allowed)

    def name(self, relative):
        return self.label + (self.prefix / relative).as_posix()


@dataclass
class Reader:
    snapshots: dict = field(default_factory=dict)
    documents: dict = field(default_factory=dict)
    total_bytes: int = 0
    document_nodes: int = 0

    def read_bytes(self, root, full):
        with _open_regular(root.base, full.parts) as stream:
            return stream.read(MAX_BYTES + 1)

    def read(self, root, value, origin, parts):
        try:
            relative = relative_path(value)
        except ValueError as exc:
            origin.fail("PATH_INVALID", parts, str(exc))
        full = root.prefix / relative
        if root.allowed is not None and full.as_posix() not in root.allowed:
            origin.fail(
                "RESOURCE_NOT_LISTED", parts, "File is not owned by the selected distribution"
            )
        key = (root.base, root.label, full)
        if key in self.snapshots:
            return self.snapshots[key][1]
        if len(self.snapshots) >= MAX_FILES:
            origin.fail("PROJECT_LIMIT", parts, "Project exceeds the 256-file limit")
        try:
            raw = self.read_bytes(root, full)
        except OSError:
            origin.fail(
                "FILE_UNAVAILABLE",
                parts,
                "Listed file is missing, unreadable, or not a regular non-symlink file",
            )
        if len(raw) > MAX_BYTES or self.total_bytes + len(raw) > MAX_TOTAL_BYTES:
            origin.fail("PROJECT_LIMIT", parts, "File exceeds 1 MiB or project exceeds 16 MiB")
        self.total_bytes += len(raw)
        self.snapshots[key] = (root.name(relative), raw)
        return raw

    def document(self, root, value, origin, parts):
        raw = self.read(root, value, origin, parts)
        key = (root.base, root.label, root.prefix / value)
        if key in self.documents:
            return self.documents[key]
        file = root.name(value)
        try:
            data = parse_document(raw)
            node = yaml.compose(raw.decode("utf-8"), Loader=StrictLoader)
        except DocumentError as exc:
            mark = getattr(exc.__cause__, "problem_mark", None)
            raise ProjectError(
                "DOCUMENT_INVALID",
                str(exc),
                file,
                line=mark.line + 1 if mark else 1,
                column=mark.column + 1 if mark else 1,
            ) from exc
        locations = {}

        def visit(current, path):
            if current is None:
                return
            locations[path] = (current.start_mark.line + 1, current.start_mark.column + 1)
            if isinstance(current, yaml.MappingNode):
                for name, child in current.value:
                    visit(child, (*path, name.value))
            elif isinstance(current, yaml.SequenceNode):
                for index, child in enumerate(current.value):
                    visit(child, (*path, index))

        visit(node, ())
        self.document_nodes += len(locations)
        if self.document_nodes > MAX_DOCUMENT_NODES:
            origin.fail("PROJECT_LIMIT", parts, "Project exceeds the 100,000-document-node limit")
        document = Document(data, file, locations)
        self.documents[key] = document
        return document

    def file_manifest(self):
        return [
            {"path": name, "sha256": hashlib.sha256(raw).hexdigest()}
            for name, raw in sorted(self.snapshots.values(), key=lambda pair: pair[0])
        ]
