"""Load and validate an explicit modular draft without changing its sources or lock."""

import copy
import csv
import hashlib
import json
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from importlib import metadata
from pathlib import Path, PurePosixPath

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from . import __version__
from .project_files import Document, ProjectError, Reader, Root, relative_path
from .schemas import SECTIONS, fragment_validator, validator

MAX_DEFINITIONS = 4096


def structural(document, schema):
    error = next(schema.iter_errors(document.data), None)
    if error is not None:
        document.fail(
            "SCHEMA_INVALID", tuple(error.absolute_path), f"Constraint failed: {error.validator}"
        )


def version(value, document, path):
    try:
        return Version(value)
    except (ValueError, TypeError):
        document.fail("VERSION_INVALID", path, "Expected a PEP 440 version")


def compatible(requirement, actual, document, path, code):
    try:
        specifiers = SpecifierSet(requirement)
        if not str(specifiers) or any(item.operator == "===" for item in specifiers):
            raise InvalidSpecifier()
        # Explicitly opt into prereleases only when the range names one, across packaging versions.
        accepted = specifiers.contains(actual, prereleases=bool(specifiers.prereleases))
    except (ValueError, TypeError):
        document.fail(
            "VERSION_RANGE_INVALID",
            path,
            "Expected a nonempty PEP 440 range; arbitrary equality is unsupported",
        )
    if not accepted:
        document.fail(code, path, f"Selected version {actual} does not satisfy the declared range")


@dataclass
class Definition:
    module: str
    local_id: str
    data: dict
    document: Document

    def fail(self, code, path, message):
        self.document.fail(code, (self.local_id, *path), message)


@dataclass
class Module:
    document: Document
    root: Root
    origin: dict
    definitions: dict = dataclass_field(
        default_factory=lambda: {section: {} for section in (*SECTIONS, "property_extensions")}
    )

    @property
    def id(self):
        return self.document.data["metadata"]["id"]


@dataclass
class Project:
    """Validated composition, not executable IR or release/lock evidence."""

    model: dict
    modules: list
    files: list
    source_map: dict
    content_digest: str
    model_digest: str
    metadata: dict
    locked: bool = False

    def report(self):
        return {
            "valid": True,
            "phase": "composition",
            "engine_version": __version__,
            "project": self.metadata,
            "locked": self.locked,
            "release_ready": False,
            "modules": self.modules,
            "definitions": {key: len(self.model[key]) for key in SECTIONS},
            "files": self.files,
            "content_digest": self.content_digest,
            "model_digest": self.model_digest,
            "diagnostics": [],
            "not_checked": ([] if self.locked else ["lock_cache"])
            + [
                "graphql_compatibility",
                "expression_types",
                "fixture_outcomes",
                "neo4j",
            ],
        }


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


class Loader:
    def __init__(self, path, document_kind="GraphProject"):
        path = Path(path).absolute()
        try:
            self.root = Root(path.parent.resolve())
        except (OSError, RuntimeError) as exc:
            raise ProjectError(
                "FILE_UNAVAILABLE", "Project directory cannot be resolved", path.name
            ) from exc
        self.reader = Reader()
        initial = Document({}, path.name, {(): (1, 1)})
        self.document = self.reader.document(self.root, path.name, initial, ())
        structural(self.document, validator(document_kind))
        self.modules = {}
        self.definitions = {section: {} for section in SECTIONS}
        self.property_owners = {}
        self.writers = {}
        self.module_origins = {}

    def load(self):
        project = self.document.data
        version(project["metadata"]["version"], self.document, ("metadata", "version"))
        compatible(
            project["requires"]["engine"],
            Version(__version__),
            self.document,
            ("requires", "engine"),
            "ENGINE_VERSION_CONFLICT",
        )
        if "lockfile" in project:
            try:
                relative_path(project["lockfile"])
            except ValueError as exc:
                self.document.fail("PATH_INVALID", ("lockfile",), str(exc))
        for index, entry in sorted(enumerate(project["modules"]), key=lambda pair: pair[1]["id"]):
            self.load_module(entry, index)
        order = self.dependencies()
        for module_id in order:
            self.load_definitions(self.modules[module_id])
        self.check_exports()
        self.qualify_references()
        self.extend_properties()
        self.check_definitions()
        self.check_mappings()
        self.check_views()
        self.assets()
        model = {
            section: {key: value.data for key, value in sorted(values.items())}
            for section, values in self.definitions.items()
        }
        model.update(
            sources=project["sources"], sync=project["sync"], property_owners=self.property_owners
        )
        modules = [
            {
                "id": key,
                "version": self.modules[key].document.data["metadata"]["version"],
                "origin": self.modules[key].origin,
                "requires": self.modules[key].document.data["requires"]["modules"],
            }
            for key in sorted(self.modules)
        ]
        source_map = {}
        for section, values in self.definitions.items():
            for key, definition in sorted(values.items()):
                line, column = definition.document.locations[(definition.local_id,)]
                source_map[f"{section}/{key}"] = {
                    "file": definition.document.file,
                    "path": "/" + "/".join((*definition.document.path_prefix, definition.local_id)),
                    "line": line,
                    "column": column,
                    "module": definition.module,
                }
        files = self.reader.file_manifest()
        return Project(
            model,
            modules,
            files,
            source_map,
            _digest({"modules": modules, "files": files}),
            _digest(model),
            copy.deepcopy(project["metadata"]),
        )

    def load_module(self, entry, index):
        path = ("modules", index)
        if entry["id"] in self.modules:
            self.document.fail(
                "MODULE_DUPLICATE", (*path, "id"), "Each module ID must be selected exactly once"
            )
        if entry["id"] in self.module_origins:
            origin = self.module_origins[entry["id"]]
            if "path" in entry:
                matches = origin == {"kind": "local", "path": entry["path"]}
            else:
                matches = (
                    origin["kind"] == "distribution"
                    and origin.get("distribution") == canonicalize_name(entry["distribution"])
                    and origin.get("resource") == entry["resource"]
                )
                if matches:
                    compatible(
                        entry["version"],
                        version(origin["version"], self.document, path),
                        self.document,
                        path,
                        "DISTRIBUTION_VERSION_CONFLICT",
                    )
            if not matches:
                self.document.fail(
                    "LOCK_MODULE_MISMATCH", path, "Locked origin differs from selection"
                )
            if origin["kind"] == "local":
                root, manifest = self.root, origin["path"]
            else:
                root = Root(self.root.base, label=f"distribution:{origin['distribution']}/")
                manifest = origin["resource"]
        elif "path" in entry:
            root, manifest = self.root, entry["path"]
            origin = {"kind": "local", "path": manifest}
        else:
            name = canonicalize_name(entry["distribution"])
            try:
                distribution = metadata.distribution(name)
            except metadata.PackageNotFoundError:
                self.document.fail(
                    "DISTRIBUTION_MISSING",
                    (*path, "distribution"),
                    "Selected data-pack distribution is not installed",
                )
            try:
                installed_version = distribution.version
                entries = distribution.files
            except (OSError, KeyError, TypeError, ValueError, csv.Error):
                self.document.fail(
                    "DISTRIBUTION_METADATA_INVALID",
                    path,
                    "Installed distribution metadata cannot be read",
                )
            actual = version(installed_version, self.document, (*path, "version"))
            compatible(
                entry["version"],
                actual,
                self.document,
                (*path, "version"),
                "DISTRIBUTION_VERSION_CONFLICT",
            )
            if entries is None:
                self.document.fail(
                    "DISTRIBUTION_MANIFEST_MISSING",
                    path,
                    "The installed distribution has no file manifest",
                )
            try:
                base = Path(distribution.locate_file("")).resolve(strict=True)
            except (OSError, TypeError):
                self.document.fail(
                    "DISTRIBUTION_UNSUPPORTED",
                    path,
                    "Only unpacked filesystem distributions are supported",
                )
            root = Root(
                base,
                label=f"distribution:{name}/",
                allowed=frozenset(str(item) for item in entries),
            )
            manifest = entry["resource"]
            origin = {
                "kind": "distribution",
                "distribution": name,
                "version": str(actual),
                "resource": manifest,
            }
        document = self.reader.document(root, manifest, self.document, path)
        structural(document, validator("GraphModule"))
        if document.data["metadata"]["id"] != entry["id"]:
            document.fail(
                "MODULE_ID_MISMATCH",
                ("metadata", "id"),
                "Manifest ID differs from its project selection",
            )
        version(document.data["metadata"]["version"], document, ("metadata", "version"))
        compatible(
            document.data["requires"]["engine"],
            Version(__version__),
            document,
            ("requires", "engine"),
            "ENGINE_VERSION_CONFLICT",
        )
        self.modules[entry["id"]] = Module(
            document, root.child(PurePosixPath(manifest).parent), origin
        )

    def dependencies(self):
        for key, module in sorted(self.modules.items()):
            document = module.document
            for source in document.data["requires"]["sources"]:
                if source not in self.document.data["sources"]:
                    document.fail(
                        "SOURCE_UNDECLARED",
                        ("requires", "sources"),
                        f"Source {source} is not declared by the project",
                    )
            for dependency, requirement in sorted(document.data["requires"]["modules"].items()):
                if dependency not in self.modules:
                    document.fail(
                        "MODULE_MISSING",
                        ("requires", "modules", dependency),
                        "Dependency must be explicitly selected by the project",
                    )
                actual = Version(self.modules[dependency].document.data["metadata"]["version"])
                compatible(
                    requirement,
                    actual,
                    document,
                    ("requires", "modules", dependency),
                    "MODULE_VERSION_CONFLICT",
                )
        order, active, complete = [], set(), set()

        def visit(key):
            if key in active:
                self.modules[key].document.fail(
                    "MODULE_CYCLE", ("requires", "modules"), "Module dependencies contain a cycle"
                )
            if key in complete:
                return
            active.add(key)
            for dependency in sorted(self.modules[key].document.data["requires"]["modules"]):
                visit(dependency)
            active.remove(key)
            complete.add(key)
            order.append(key)

        for key in sorted(self.modules):
            visit(key)
        return order

    def load_definitions(self, module):
        seen = set()
        for section, paths in sorted(module.document.data["files"].items()):
            for index, path in sorted(enumerate(paths), key=lambda pair: pair[1]):
                if path in seen:
                    module.document.fail(
                        "FILE_DUPLICATE",
                        ("files", section, index),
                        "A fragment cannot serve multiple file sections",
                    )
                seen.add(path)
                document = self.reader.document(
                    module.root, path, module.document, ("files", section, index)
                )
                structural(document, fragment_validator(section))
                for local_id, value in sorted(document.data.items()):
                    if local_id in module.definitions[section]:
                        document.fail(
                            "DEFINITION_DUPLICATE",
                            (local_id,),
                            "Definition is declared in more than one fragment",
                        )
                    definition = Definition(module.id, local_id, copy.deepcopy(value), document)
                    module.definitions[section][local_id] = definition
                    if section in SECTIONS:
                        self.definitions[section][f"{module.id}::{local_id}"] = definition
                    if (
                        sum(
                            len(values)
                            for mod in self.modules.values()
                            for values in mod.definitions.values()
                        )
                        > MAX_DEFINITIONS
                    ):
                        document.fail(
                            "PROJECT_LIMIT",
                            (local_id,),
                            "Project exceeds the 4,096-definition limit",
                        )

    def check_exports(self):
        for module in self.modules.values():
            for section, names in module.document.data["exports"].items():
                for index, name in enumerate(names):
                    if name not in module.definitions[section]:
                        module.document.fail(
                            "EXPORT_UNRESOLVED",
                            ("exports", section, index),
                            "Export does not name an owned definition",
                        )
            for index, name in enumerate(
                module.document.data.get("extension_points", {}).get("node_properties", [])
            ):
                if name not in module.document.data["exports"].get("nodes", []):
                    module.document.fail(
                        "EXTENSION_NOT_ALLOWED",
                        ("extension_points", "node_properties", index),
                        "An extension point must name an exported node",
                    )

    def reference(self, definition, section, value, path):
        owner, local_id = value.split("::") if "::" in value else (definition.module, value)
        qualified = f"{owner}::{local_id}"
        module = self.modules[definition.module]
        if owner != definition.module:
            if owner not in module.document.data["requires"]["modules"]:
                definition.fail(
                    "MODULE_DEPENDENCY_UNDECLARED",
                    path,
                    f"Reference requires a direct dependency on {owner}",
                )
            if local_id not in self.modules[owner].document.data["exports"].get(section, []):
                definition.fail(
                    "MODULE_NOT_EXPORTED", path, f"Definition is private to module {owner}"
                )
        if qualified not in self.definitions[section]:
            definition.fail(
                "REFERENCE_UNRESOLVED", path, f"No {section} definition named {qualified}"
            )
        return qualified

    def qualify_references(self):
        for definition in self.definitions["relationships"].values():
            for endpoint in ("from", "to"):
                definition.data[endpoint] = self.reference(
                    definition, "nodes", definition.data[endpoint], (endpoint,)
                )
        for definition in self.definitions["mappings"].values():
            definition.data["dataset"] = self.reference(
                definition, "datasets", definition.data["dataset"], ("dataset",)
            )
            for section, field in (("nodes", "node"), ("relationships", "relationship")):
                for alias, emission in definition.data[section].items():
                    emission[field] = self.reference(
                        definition, section, emission[field], (section, alias, field)
                    )
                    if section == "relationships":
                        for side in ("from", "to"):
                            endpoint = emission[side]
                            if "node" in endpoint:
                                endpoint["node"] = self.reference(
                                    definition,
                                    "nodes",
                                    endpoint["node"],
                                    (section, alias, side, "node"),
                                )
        for definition in self.definitions["views"].values():
            for section in ("nodes", "relationships"):
                definition.data[section] = [
                    self.reference(definition, section, value, (section, index))
                    for index, value in enumerate(definition.data[section])
                ]

    def extend_properties(self):
        for key, definition in self.definitions["nodes"].items():
            self.property_owners[key] = {
                name: definition.module for name in definition.data["properties"]
            }
        for module in self.modules.values():
            for extension in module.definitions["property_extensions"].values():
                target = self.reference(extension, "nodes", extension.data["target"], ("target",))
                owner, name = target.split("::")
                if owner == module.id or name not in self.modules[owner].document.data.get(
                    "extension_points", {}
                ).get("node_properties", []):
                    extension.fail(
                        "EXTENSION_NOT_ALLOWED",
                        ("target",),
                        "Target has not granted this external property extension",
                    )
                properties = self.definitions["nodes"][target].data["properties"]
                for property_name, descriptor in extension.data["properties"].items():
                    path = ("properties", property_name)
                    if not property_name.startswith(f"{module.id}_") or descriptor.get(
                        "required", False
                    ):
                        extension.fail(
                            "EXTENSION_NOT_ALLOWED",
                            path,
                            "Added properties must be optional and prefixed with the extending module ID",
                        )
                    if property_name in properties:
                        extension.fail(
                            "PROPERTY_OWNER_CONFLICT",
                            path,
                            "An extension cannot replace an existing property",
                        )
                    properties[property_name] = descriptor
                    self.property_owners[target][property_name] = module.id

    def source(self, definition, value, path):
        if value not in self.modules[definition.module].document.data["requires"]["sources"]:
            definition.fail(
                "SOURCE_UNDECLARED",
                path,
                "Source must be declared in the module's requires.sources",
            )

    def check_definitions(self):
        namespaces = {}
        if not self.definitions["nodes"]:
            self.document.fail(
                "MODEL_EMPTY", ("modules",), "A modular project must define at least one node type"
            )
        for key, definition in self.definitions["nodes"].items():
            namespace = definition.data["identity"]["namespace"]
            if not namespace.strip() or namespace != namespace.strip():
                definition.fail(
                    "IDENTITY_NAMESPACE_INVALID",
                    ("identity", "namespace"),
                    "Identity namespaces must be nonempty and trimmed",
                )
            if namespace in namespaces:
                definition.fail(
                    "IDENTITY_NAMESPACE_CONFLICT",
                    ("identity", "namespace"),
                    f"Namespace is already owned by {namespaces[namespace]}",
                )
            namespaces[namespace] = key
        for definition in self.definitions["relationships"].values():
            for direction, bounds in definition.data["cardinality"].items():
                if bounds["max"] is not None and bounds["min"] > bounds["max"]:
                    definition.fail(
                        "CARDINALITY_INVALID",
                        ("cardinality", direction),
                        "Minimum cannot exceed maximum",
                    )
        for section in ("nodes", "relationships"):
            for definition in self.definitions[section].values():
                for name, descriptor in definition.data["properties"].items():
                    if descriptor.get("required") and (
                        descriptor.get("on_missing") not in {None, "error"}
                        or descriptor.get("on_null") not in {None, "error"}
                    ):
                        definition.fail(
                            "PROPERTY_POLICY_CONFLICT",
                            ("properties", name),
                            "Required properties cannot preserve missing or null values or remove nulls",
                        )
        for definition in self.definitions["datasets"].values():
            self.source(definition, definition.data["source"], ("source",))
            pagination = definition.data["pagination"]
            names = {pagination["limit_variable"], pagination["offset_variable"]}
            if len(names) != 2 or names.intersection(definition.data["variables"]):
                definition.fail(
                    "PAGINATION_CONFLICT",
                    ("pagination",),
                    "Pagination variables must be distinct and absent from fixed variables",
                )

    def identity(self, definition, target, expressions, path, source=None):
        identity = target.data["identity"]
        expected = (
            {"id"} if identity["strategy"] == "source_record" else set(identity.get("fields", []))
        )
        if set(expressions) != expected:
            definition.fail(
                "IDENTITY_SHAPE", path, "Mapping identity fields do not match the definition"
            )
        if source is not None and identity["strategy"] != "source_record":
            definition.fail(
                "SOURCE_OVERRIDE_INVALID",
                path,
                "Only source-record identities can override their source",
            )

    def check_mappings(self):
        from .project_semantics import check_mapping

        for key, definition in self.definitions["mappings"].items():
            check_mapping(self, key, definition)

    def check_views(self):
        for definition in self.definitions["views"].values():
            nodes, relationships = definition.data["nodes"], definition.data["relationships"]
            if len(nodes) != len(set(nodes)) or len(relationships) != len(set(relationships)):
                definition.fail(
                    "VIEW_DUPLICATE",
                    (),
                    "Qualified and local aliases must not select the same definition twice",
                )
            if len(nodes) > definition.data["max_nodes"]:
                definition.fail(
                    "VIEW_LIMIT",
                    ("max_nodes",),
                    "View includes more nodes than its explicit budget",
                )
            for index, relationship in enumerate(relationships):
                edge = self.definitions["relationships"][relationship].data
                if edge["from"] not in nodes or edge["to"] not in nodes:
                    definition.fail(
                        "VIEW_ENDPOINT_MISSING",
                        ("relationships", index),
                        "Both relationship endpoints must be included in the view",
                    )

    def assets(self):
        from .project_assets import load_assets

        load_assets(self)


def load_project(path: Path) -> Project:
    return Loader(path).load()
