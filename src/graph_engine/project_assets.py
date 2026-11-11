"""Read the declared query/documentation/test file closure; never execute queries or tests."""

import hashlib

from .schemas import validator


def load_assets(loader):
    # Import here to keep file reading separate from the composition implementation.
    from .project import structural

    reader = loader.reader

    def document(root, path, origin, location, kind):
        loaded = reader.document(root, path, origin, location)
        structural(loaded, validator(kind))
        return loaded

    def dataset(root, path, origin, location):
        loaded = document(root, path, origin, location, "GraphDataset")
        for alias, data in loaded.data["datasets"].items():
            if "source_schema_file" in data:
                at = ("datasets", alias)
                raw = reader.read(
                    root, data["source_schema_file"], loaded, (*at, "source_schema_file")
                )
                if (
                    "source_schema_sha256" in data
                    and hashlib.sha256(raw).hexdigest() != data["source_schema_sha256"]
                ):
                    loaded.fail(
                        "DATASET_HASH_MISMATCH",
                        (*at, "source_schema_sha256"),
                        "Stored source schema differs from its manifest hash",
                    )
            for index, entry in enumerate(data["files"]):
                at = ("datasets", alias, "files", index)
                raw = reader.read(root, entry["path"], loaded, (*at, "path"))
                if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                    loaded.fail(
                        "DATASET_HASH_MISMATCH",
                        (*at, "sha256"),
                        "Stored dataset file differs from its manifest hash",
                    )

    def suite(root, path, origin, location):
        loaded = document(root, path, origin, location, "GraphTestSuite")
        # The suite's model pointer is a file reference, not authority to select extra modules.
        reader.read(root, loaded.data["model"], loaded, ("model",))
        for alias, manifest in sorted(loaded.data["datasets"].items()):
            dataset(root, manifest, loaded, ("datasets", alias))
        seen = set()
        for index, case in enumerate(loaded.data["cases"]):
            at = ("cases", index)
            if case["id"] in seen:
                loaded.fail("CASE_DUPLICATE", (*at, "id"), "Case IDs must be unique within a suite")
            seen.add(case["id"])
            if case["dataset"] not in loaded.data["datasets"]:
                loaded.fail(
                    "TEST_DATASET_UNRESOLVED",
                    (*at, "dataset"),
                    "Case references an undeclared dataset",
                )
            expected = case["expect"]
            if "graph" in expected:
                document(
                    root,
                    expected["graph"]["path"],
                    loaded,
                    (*at, "expect", "graph", "path"),
                    "ExpectedGraph",
                )
            for assertion_index, assertion in enumerate(expected.get("assertions", [])):
                if assertion["kind"] == "query_result":
                    for field in ("query", "expected"):
                        reader.read(
                            root,
                            assertion[field],
                            loaded,
                            (*at, "expect", "assertions", assertion_index, field),
                        )

    for definition in loader.definitions["datasets"].values():
        reader.read(
            loader.modules[definition.module].root,
            definition.data["query"],
            definition.document,
            (definition.local_id, "query"),
        )
    owners = [(loader.root, loader.document)] + [
        (module.root, module.document) for module in loader.modules.values()
    ]
    for root, manifest in owners:
        for index, path in enumerate(manifest.data.get("documentation", {}).get("include", [])):
            reader.read(root, path, manifest, ("documentation", "include", index))
        for index, path in enumerate(manifest.data.get("testing", {}).get("suites", [])):
            suite(root, path, manifest, ("testing", "suites", index))
