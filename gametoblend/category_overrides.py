"""Read explicit 3D asset categories keyed only by stable source IDs."""
import json
import os
import re
import stat
from pathlib import Path

from .common import SORTABLE_3D_CATEGORIES

_MAX_BYTES = 1024 * 1024
_STABLE_ID = re.compile(r"[0-9a-f]{24}")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def load_category_overrides(path: str | Path | None) -> dict[str, str]:
    """Load an optional bounded, strict UTF-8 JSON object."""
    if path is None:
        return {}
    path = Path(path)
    prefix = f"Category override file {str(path)!r}"
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"{prefix} must be a regular file")
    # Check the opened file as well in case the path changed after stat.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"{prefix} must be a regular file")
        payload = stream.read(_MAX_BYTES + 1)
    if len(payload) > _MAX_BYTES:
        raise ValueError(f"{prefix} is too large (maximum {_MAX_BYTES} bytes)")
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{prefix} must be UTF-8: {exc}") from exc
    try:
        mappings = json.loads(text, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{prefix} contains invalid JSON: {exc}") from exc
    if not isinstance(mappings, dict):
        raise ValueError(f"{prefix} must be a JSON object mapping stable IDs to categories")
    for asset_id, category in mappings.items():
        if not _STABLE_ID.fullmatch(asset_id):
            raise ValueError(f"{prefix} has an invalid stable ID {asset_id!r}; expected 24 lowercase hex digits")
        if not isinstance(category, str) or category not in SORTABLE_3D_CATEGORIES:
            raise ValueError(f"{prefix} has an invalid category for {asset_id!r}; use {', '.join(SORTABLE_3D_CATEGORIES)}")
    return mappings
