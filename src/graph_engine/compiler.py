"""Immutable, versioned preview IR built through the shared composition validator."""

import copy
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .expressions import ValueFault, evaluate
from .project import MAX_DEFINITIONS, Definition, Loader, Module, _digest
from .project_files import Document, ProjectError, Reader, Root, pointer
from .schemas import SECTIONS


class FlatLoader(Loader):
    """Adapt flat definitions in memory, preserving original files and diagnostic locations."""

    def __init__(self, path):
        super().__init__(path, "GraphModel")
        self.flat = self.document
        data = self.flat.data
        project = {
            key: copy.deepcopy(data[key])
            for key in ("metadata", "sources", "sync", "documentation")
        }
        project.update(
            requires={"engine": ">=0.1.0a0,<0.2"}, modules=[{"id": "model", "path": self.flat.file}]
        )
        if "testing" in data:
            project["testing"] = data["testing"]
        self.document = Document(project, self.flat.file, self.flat.locations)

    def load_module(self, entry, index):
        data = self.flat.data
        manifest = Document(
            {
                "metadata": {"id": "model", "version": data["metadata"]["version"]},
                "requires": {"modules": {}, "sources": list(data["sources"])},
                "exports": {},
                "files": {},
            },
            self.flat.file,
            {(): (1, 1)},
        )
        self.modules["model"] = Module(
            manifest, self.root, {"kind": "local", "path": self.flat.file}
        )

    def load_definitions(self, module):
        for section in SECTIONS:
            prefix = ("schema", section) if section in {"nodes", "relationships"} else (section,)
            values = self.flat.data
            for part in prefix:
                values = values[part]
            locations = {
                key[len(prefix) :]: value
                for key, value in self.flat.locations.items()
                if key[: len(prefix)] == prefix
            }
            document = Document(values, self.flat.file, locations, prefix)
            for name, value in sorted(values.items()):
                definition = Definition("model", name, copy.deepcopy(value), document)
                module.definitions[section][name] = definition
                self.definitions[section][f"model::{name}"] = definition
        if sum(len(items) for items in self.definitions.values()) > MAX_DEFINITIONS:
            self.flat.fail("PROJECT_LIMIT", (), "Model exceeds 4,096 definitions")


@dataclass(frozen=True)
class Property:
    name: str
    type: str
    descriptor_json: str


@dataclass(frozen=True)
class Identity:
    strategy: str
    namespace: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class NodeType:
    id: str
    owner: str
    labels: tuple[str, ...]
    identity: Identity
    properties: tuple[Property, ...]


@dataclass(frozen=True)
class RelationshipType:
    id: str
    type: str
    from_node: str
    to_node: str
    identity: Identity
    properties: tuple[Property, ...]
    cardinality_json: str


@dataclass(frozen=True)
class MappingPlan:
    id: str
    owner: str
    dataset: str
    instructions_json: str


@dataclass(frozen=True)
class Asset:
    path: str
    raw: bytes


@dataclass(frozen=True)
class CompiledModel:
    nodes: tuple[NodeType, ...]
    relationships: tuple[RelationshipType, ...]
    mappings: tuple[MappingPlan, ...]
    model_json: str
    source_map_json: str
    roots: tuple[tuple[str, str], ...]
    assets: tuple[Asset, ...]
    locked: bool
    semantic_digest: str
    entrypoints: tuple[tuple[str, str], ...]
    modules_json: str
    content_digest: str

    def report(self):
        return {
            "valid": True,
            "phase": "compile",
            "ir_version": "ngm-preview-ir/v1alpha1",
            "locked": self.locked,
            "release_ready": False,
            "semantic_digest": self.semantic_digest,
            "definitions": {
                "nodes": len(self.nodes),
                "relationships": len(self.relationships),
                "mappings": len(self.mappings),
            },
            "unpopulated_nodes": sorted(
                set(n.id for n in self.nodes)
                - {
                    emission["node"]
                    for plan in self.mappings
                    for emission in json.loads(plan.instructions_json)["nodes"].values()
                    if emission["node"].split("::")[0] == plan.owner
                }
            ),
            "source_map": json.loads(self.source_map_json),
        }


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def compile_model(path, *, locked=False, cache=None, lockfile=None):
    path = Path(path)
    try:
        root = Root(path.absolute().parent.resolve())
    except (OSError, RuntimeError) as exc:
        raise ProjectError(
            "FILE_UNAVAILABLE", "Model directory cannot be resolved", path.name
        ) from exc
    initial = Reader().document(root, path.name, Document({}, path.name, {(): (1, 1)}), ())
    kind = initial.data.get("kind") if isinstance(initial.data, dict) else None
    if kind == "GraphModel":
        if locked:
            initial.fail("FLAT_LOCK_UNSUPPORTED", (), "Locked compilation requires a GraphProject")
        loader = FlatLoader(path)
        project = loader.load()
    else:
        if locked:
            from .module_lock import locked_loader

            loader, project = locked_loader(
                path, cache or path.absolute().parent.resolve() / ".graph-engine/cache", lockfile
            )
        else:
            loader = Loader(path)
            project = loader.load()
    model = project.model

    # Compile-time checking of literal values and transform chains with known intermediate types.
    def expression(value, definition, at):
        if not isinstance(value, dict):
            return
        if "path" in value or "literal" in value:
            steps = value.get("transforms", [])
            previous = None
            for index, step in enumerate(steps):
                if previous in {"integer", "boolean"} and step["op"] not in {previous}:
                    definition.fail(
                        "TRANSFORM_TYPE",
                        (*at, "transforms", index),
                        "Transform input type is incompatible",
                    )
                previous = step["op"]
            if "literal" in value:
                try:
                    evaluate(value, {})
                except ValueFault:
                    definition.fail(
                        "TRANSFORM_INVALID", at, "Literal transform has an invalid value or type"
                    )
            return
        for name, child in value.items():
            if isinstance(child, dict):
                expression(child, definition, (*at, name))

    for definition in loader.definitions["mappings"].values():
        expression(definition.data, definition, ())

    def identity(data):
        return Identity(data["strategy"], data.get("namespace", ""), tuple(data.get("fields", [])))

    def properties(data):
        return tuple(
            Property(name, value["type"], canonical(value)) for name, value in sorted(data.items())
        )

    nodes = tuple(
        NodeType(
            name,
            name.split("::")[0],
            tuple(sorted(value["labels"])),
            identity(value["identity"]),
            properties(value["properties"]),
        )
        for name, value in sorted(model["nodes"].items())
    )
    relationships = tuple(
        RelationshipType(
            name,
            value["type"],
            value["from"],
            value["to"],
            identity(value["identity"]),
            properties(value["properties"]),
            canonical(value["cardinality"]),
        )
        for name, value in sorted(model["relationships"].items())
    )
    mappings = tuple(
        MappingPlan(name, name.split("::")[0], value["dataset"], canonical(value))
        for name, value in sorted(model["mappings"].items())
    )
    semantic = copy.deepcopy(model)
    for dataset_id, dataset in semantic["datasets"].items():
        module = loader.modules[dataset_id.split("::")[0]]
        query = loader.reader.read(module.root, dataset.pop("query"), module.document, ())
        dataset["query_sha256"] = hashlib.sha256(query).hexdigest()
    source_map = copy.deepcopy(project.source_map)

    def property_location(definition, parts=()):
        original = (definition.local_id, *parts)
        nearest = original
        while nearest not in definition.document.locations and nearest:
            nearest = nearest[:-1]
        line, column = definition.document.locations.get(nearest, (1, 1))
        return {
            "file": definition.document.file,
            "path": pointer((*definition.document.path_prefix, *original)),
            "line": line,
            "column": column,
            "module": definition.module,
        }

    for section in ("nodes", "relationships"):
        for name, definition in loader.definitions[section].items():
            for prop in definition.data["properties"]:
                if section == "nodes" and model["property_owners"][name][prop] != definition.module:
                    continue
                source_map[f"properties/{section}/{name}/{prop}"] = property_location(
                    definition, ("properties", prop)
                )
    for owner, module in loader.modules.items():
        for extension_id, extension in module.definitions["property_extensions"].items():
            source_map[f"property_extensions/{owner}::{extension_id}"] = property_location(
                extension
            )
            target = loader.reference(extension, "nodes", extension.data["target"], ("target",))
            for prop in extension.data["properties"]:
                source_map[f"properties/nodes/{target}/{prop}"] = property_location(
                    extension, ("properties", prop)
                )
    return CompiledModel(
        nodes,
        relationships,
        mappings,
        canonical(model),
        canonical(source_map),
        tuple(
            (name, module.root.name("marker").removesuffix("marker"))
            for name, module in sorted(loader.modules.items())
        ),
        tuple(Asset(name, raw) for name, raw in sorted(loader.reader.snapshots.values())),
        project.locked,
        _digest({"ir_version": "ngm-preview-ir/v1alpha1", "model": semantic}),
        tuple(
            [("@project", loader.document.file)]
            + [(name, module.document.file) for name, module in sorted(loader.modules.items())]
        ),
        canonical(project.modules),
        project.content_digest,
    )
