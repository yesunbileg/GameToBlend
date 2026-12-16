"""Typed source evidence for independent static roots. No worker promotion."""
from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile

from . import dots, scenes
from .dots import require
from .dots_v2 import digest
from .library_gate import BUILD, GAME, hex_id


def _zero(values, size):
    return (isinstance(values, list) and len(values) == size
            and all(type(v) is int and v == 0 for v in values))


def _prefab(record, reasons):
    root = record["root"]
    require(not record["ancestors"] and root["parent_id"] is None
            and record["shader_sha256"] == scenes.DIFFUSE and len(record["material_ids"]) == 1,
            "not an isolated diffuse prefab")
    hex_id(record["shader_id"])
    hex_id(record["material_sha256"])
    p = record["main_tex"]
    require(type(p["file_id"]) is int and p["file_id"] >= 0 and isinstance(p["path_id"], str),
            "invalid texture PPtr")
    if (p["file_id"], p["path_id"]) == (0, "0"):
        require(record["texture_id"] is None and record["texture"] is None, "invented texture")
        reasons.add("authored null _MainTex")
        return
    image = record["texture"]
    require(isinstance(image, dict) and image["path_id"] == p["path_id"]
            and dots.asset_id(dict(image, game_id=record["game_id"], build_id=record["build_id"]))
            == hex_id(record["texture_id"]), "unresolved or changed non-null texture")
    for name in ("sha256", "payload_sha256"):
        hex_id(image[name])
    if any(type(image.get(k)) is not int or image[k] < 1 for k in ("width", "height", "mips")):
        reasons.add("missing texture data")
    if image["format"] not in (3, 4, 10, 12, 25) or image["color_space"] not in (0, 1):
        reasons.add("unsupported texture source")


def _blockers(record):
    require(record["schema"] == "gdatb.static_hierarchy.v2" and record["verified_sources"] == 77
            and record["runtime_verified"] is False and record["source_scope"] in ("prefab", "instance"),
            "unverified static source")
    root, ancestors = record["root"], record["ancestors"]
    require(root["owner_id"] == record["owner_id"], "wrong hierarchy owner")
    reasons = set()
    if record["source_scope"] == "prefab":
        _prefab(record, reasons)
    if ancestors or root["parent_id"] is not None:
        reasons.add("source placement requires an unexported parent")
    if record["enabled"] is not True:
        reasons.add("disabled")
    if record["lod"] != []:
        reasons.add("LOD membership")
    if record["renderer_dependencies"] != []:
        reasons.add("renderer has extra dependencies")
    if root["children"] != [] or record["children"] != []:
        reasons.add("object-local export omits source descendants")
    channels = record["mesh_channels"]
    if (not isinstance(channels, dict) or not _zero(channels.get("skin"), 7)
            or not _zero(channels.get("morph"), 4) or not _zero(channels.get("packed"), 10)
            or type(channels.get("compression")) is not int or channels["compression"] != 0
            or type(channels.get("vertices")) is not int or channels["vertices"] <= 0):
        reasons.add("skin or morph present or unread")
    else:
        hex_id(channels["mesh_sha256"])
        if (type(channels.get("submeshes")) is not int or not record["material_ids"]
                or channels["submeshes"] != len(record["material_ids"])):
            reasons.add("missing or mismatched material slots")
    expected, previous, visited = root["instance_id"], None, set()
    for n in (root, *ancestors):
        scenes._transform(n)
        require(scenes.scene_id(n) == scenes.scene_id(record), "cross-member Transform")
        hex_id(n["transform_sha256"])
        hex_id(n["owner_sha256"])
        if (n["instance_id"] != expected or expected in visited
                or previous is not None and n["children"].count(previous) != 1):
            reasons.add("inconsistent or duplicate ancestor")
        visited.add(n["instance_id"])
        expected, previous = n["parent_id"], n["path_id"]
        if n["active_self"] is not True or 0 in n["scale"]:
            reasons.add("inactive or singular Transform")
        components = n["components"]
        if len(components) != n["component_count"] or len({c["path_id"] for c in components}) != len(components):
            reasons.add("unread or duplicate components")
        classes = []
        for component in components:
            cls = component["class_id"]
            classes.append(cls)
            if cls in (95, 111):
                reasons.add("source Animator or Animation component")
            if cls == 114:
                reasons.add("unverified MonoBehaviour")
            if (component["file_id"] != 0 or component["owner_path_id"] != n["owner_path_id"]
                    or cls not in (4, 23, 33)):
                reasons.add("unread, foreign or unsupported component")
                continue
            hex_id(component["sha256"])
            if cls == 4 and (component["path_id"] != n["path_id"]
                             or component["sha256"] != n["transform_sha256"]):
                reasons.add("wrong Transform")
            if cls == 23 and n is root:
                if (dots.asset_id(dict(n, path_id=component["path_id"])) != record["renderer_id"]
                        or component["path_id"] != record["renderer_path_id"]
                        or component["sha256"] != record["renderer_sha256"]):
                    reasons.add("wrong renderer")
        if sorted(classes) != ([4, 23, 33] if n is root else [4]):
            reasons.add("non-static owner" if n is root else "unproved parent or inherited motion")
    if expected is not None:
        reasons.add("missing ancestor")
    return sorted(reasons)


def proof(row):
    result = dict(row, blockers=_blockers(row))
    return dict(result, witness_sha256=digest(result))


def verify_static_hierarchy(record, *, owner_id, renderer_id, mesh_id, material_ids):
    """Only verifies a fresh native witness. Never issue READY from a receipt."""
    source = {k:v for k,v in record.items() if k not in ("witness_sha256", "blockers")}
    require(record["owner_id"] == hex_id(owner_id) and record["renderer_id"] == hex_id(renderer_id)
            and record["mesh_id"] == hex_id(mesh_id)
            and material_ids and record["material_ids"] == [hex_id(m) for m in material_ids],
            "source owner, renderer, mesh or material mismatch")
    require(proof(source) == record, "altered static hierarchy witness")
    return not record["blockers"]


def _stream(command, request, count):
    with subprocess.Popen(command, stdin=request, stdout=subprocess.PIPE) as child:
        try:
            for _ in range(count):
                raw = child.stdout.readline(scenes.MAX_LINE + 1)
                require(raw.endswith(b"\n") and len(raw) <= scenes.MAX_LINE, "short or oversized hierarchy")
                yield dots.loads(raw)
            require(not child.stdout.read(1) and child.wait(timeout=60) == 0, "native hierarchy drift")
        finally:
            if child.poll() is None:
                child.kill()


def static_hierarchy(*, source, binary, owner_ids):
    """Read selected scene owners in one native index, never by display label."""
    owners = [hex_id(v) for v in owner_ids]
    require(len(owners) <= 120_000 and len(owners) == len(set(owners)), "duplicate owner or job cap")
    if not owners:
        return {}
    result = {}
    with tempfile.TemporaryFile() as request:
        for key in owners:
            request.write((key + "\n").encode("ascii"))
        request.seek(0)
        records = _stream([Path(binary), "scene-proof", Path(source)], request, len(owners))
        for key, row in zip(owners, records, strict=True):
            require(row["build_id"] == BUILD and row["game_id"] == GAME and row["owner_id"] == key
                    and row["source_scope"] == "instance", "unexpected hierarchy source")
            result[key] = proof(row)
    return result


def prefab_hierarchy(*, source, binary):
    """Independent, complete pinned non-scene diffuse discovery, including null main maps."""
    document, = _stream([Path(binary), "prefab-proof", Path(source)], subprocess.DEVNULL, 1)
    require(document["schema"] == "gdatb.prefab_hierarchy.v2"
            and document["build_id"] == BUILD and document["game_id"] == GAME
            and document["verified_sources"] == 77 and document["runtime_verified"] is False,
            "wrong prefab census source")
    counts, roots = document["counts"], document["roots"]

    def n(key):
        return counts.get(key, 0)

    require(n("non_scene_renderer") == 21_055 == sum(n(k) for k in
            ("non_single_slot", "unresolved_material", "unresolved_shader", "other_shader", "diffuse"))
            and n("diffuse") == 147 == n("other_components") + n("clean_components")
            and n("clean_components") == 30 == n("not_active_isolated_root") + n("unresolved_mesh") + len(roots)
            and len(roots) == 11, "pinned non-scene renderer accounting changed")
    result = {}
    for row in roots:
        key = hex_id(row["owner_id"])
        require(key not in result and row["build_id"] == BUILD and row["game_id"] == GAME
                and row["source_scope"] == "prefab" and row["children"] == [], "wrong prefab coverage")
        result[key] = proof(row)
    require(len({r["renderer_id"] for r in roots}) == len(result), "repeated prefab renderer")
    return result
