"""Static mapping ownership, endpoint, identity-shape, and expression-root checks."""


def check_mapping(loader, mapping_id, definition):
    mapping = definition.data
    dataset = loader.definitions["datasets"][mapping["dataset"]]
    loader.source(definition, dataset.data["source"], ("dataset",))
    aliases = {"row"}
    for index, expansion in enumerate(mapping.get("for_each", [])):
        path = ("for_each", index)
        if expansion["as"] in aliases:
            definition.fail(
                "EXPANSION_ALIAS_CONFLICT",
                (*path, "as"),
                "Expansion aliases must be unique and cannot shadow row",
            )
        if expansion["path"].split(".")[0] not in aliases:
            definition.fail(
                "EXPRESSION_ROOT_UNRESOLVED",
                (*path, "path"),
                "Expansion path must start at row or a previously bound alias",
            )
        aliases.add(expansion["as"])

    def expression(value, path):
        if "path" in value and value["path"].split(".")[0] not in aliases:
            definition.fail(
                "EXPRESSION_ROOT_UNRESOLVED", (*path, "path"), "Expression path has no bound root"
            )

    def expressions(values, path):
        for name, value in values.items():
            expression(value, (*path, name))

    def emission(target, value, section, path):
        loader.identity(
            definition, target, value.get("identity", {}), (*path, "identity"), value.get("source")
        )
        if "source" in value:
            loader.source(definition, value["source"], (*path, "source"))
        properties = target.data["properties"]
        qualified = value["node" if section == "nodes" else "relationship"]
        for name in value["properties"]:
            if name not in properties:
                definition.fail(
                    "PROPERTY_UNDECLARED",
                    (*path, "properties", name),
                    "Property is not declared by the target definition",
                )
            owner = loader.property_owners[qualified][name] if section == "nodes" else target.module
            if owner != definition.module:
                definition.fail(
                    "PROPERTY_OWNER_CONFLICT",
                    (*path, "properties", name),
                    f"Property is owned by module {owner}",
                )
            writer_key = (section, qualified, name)
            previous = loader.writers.setdefault(writer_key, mapping_id)
            if previous != mapping_id:
                definition.fail(
                    "PROPERTY_WRITER_CONFLICT",
                    (*path, "properties", name),
                    f"Property already has writer {previous}",
                )
        if target.module != definition.module:
            if (
                section != "nodes"
                or definition.module not in loader.property_owners[qualified].values()
            ):
                definition.fail(
                    "PROPERTY_OWNER_CONFLICT",
                    path,
                    "External definitions are references unless the owner grants a property extension",
                )
            if not value["properties"]:
                definition.fail(
                    "EXTENSION_EMPTY",
                    path,
                    "An external node augmentation must write an owned extension property",
                )
        expressions(value.get("identity", {}), (*path, "identity"))
        expressions(value["properties"], (*path, "properties"))
        if "when_present" in value:
            expression(value["when_present"], (*path, "when_present"))

    for alias, node in mapping["nodes"].items():
        emission(loader.definitions["nodes"][node["node"]], node, "nodes", ("nodes", alias))
    for alias, relationship in mapping["relationships"].items():
        path = ("relationships", alias)
        target = loader.definitions["relationships"][relationship["relationship"]]
        if target.data["fact"] == "derived":
            definition.fail(
                "DERIVED_WRITER_UNSUPPORTED",
                (*path, "relationship"),
                "Derived relationships are documentation-only",
            )
        emission(target, relationship, "relationships", path)
        for side in ("from", "to"):
            endpoint = relationship[side]
            if "local" in endpoint:
                local = mapping["nodes"].get(endpoint["local"])
                if local is None:
                    definition.fail(
                        "ENDPOINT_UNRESOLVED",
                        (*path, side, "local"),
                        "Endpoint does not name a node emitted by this mapping",
                    )
                actual = local["node"]
                if "when_present" in local and "when_present" not in relationship:
                    definition.fail(
                        "OPTIONAL_ENDPOINT_UNGUARDED",
                        (*path, side),
                        "A relationship using a conditional node must also declare when_present",
                    )
            else:
                actual = endpoint["node"]
                loader.identity(
                    definition,
                    loader.definitions["nodes"][actual],
                    endpoint["identity"],
                    (*path, side, "identity"),
                    endpoint.get("source"),
                )
                if "source" in endpoint:
                    loader.source(definition, endpoint["source"], (*path, side, "source"))
                expressions(endpoint["identity"], (*path, side, "identity"))
            if actual != target.data[side]:
                definition.fail(
                    "ENDPOINT_TYPE_MISMATCH",
                    (*path, side),
                    "Endpoint node type differs from the relationship definition",
                )
