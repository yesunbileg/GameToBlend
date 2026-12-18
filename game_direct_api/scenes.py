"""Source-only DOTS scene reader. Trust freshly emitted native census, not UI labels.

This module verifies identity, joins and typed bindings before a map *preview*.
It deliberately cannot promote a full scene, rig or material to READY.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field

from . import dots
from .dots import require

DIFFUSE = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"
CORE = "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a"
STATIC_SHADERS = (CORE, DIFFUSE)
SLOT_SHADERS = STATIC_SHADERS + (
    "5abfbecfcbb3071f1418e77bca5133a4283a3cbc8b1863be1eddf278e59d0482",  # NoFog
    "6d92cac9f8b3fa9f858957353e10d3b364b9b6db166c49a9e3bb1d927bdcac89",  # AO
)
MAX_LINE = 8 << 20
MAX_ROWS = 250_000
CATEGORIES = ("Environment", "Buildings", "Roads", "Vegetation", "Props", "Characters", "Lighting", "Other")


def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def scene_id(scope):
    return digest([scope[k] for k in ("game_id", "build_id", "source_sha256", "member")])


def variant(row):
    # All three source references are build-scoped. A packet may be reused
    # across transforms but not a material override or a re-authored mesh.
    return digest(["gdatb.scene.static.v1", row["build_id"], row["mesh_id"],
                   row["material_ids"], row["shader_sha256"]])


def chain(nodes, key):
    """Walk leaf to root without recursion. A missing parent isn't a new root."""
    seen, result = set(), []
    while key is not None:
        require(key in nodes and key not in seen and len(seen) < 256,
                "missing parent, cycle or excessive depth")
        seen.add(key)
        n = nodes[key]
        result.append(n)
        key = n["parent_id"]
    require(result, "missing transform")
    return result


def _aid(scope, path):
    return dots.asset_id(dict(scope, path_id=path))


def _transform(n):
    require(n["instance_id"] == dots.asset_id(n)
            and n["owner_id"] == _aid(n, n["owner_path_id"])
            and type(n["active_self"]) is bool and isinstance(n["name"], str),
            "transform identity")
    parent = n["parent_path_id"]
    require(n["parent_id"] == (None if parent == "0" else _aid(n, parent)), "parent identity")
    for key, size in (("rotation", 4), ("position", 3), ("scale", 3)):
        v = n[key]
        require(isinstance(v, list) and len(v) == size
                and all(type(x) in (float, int) and math.isfinite(x) for x in v), "invalid " + key)
    require(abs(math.hypot(*n["rotation"]) - 1.) < 1e-5, "non-unit rotation")


def _target(row, files, number, path):
    require(type(number) is int and number >= 0 and isinstance(path, str), "invalid PPtr")
    if path == "0":
        return None
    if number == 0:
        return _aid(row, path)
    require(number in files, "external file absent")
    external = files[number]
    if "error" in external:
        return None
    return _aid(dict(row, member=external["member"], source_sha256=external["source_sha256"]), path)


def _check(row, nodes, summary, files):
    dots.validate(row, summary["build_id"])
    require(row["scene_id"] == summary["scene_id"] and row["runtime_verified"] is False,
            "scene identity or runtime claim")
    require(dots.asset_id(row) == row["owner_id"]
            and _aid(row, row["renderer_path_id"]) == row["renderer_id"]
            and _aid(row, row["transform_path_id"]) == row["instance_id"], "placement ID")
    hierarchy = chain(nodes, row["instance_id"])
    n = hierarchy[0]
    require(n["owner_id"] == row["owner_id"] and n["parent_id"] == row["parent_id"]
            and row["active"] is all(h["active_self"] for h in hierarchy), "hierarchy disagreement")
    require(valid_lod(row["lod"]), "invalid LOD membership")
    flags = row["flags"]
    require(isinstance(flags, list) and all(isinstance(f, str) for f in flags)
            and len(flags) == len(set(flags)) and type(row["enabled"]) is bool
            and row["class_id"] in (23, 137)
            and (row["class_id"] == 137) == ("rig" in flags)
            and row["enabled"] == ("disabled" not in flags)
            and row["active"] == ("inactive" not in flags), "renderer flags")
    mesh = _target(row, files, row["mesh_file_id"], row["mesh_path_id"])
    require((mesh is not None and mesh == row["mesh_id"]) or
            (row["mesh_id"] is None and "missing_mesh" in flags), "mesh reference")
    require(len(row["material_file_ids"]) == len(row["material_ids"])
            == len(row["material_path_ids"]) == len(row["shader_sha256"]), "material slots")
    for f, p, a in zip(row["material_file_ids"], row["material_path_ids"], row["material_ids"]):
        key = _target(row, files, f, p)
        require((a is not None and a == key) or (a is None and "missing_material" in flags),
                "material reference")
    return hierarchy


def check_uv(row):
    require(row["schema"] == "gdatb.uv.v1" and type(row["layer"]) is int and row["layer"] == 1
            and type(row["vertices"]) is int and 0 < row["vertices"] <= 100_000,
            "invalid UV layer or vertex count")
    for key in ("mesh_id", "payload_sha256"):
        require(isinstance(row[key], str) and len(row[key]) == 64
                and set(row[key]) <= set("0123456789abcdef"), "invalid secondary UV hash")
    uv = row["uv"]
    if uv is not None:
        require(isinstance(uv, list) and len(uv) == row["vertices"]
                and all(isinstance(pair, list) and len(pair) == 2 and all(
                    type(n) in (float, int) and math.isfinite(n) for n in pair) for pair in uv),
                "invalid secondary UV values")


@dataclass
class Scene:
    summary: dict
    nodes: dict
    placements: list
    secondary: dict = field(default_factory=dict)

    def validate(self):
        s = self.summary
        require(s["scene_id"] == scene_id(s) and s["runtime_verified"] is False,
                "scene scope")
        require(len(self.placements) == s["renderer_count"] == s["owners"]
                and len(self.nodes) == s["transforms"]
                and len({p["renderer_id"] for p in self.placements}) == len(self.placements)
                and len({p["owner_id"] for p in self.placements}) == len(self.placements)
                and s["duplicates"] == 0 and s["unowned_renderers"] == 0, "missing or duplicate records")
        require(len(self.secondary) == s.get("uv1_meshes", 0)
                and set(self.secondary) <= {p["mesh_id"] for p in self.placements},
                "secondary UV scope")
        table = s["externals"]
        files = {entry["file_id"]: entry for entry in table}
        require(len(files) == len(table) and set(files) == set(range(1, 1 + len(table))),
                "external reference table")
        require(s.get("orphan_lod_refs", 0) == 0, "orphan LOD references")
        used = set()
        for pos, row in enumerate(self.placements):
            require(row["offset"] == pos, "placement order")
            path = _check(row, self.nodes, s, files)
            used.update(node["instance_id"] for node in path)
        require(used == set(self.nodes), "unreachable Transform outside renderer closure")
        return self


def read_scenes(lines, build_id):
    """Each scene closes with a summary. No output for truncated or repeated scenes."""
    seen, nodes, rows, scope, secondary = set(), {}, [], None, {}
    for line in lines:
        require(0 < len(line) <= MAX_LINE and line.endswith(b"\n"), "bounded JSONL")
        r = dots.loads(line)
        require(isinstance(r, dict) and r.get("build_id") == build_id and r.get("game_id") == "wz2",
                "invalid source scope")
        key = (r["member"], r["source_sha256"])
        require(key not in seen and (scope is None or key == scope), "wrong or repeated member")
        scope = key
        require(len(rows) + len(nodes) <= MAX_ROWS, "scene budget")
        if r["schema"] == "gdatb.transform.v1":
            _transform(r)
            require(r["instance_id"] not in nodes, "duplicate node")
            nodes[r["instance_id"]] = r
        elif r["schema"] == "gdatb.uv.v1":
            check_uv(r)
            require(r["mesh_id"] not in secondary, "duplicate secondary UV")
            secondary[r["mesh_id"]] = r
        elif r["schema"] == "gdatb.scene.v1":
            rows.append(r)
        elif r["schema"] == "gdatb.scene_summary.v1":
            yield Scene(r, nodes, rows, secondary).validate()
            seen.add(scope)
            nodes, rows, scope, secondary = {}, [], None, {}
        else:
            raise ValueError("unknown or incomplete scene record")
    require(seen and scope is None, "truncated census")


def select(scene, root=None):
    if root is None:
        return scene.placements
    key = _aid(scene.summary, root)
    require(key in scene.nodes, "no renderer at or below requested Transform PathID")
    return [r for r in scene.placements
            if any(x["instance_id"] == key for x in chain(scene.nodes, r["instance_id"]))]


def valid_lod(rows):
    return isinstance(rows, list) and all(
        isinstance(r, dict) and type(r.get("enabled")) is bool
        and type(r.get("level")) is int and 0 <= r["level"] < 128
        and isinstance(r.get("group_path_id"), str)
        and re.fullmatch(r"-?[1-9][0-9]{0,18}", r["group_path_id"])
        and -(1 << 63) <= int(r["group_path_id"]) < 1 << 63 for r in rows
    )


def can_project(row, lod_level=None, *, typed=False):
    if row["class_id"] != 23 or not row["enabled"] or not row["active"] or not valid_lod(row["lod"]):
        return False
    count = len(row["material_ids"])
    shaders = SLOT_SHADERS if typed else STATIC_SHADERS
    if (not count or (count != 1 and not typed) or row["submeshes"] != count
            or not all(row["material_ids"]) or not row["mesh_id"]
            or len(row["shader_sha256"]) != count
            or any(sha not in shaders for sha in row["shader_sha256"])
            or row["static_batch"] != [0, 0] or row["lightmap_indexes"] != [65535, 65535]):
        return False
    permitted = ["multiple_materials"] if count > 1 else []
    levels = [item["level"] for item in row["lod"] if item["enabled"]]
    if levels:
        if type(lod_level) is not int or levels != [lod_level]:
            return False
        permitted.append("lod")
    return sorted(row["flags"]) == sorted(permitted)


def axes(parsed):
    """Native OBJ is Unity-local. X,Z,Y permutation has determinant -1."""
    v, uv, normals, faces, groups = parsed
    return ([(x, z, y) for x, y, z in v], uv, [(x, z, y) for x, y, z in normals],
            [tuple(reversed(f)) for f in faces], groups)


def local_axes(t):
    x, y, z, w = t["rotation"]
    px, py, pz = t["position"]
    sx, sy, sz = t["scale"]
    return (px, pz, py), (w, -x, -z, -y), (sx, sz, sy)

def packet_variant(packet):
    """Exact immutable dependencies verified by proof_static.check_packet."""
    m, a = packet["manifest"], packet["authored"]
    materials, shaders = [], []
    for index, slot in enumerate(a["slots"]):
        require(type(slot["slot"]) is int and slot["slot"] == index, "changed material order")
        shader, = [v for v in packet["selection"]["linked"] if v["id"] == slot["shader_id"]]
        materials.append(slot["material_id"])
        shaders.append(shader["sha256"])
    require(materials, "empty packet")
    return variant(dict(build_id=m["build"], mesh_id=m["mesh_id"],
                        material_ids=materials, shader_sha256=shaders))


def asset_tags(plan):
    """A source-bound moving actor invalidates a map's legacy Static tag."""
    return ("Animated" if plan.get("rigs") else "Static", "PREVIEW", "Maps")


def category(names):
    """Display hints only. Labels never participate in source binding or scope."""
    hints = (
        ("Characters", ("character", "npc")),
        ("Lighting", ("light", "lamp")),
        ("Vegetation", ("tree", "grass", "bush", "plant", "vegetation", "foliage")),
        ("Roads", ("road", "sidewalk", "highway", "pavement", "railway")),
        ("Buildings", ("building", "house", "construction", "wall", "roof", "fence")),
        ("Props", ("prop", "pole", "furniture", "cable", "crate")),
        ("Environment", ("terrain", "nature", "environment", "rock", "ground", "mountain")),
    )
    for name in names:
        for group, tokens in hints:
            if any(token in name.lower() for token in tokens):
                return group
    return "Other"


def project(scene, root, lod_level, packets, failures, *, typed=False, by_renderer=None):
    """Select authored projections; retain every omission and its original ID."""
    chosen, used, held, dependencies = [], {}, [], {}
    items = select(scene, root)
    for r in items:
        key = variant(r)
        uv_missing = scene.summary.get("uv1_requested") and r["mesh_id"] not in scene.secondary
        missing = (by_renderer or {}).get(r["renderer_id"])
        eligible = can_project(r, lod_level, typed=typed)
        if not eligible or key not in packets or uv_missing or missing:
            if not eligible:
                state = "HOLD"
                # A rejected source row remains HOLD; keep its upstream cause when
                # no native flag explains which static worker requirement failed.
                reason = ",".join(r["flags"]) or (
                    missing[1] if missing and missing[0] == "HOLD" else "no_reviewed_static_route"
                )
            elif uv_missing:
                state, reason = "HOLD", "unsupported secondary UV"
            else:
                state, reason = missing or failures.get(key, ("NOT_RUN_BUDGET", "outside_supplied_packets"))
            held.append({"owner_id": r["owner_id"], "renderer_id": r["renderer_id"],
                         "status": state, "reason": reason,
                         "transform_path_id": r["transform_path_id"], "renderer_path_id": r["renderer_path_id"],
                         "owner_path_id": r["path_id"], "lod": r["lod"],
                         "enabled": r["enabled"], "active": r["active"]})
            continue
        parents = chain(scene.nodes, r["instance_id"])
        for n in reversed(parents):
            used[n["instance_id"]] = n
        packet = packets[key]
        vid = packet["leaf"] if "scene_binding" in packet else key
        chosen.append(dict(r, variant_id=vid, category=category(t["name"] for t in parents)))
        require(dependencies.setdefault(vid, packet) == packet, "ambiguous material binding")
    data = scene.summary
    secondary = {r["mesh_id"]:scene.secondary[r["mesh_id"]] for r in chosen if r["mesh_id"] in scene.secondary}
    return dict(externals=data["externals"], typed=typed, secondary=secondary,uv1_requested=data.get("uv1_requested", False),schema="gdatb.scene_plan.v1", game_id=data["game_id"], build_id=data["build_id"],
                member=data["member"], source_sha256=data["source_sha256"], scene_id=data["scene_id"],
                root=root, lod_level=lod_level, nodes=used, placements=chosen, packets=dependencies,
                scene_total=data["renderer_count"], selected=len(items),
                outside_scope=data["renderer_count"]-len(items), omitted=held,
                runtime_verified=False, status="PREVIEW" if chosen else "HOLD")


def rig_variant(rig, renderer):
    return digest(["gdatb.scene.rig.v2", rig["descriptor_sha256"], rig["root_id"], renderer])


def _validate_actor(plan, nodes, placements):
    rigs, actors = plan.get("rigs", []), plan.get("actors", [])
    require(len(rigs) == len(actors) <= 1 and bool(plan.get("actor_nodes")) == bool(rigs),
            "missing actor evidence")
    targets = {r["renderer_id"] for r in placements if "rig_root_id" in r}
    require(targets == {k for rig in rigs for k in rig["renderer_ids"]}, "wrong actor renderer set")
    if not rigs:
        return None
    from .scene_audit import rig_surfaces
    d, rig = actors[0], rigs[0]
    require(digest(d) == rig["descriptor_sha256"] and rig["root_id"] == d["animator_transform_id"]
            and plan["actor_nodes"][rig["root_id"]]["parent_id"] == rig["parent_id"]
            and rig["clip_id"] == d["clip"]["source"]["id"] and rig["avatar_id"] == d["avatar"]["id"]
            and rig["controller_id"] == (d["controller"].get("override") or d["controller"]["source"])["id"]
            and rig["clip_ids"] == [c["source"]["id"] for c in (d["clip"], *d.get("additional_clips", []))]
            and rig["mesh_ids"] == [s["mesh"]["id"] for s in d["surfaces"]]
            and rig["material_ids"] == [s["material_id"] for s in d["surfaces"]]
            and rig["shader_ids"] == [d["materials"][mid]["shader"]["id"] for mid in rig["material_ids"]]
            and rig["renderer_ids"] == [s["renderer"]["id"] for s in d["surfaces"]], "changed rig source")
    rig_surfaces(Scene(plan, nodes, placements), d)
    return rig


def validate_plan(plan):
    """Verify a staged scene plan before load and again during readback."""
    require(plan["schema"] == "gdatb.scene_plan.v1" and plan["status"] == "PREVIEW"
            and plan["runtime_verified"] is False and scene_id(plan) == plan["scene_id"],
            "invalid scene plan")
    placements, nodes = plan["placements"], plan["nodes"]
    actor_nodes = plan.get("actor_nodes", {})
    require(not set(nodes).intersection(actor_nodes), "duplicate actor Transform")
    nodes = {**nodes, **actor_nodes}
    rig = _validate_actor(plan, nodes, placements)
    static = [r for r in placements if "rig_root_id" not in r]
    table = plan["externals"]
    files = {f["file_id"]:f for f in table}
    require(len(files) == len(table) and set(files) == set(range(1, len(table)+1)), "external table")
    require(0 < len(placements) <= MAX_ROWS and 0 < len(nodes) <= MAX_ROWS
            and plan["selected"] == len(placements) + len(plan["omitted"])
            and plan["outside_scope"] >= 0
            and plan["scene_total"] == plan["outside_scope"] + plan["selected"],
            "incomplete scope")
    ids = [r["renderer_id"] for r in [*placements, *plan["omitted"]]]
    require(len(ids) == len(set(ids)), "duplicate renderer in scene plan")
    if plan["uv1_requested"]:
        require(set(plan["secondary"]) == {r["mesh_id"] for r in static}, "missing secondary channels")
    for key, uv in plan["secondary"].items():
        check_uv(uv)
        require(key == uv["mesh_id"] and scene_id(uv) == plan["scene_id"], "secondary UV source")
    used = set()
    for key, n in nodes.items():
        require(key == n["instance_id"] and n["active_self"] is True
                and scene_id(n) == plan["scene_id"], "wrong staged node")
        _transform(n)
    for r in placements:
        hierarchy = _check(r, nodes, plan, files)
        leaf = hierarchy[0]
        require(scene_id(r) == plan["scene_id"] and r["transform_path_id"] == leaf["path_id"],
                "altered placement identity")
        vid = r["variant_id"]
        if "rig_root_id" in r:
            require(rig and r["rig_root_id"] == rig["root_id"] and r["category"] == "Characters"
                    and vid == rig_variant(rig, r["renderer_id"]) and r["active"] and r["enabled"]
                    and [g["level"] for g in r["lod"] if g["enabled"]] in ([], [0]),
                    "invalid actor placement")
        else:
            require(vid in plan["packets"], "missing static packet")
            metadata = plan["packets"][vid]
            require(variant(r) == metadata.get("scene_binding", vid)
                    and ("scene_binding" not in metadata or metadata["leaf"] == vid)
                    and can_project(r, plan["lod_level"], typed=plan.get("typed",False))
                    and r["category"] == category(n["name"] for n in hierarchy),
                    "invalid static placement")
        if plan["root"] is not None:
            require(any(t["path_id"] == plan["root"] for t in hierarchy), "outside subtree")
        used.update(t["instance_id"] for t in hierarchy)
    require(used == set(nodes) and set(plan["packets"]) == {r["variant_id"] for r in static},
            "missing or unused dependencies")
    return plan
