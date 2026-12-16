"""DOTS v2 ordered evidence envelope. Structural checks never authorize READY."""
from __future__ import annotations

import hashlib
import json
import re

from .dots import asset_id, require, status


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _hash(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "invalid SHA-256")


def source_id(source, game_id, build_id):
    require(isinstance(source, dict) and source.get("game_id") == game_id
            and source.get("build_id") == build_id, "wrong source scope")
    _hash(build_id)
    return asset_id(source, source.get("media_id"))


def validate_job(job, game_id, build_id):
    require(isinstance(job, dict) and job.get("schema") == "gdatb.job.v2"
            and job.get("game_id") == game_id and job.get("build_id") == build_id,
            "wrong job scope")
    require(job.get("kind") in ("texture", "material", "static", "rig", "scene"), "unknown lane")
    require(isinstance(job.get("recipe_version"), str) and job["recipe_version"].strip(), "recipe")
    require("slot" in job and (job["slot"] is None or
            (type(job["slot"]) is int and job["slot"] >= 0)), "invalid slot")
    source_id(job.get("owner"), game_id, build_id)
    if job.get("renderer") is not None or job["kind"] in ("material", "static"):
        source_id(job.get("renderer"), game_id, build_id)
    deps = job.get("dependencies")
    require(isinstance(deps, list) and deps, "empty dependencies")
    for dep in deps:
        require(isinstance(dep, dict) and isinstance(dep.get("role"), str)
                and dep["role"].strip() and dep.get("id") == source_id(dep.get("source"), game_id, build_id),
                "wrong dependency")
        _hash(dep.get("sha256"))
    require(job.get("dependency_sha256") == digest(deps), "changed ordered dependencies")
    return digest(job)


def validate(job, receipt, game_id, build_id):
    expected = validate_job(job, game_id, build_id)
    require(isinstance(receipt, dict) and receipt.get("schema") == "gdatb.receipt.v2"
            and receipt.get("job_sha256") == expected
            and receipt.get("runtime_verified") is False, "wrong worker receipt")
    state = status(receipt.get("status"))
    require(state == receipt["status"] and state != "READY"
            and isinstance(receipt.get("reason"), str) and receipt["reason"].strip(),
            "invalid worker outcome")
    evidence = receipt.get("evidence")
    require(isinstance(evidence, dict), "missing evidence")
    if state == "PREVIEW":
        _hash(receipt.get("sha256"))
        require(evidence, "empty preview evidence")
    else:
        require(receipt.get("sha256") is None, "non-preview output")
    for key, value in evidence.items():
        require(isinstance(key, str) and key.strip(), "empty evidence key")
        _hash(value)
    return receipt
