"""Conservative eligibility for a complete authored static map, not publication.

Source and audit observations are supplied only by independently trusted
readers of pinned source and the actual Blender file. A worker report, hashes
copied from that report or caller-authored JSON are not such observations.
The current partial map producer cannot supply this proof. No route is wired.
"""
from dataclasses import dataclass
from pathlib import Path

from . import dots_v2, library_gate as gate, scenes

SCOPE = ("game_id", "build_id", "source_sha256", "member", "scene_id")
BINDINGS = (
    "owner_id", "owner_path_id", "renderer_id", "renderer_path_id", "instance_id",
    "transform_path_id", "parent_id", "mesh_id", "material_ids", "active", "enabled", "lod",
)
PIVOT = ("instance_id", "owner_id", "path_id", "parent_id", "active_self",
         "position", "rotation", "scale")
CHANNELS = ("geometry", "materials", "images")
AUDITS = {
    "reopen": "scripts_off_reopen",
    "append": "fresh_append",
    "edit": "isolated_edit_save_reopen",
}


@dataclass(frozen=True)
class MapEligibility:
    blockers: tuple[str, ...]

    @property
    def eligible(self):
        return not self.blockers


def _bindings(rows, *, source=False):
    return sorted(
        [{k: r["path_id" if source and k == "owner_path_id" else k] for k in BINDINGS}
         for r in rows],
        key=lambda r: r["renderer_id"],
    )


def bindings_digest(scene):
    """Canonical identity, parent, geometry and ordered material links."""
    return dots_v2.digest(_bindings(scene.placements, source=True))


def hierarchy_digest(scene):
    """Canonical authored signed local TRS and exact full parent hierarchy."""
    return dots_v2.digest([{k: scene.nodes[node][k] for k in PIVOT} for node in sorted(scene.nodes)])


def _count(value, expected):
    return type(value) is int and value == expected


def _source_scope(scene):
    s = scene.validate().summary
    n = len(scene.placements)
    mesh_ids = {r["mesh_id"] for r in scene.placements}
    for uv in scene.secondary.values():
        scenes.check_uv(uv)
    return (
        n > 0 and s["game_id"] == gate.GAME and s["build_id"] == gate.BUILD
        and _count(s["verified_sources"], 77) and s["member"].startswith("BuildPlayer-")
        and all(gate.hex_id(s[k]) for k in ("source_sha256", "scene_id"))
        and all(_count(s[k], 0) for k in (
            "missing", "duplicates", "unsupported", "unowned_renderers", "orphan_lod_refs",
            "inactive", "uv1_unsupported",
        ))
        and _count(s["resolved"], n) and not any("error" in r for r in s["externals"])
        and s["uv1_requested"] is True and set(scene.secondary) == mesh_ids
        and all(r["script_context"] is False and r["active"] is True
                and r["enabled"] is True and r["lod"] == []
                and scenes.can_project(r, typed=True) for r in scene.placements)
        and all(n["active_self"] is True for n in scene.nodes.values())
    )


def _projection(scene, report):
    return (
        all(report[k] == scene.summary[k] for k in SCOPE)
        and report["schema"] == "gdatb.scene_preview.v1"
        and report["status"] == "PREVIEW" and report["ready"] is False
        and report["runtime_verified"] is False and report["full_scene"] is False
        and report["root"] is None and report["lod_level"] is None
        and report["omitted"] == [] and not report.get("rigs", [])
        and _count(report["outside_scope"], 0)
        and all(_count(report[k], len(scene.placements)) for k in ("placed", "selected", "scene_total"))
    )


def _environment(scene):
    env = scene.summary["environment"]
    # v1 has no declared conversion for lighting, terrain, sky, probes, prefab
    # overrides, dynamic LOD or even render settings. Unknown isn't absence.
    return (env["classes"] == {} and _count(env["enabled_lights"], 0)
            and env["lightmaps"] == [] and env["skyboxes"] == [])


def _inventory(scene, source):
    components = source["components"]
    owners = {node["owner_id"] for node in scene.nodes.values()}
    renderers = {r["owner_id"] for r in scene.placements}
    meshes = {r["mesh_id"] for r in scene.placements}
    return (
        all(source[k] == scene.summary[k] for k in SCOPE)
        and isinstance(components, dict) and set(components) == owners
        and all(classes == ([4, 23, 33] if key in renderers else [4])
                and all(type(class_id) is int for class_id in classes)
                for key, classes in components.items())
        and source["static_mesh_channels"] == {k: [0, 0] for k in meshes}
        and all(type(v) is int for vals in source["static_mesh_channels"].values() for v in vals)
    )


def _audit(scene, report, source, audits):
    channels = source["channels"]
    bindings, hierarchy = bindings_digest(scene), hierarchy_digest(scene)
    if not (set(channels) == set(CHANNELS) and all(gate.hex_id(v) for v in channels.values())
            and set(audits) == set(AUDITS)):
        return False
    for key, operation in AUDITS.items():
        proof = audits[key]
        if not (
            proof["operation"] == operation and proof["blender"] == "5.3.1"
            and proof["artifact_sha256"] == gate.hex_id(report["sha256"])
            and proof["scene_id"] == scene.summary["scene_id"]
            and proof["bindings_sha256"] == bindings and proof["hierarchy_sha256"] == hierarchy
            and proof["channels"] == channels and proof["autoexec"] is False
            and proof["isolated"] is True and proof["editable"] is True
            and proof["asset_metadata"] is True and type(proof["packed_images"]) is int
            and proof["packed_images"] > 0
            and all(proof[k] == [] for k in ("external_links", "script_data", "private_paths"))
        ):
            return False
    edit = audits["edit"]
    return (
        gate.hex_id(edit["edited_sha256"]) != report["sha256"]
        and type(edit["checked_edits"]) is int and edit["checked_edits"] > 0
        and audits["reopen"]["packed_images"] == audits["append"]["packed_images"] == edit["packed_images"]
    )


def assess(scene, report, *, asset=None, source=None, audits=None):
    """Compare independent source inventory and Blender observations, fail closed.

    'components' must account for every raw GameObject in this member, not
    only the renderer closure. 'static_mesh_channels' holds [skin, morph] raw
    nonempty channel counts. 'channels' hashes exact normalized comparisons
    for topology/positions/normals/all UVs, ordered material/shader/color/
    alpha/backface, and role-linked packed source pixels. Each hash covers
    the whole map. Audits describe distinct detached Blender operations on
    the same artifact; the edit is on a copy only. These observations must
    be computed, not parsed from arbitrary receipt fields.
    """
    blockers = []

    def check(label, run):
        try:
            if run() is True:
                return
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            pass
        blockers.append(label)

    check("native_source_scope", lambda: _source_scope(scene))
    check("projection_scope", lambda: _projection(scene, report))
    check("renderer_bindings", lambda: dots_v2.digest(_bindings(report["placements"]))
          == bindings_digest(scene))
    check("unsupported_environment", lambda: _environment(scene))
    check("full_component_inventory", lambda: _inventory(scene, source))
    check("artifact_identity", lambda: Path(asset).suffix == ".blend"
          and gate.hex_id(report["sha256"]) == gate.file_hash(Path(asset)))
    check("isolated_blender_readback", lambda: _audit(scene, report, source, audits))
    return MapEligibility(tuple(blockers))
