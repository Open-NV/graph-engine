"""Verified stored input loading shared by offline preview and the suite harness."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .compiler import canonical
from .expressions import MISSING, ValueFault, lookup
from .preview import MAX_ROWS
from .project import structural
from .project_files import Document, ProjectError, Reader, Root
from .schemas import validator
from .validation import DocumentError, parse_document


class FixtureReader(Reader):
    def __init__(self, compiled):
        super().__init__()
        self.compiled = compiled
        self.assets = {asset.path: asset.raw for asset in compiled.assets}

    def read_bytes(self, root, full):
        name = root.label + full.as_posix()
        if name in self.assets:
            return self.assets[name]
        if self.compiled.locked or root.label:
            raise OSError("Fixture is outside the verified closure")
        return super().read_bytes(root, full)


def fixture_root(compiled, model_path, module=None):
    base = Path(model_path).absolute().parent.resolve()
    if module is None:
        return Root(base)
    roots = dict(compiled.roots)
    if module not in roots:
        raise ProjectError("FIXTURE_MODULE", "Unknown fixture module", str(model_path))
    prefix = roots[module]
    if prefix.startswith("distribution:"):
        label, prefix = prefix.split("/", 1)
        return Root(base, PurePosixPath(prefix), label + "/")
    return Root(base, PurePosixPath(prefix))


def resolve_id(name, section, model, owner, document, at):
    if "::" in name:
        candidates = [name] if name in model[section] else []
    elif owner:
        candidates = [f"{owner}::{name}"] if f"{owner}::{name}" in model[section] else []
    else:
        candidates = [key for key in model[section] if key.split("::")[1] == name]
    if len(candidates) != 1:
        document.fail(
            "FIXTURE_REFERENCE", at, "Reference must identify exactly one compiled definition"
        )
    return candidates[0]


@dataclass(frozen=True)
class FixtureInput:
    rows_json: str
    context_json: str
    files_json: str
    consumed_bytes: int


def load_dataset(
    compiled,
    model_path,
    manifest,
    module=None,
    *,
    reader=None,
    root=None,
    max_consumed_bytes=16 * 1024 * 1024,
    max_records=MAX_ROWS,
):
    reader = reader or FixtureReader(compiled)
    root = root or fixture_root(compiled, model_path, module)
    initial = Document({}, str(manifest), {(): (1, 1)})
    document = reader.document(root, str(manifest), initial, ())
    structural(document, validator("GraphDataset"))
    allowance = min(MAX_ROWS, max_records)
    if sum(data["record_count"] for data in document.data["datasets"].values()) > allowance:
        document.fail(
            "FIXTURE_LIMIT",
            ("datasets",),
            "Declared records exceed remaining offline row allowance",
        )
    model = json.loads(compiled.model_json)
    rows = {}
    consumed_bytes = 0
    context = document.data["context"]
    try:
        for value in [context["graph_scope_id"], *context["source_instances"].values()]:
            value.encode("utf-8")
    except UnicodeEncodeError:
        document.fail("FIXTURE_CONTEXT", ("context",), "Stable fixture IDs must be valid UTF-8")
    if not set(model["sources"]).issubset(context["source_instances"]):
        document.fail(
            "FIXTURE_CONTEXT",
            ("context", "source_instances"),
            "Every declared source alias requires a stable fixture binding",
        )
    if any(
        not value.strip()
        for value in [context["graph_scope_id"], *context["source_instances"].values()]
    ):
        document.fail("FIXTURE_CONTEXT", ("context",), "Stable fixture IDs cannot be blank")
    for alias, data in sorted(document.data["datasets"].items()):
        at = ("datasets", alias)
        dataset_id = resolve_id(alias, "datasets", model, module, document, at)
        definition = model["datasets"][dataset_id]
        query_name = dict(compiled.roots)[dataset_id.split("::")[0]] + definition["query"]
        query = reader.assets[query_name]
        if hashlib.sha256(query).hexdigest() != data["query_sha256"]:
            document.fail(
                "FIXTURE_QUERY_MISMATCH", at, "Stored query fingerprint differs from the model"
            )
        if canonical(data["variables"]) != canonical(definition.get("variables", {})):
            document.fail(
                "FIXTURE_VARIABLES_MISMATCH", at, "Stored variables differ from the model"
            )
        if not data["transport_complete"]:
            document.fail(
                "FIXTURE_INCOMPLETE", at, "Offline replay requires a complete stored transport"
            )
        if definition["source"] not in document.data["context"]["source_instances"]:
            document.fail("FIXTURE_CONTEXT", at, "Dataset source has no stable fixture instance ID")
        if data["source_schema_status"] == "captured":
            if not all(field in data for field in ("source_schema_file", "source_schema_sha256")):
                document.fail(
                    "FIXTURE_SCHEMA_MISSING", at, "Captured schemas require a file and hash"
                )
        if "source_schema_file" in data:
            raw = reader.read(
                root, data["source_schema_file"], document, (*at, "source_schema_file")
            )
            if (
                "source_schema_sha256" in data
                and hashlib.sha256(raw).hexdigest() != data["source_schema_sha256"]
            ):
                document.fail("DATASET_HASH_MISMATCH", at, "Captured schema hash differs")
        records = []
        for index, entry in enumerate(data["files"]):
            raw = reader.read(root, entry["path"], document, (*at, "files", index, "path"))
            consumed_bytes += len(raw)
            if consumed_bytes > min(16 * 1024 * 1024, max_consumed_bytes):
                document.fail(
                    "FIXTURE_LIMIT",
                    at,
                    "Fixture consumption exceeds 16 MiB including repeated files",
                )
            if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                document.fail("DATASET_HASH_MISMATCH", at, "Stored input hash differs")
            try:
                if data["format"] == "records_jsonl":
                    for line in raw.splitlines():
                        if not line.strip():
                            continue
                        if len(records) >= data["record_count"]:
                            document.fail(
                                "FIXTURE_RECORD_COUNT",
                                at,
                                "Stored records exceed the declared count",
                            )
                        records.append(parse_document(line))
                else:
                    page = parse_document(raw)
                    if not isinstance(page, dict) or page.get("errors") not in (None, []):
                        document.fail(
                            "FIXTURE_RESPONSE",
                            at,
                            "Stored GraphQL response contains errors or is not an object",
                        )
                    selected = lookup(page, definition["records"])
                    if selected is MISSING or not isinstance(selected, list):
                        document.fail(
                            "FIXTURE_RESPONSE",
                            at,
                            "Stored response records must be a present array",
                        )
                    if len(records) + len(selected) > data["record_count"]:
                        document.fail(
                            "FIXTURE_RECORD_COUNT", at, "Stored records exceed the declared count"
                        )
                    records.extend(selected)
            except (DocumentError, ValueFault):
                document.fail("FIXTURE_RESPONSE", at, "Stored data could not be parsed or selected")
            if (
                len(records) > allowance
                or sum(len(value) for value in rows.values()) + len(records) > allowance
            ):
                document.fail("FIXTURE_LIMIT", at, "Offline preview exceeds 10,000 records")
        if len(records) != data["record_count"]:
            document.fail(
                "FIXTURE_RECORD_COUNT", at, "Stored logical record count differs from manifest"
            )
        if any(not isinstance(record, dict) for record in records):
            document.fail("FIXTURE_RECORD_SHAPE", at, "Every stored record must be an object")
        if dataset_id in rows:
            document.fail("FIXTURE_DUPLICATE", at, "Dataset selected more than once")
        rows[dataset_id] = records
    if set(rows) != set(model["datasets"]):
        document.fail("FIXTURE_DATASET_SELECTION", (), "Fixture must supply every compiled dataset")
    return FixtureInput(
        canonical(rows),
        canonical(document.data["context"]),
        canonical(reader.file_manifest()),
        consumed_bytes,
    )
