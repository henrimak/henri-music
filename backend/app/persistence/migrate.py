from __future__ import annotations

from typing import Any


def migrate_document(doc: dict[str, Any], target_version: int = 1) -> dict[str, Any]:
    """Upgrade a JSON document to target schema_version."""
    version = int(doc.get("schema_version", 0))
    while version < target_version:
        if version == 0:
            doc = _migrate_v0_to_v1(doc)
            version = 1
        else:
            raise ValueError(f"Unsupported schema_version {version}")
    doc["schema_version"] = target_version
    return doc


def _migrate_v0_to_v1(doc: dict[str, Any]) -> dict[str, Any]:
    doc = dict(doc)
    doc["schema_version"] = 1
    return doc
