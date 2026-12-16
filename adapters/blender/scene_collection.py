"""Offline DOTS scene Collection witness. Executed only by game_direct_api.scene_export."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

import bpy
import numpy as np
from mathutils import Matrix, Quaternion

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1]), str(HERE.parents[1] / "examples/scene_pilot")]
from game_direct_api import dots, scenes
from game_direct_api.dots import require
from blender_map import fit, thumbnail
import preview_material as materials
import scene_rig
from preview_mesh import build_geometry, parse_obj
from preview_static import digest, verify_views
from proof_static import check_packet
from verify_geometry import identity, verify_geometry


MAPS_CATALOG = str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:gdatb:preview:1:Maps"))


def title(plan):
    base = plan["member"].removeprefix("BuildPlayer-")
    label = " T" + plan["root"] if plan["root"] else ""
    return f"{base[:26]}{label} PREVIEW"


def dependencies(plan, roots):
    packets = {}
    for key, meta in plan["packets"].items():
        group, leaf = meta["group"], meta["leaf"]
        require(type(group) is int and 0 <= group < len(roots)
                and re.fullmatch(r"[0-9]{6}|[0-9a-f]{64}", leaf), "packet path")
        path = roots[group] / leaf
        require(path.is_dir() and not path.is_symlink(), "packet directory")
        packet = check_packet(path)
        require(meta.get("scene_binding", key) == scenes.packet_variant(packet)
                and ("scene_binding" not in meta or key == leaf) and
                digest(path / "manifest.json") == meta["sha256"], "wrong variant")
        parsed = parse_obj(path / "mesh.obj", packet["manifest"]["files"]["mesh.obj"])
        if plan["uv1_requested"]:
            m = packet["manifest"]
            uv = plan["secondary"][m["mesh_id"]]
            require(uv["payload_sha256"] == m["mesh"]["payload_sha256"]
                    and uv["vertices"] == len(parsed[0]), "UV1 mesh payload")
        packets[key] = (path, packet, parsed)
    return packets


def set_tags(obj, row, *keys):
    for k in keys:
        obj["gdatb_" + k] = row[k]


def tags_ok(obj, row, *keys):
    require(all(obj.get("gdatb_" + k) == row[k] for k in keys), "source tag mismatch")


TRANSFORM = ("instance_id", "owner_id", "path_id")
PLACEMENT = ("instance_id", "owner_id", "renderer_id", "renderer_path_id", "mesh_id", "variant_id")
SCOPE = ("scene_id", "source_sha256", "build_id", "member", "status")


def material(obj, packet, path, cache):
    """Bind authored slots in order; preserve shared mesh/data links."""
    ids = [slot["material_id"] for slot in packet["authored"]["slots"]]
    if obj.material_slots and [mat.get("gdatb_material_id") for mat in obj.data.materials] == ids:
        return
    materials.apply_slots(obj, packet["manifest"], path, cache=cache, object_link=bool(obj.material_slots))


def make(plan, packets, asset, plan_sha):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = scene.frame_end = 1
    scene.name = title(plan)
    col = bpy.data.collections.new(title(plan))
    scene.collection.children.link(col)
    set_tags(col, plan, *SCOPE)
    col["gdatb_plan_sha256"] = plan_sha
    col["gdatb_missing"] = len(plan["omitted"])
    col["gdatb_fixed_lod0"] = plan["lod_level"] == 0
    col.asset_mark()
    col.asset_data.description = (f"Partial source projection: {len(plan['placements'])}/{plan['selected']} "
                                  "renderer placements. No gameplay, dynamic LOD or lightmaps.")
    col.asset_data.catalog_id = MAPS_CATALOG
    for label in scenes.asset_tags(plan):
        col.asset_data.tags.new(label)
    groups = {}
    for category in scenes.CATEGORIES:
        child = bpy.data.collections.new(category)
        col.children.link(child)
        groups[category] = child
    # Keep every source pivot, including external ancestors of an isolated subtree.
    nodes = {}
    for key, item in plan["nodes"].items():
        obj = bpy.data.objects.new(item["name"] or "T" + item["path_id"], None)
        obj.empty_display_size = .1
        col.objects.link(obj)
        nodes[key] = obj
        set_tags(obj, item, *TRANSFORM)
        obj["gdatb_active_self"] = item["active_self"]
        obj["gdatb_unity_trs"] = json.dumps([item[k] for k in ("position", "rotation", "scale")],
                                            separators=(",", ":"), allow_nan=False)
    for key, item in plan["nodes"].items():
        obj = nodes[key]
        obj.parent = nodes.get(item["parent_id"])
        obj.rotation_mode = "QUATERNION"
        pos, q, scale = scenes.local_axes(item)
        obj.location, obj.rotation_quaternion, obj.scale = pos, Quaternion(q).normalized(), scale

    mesh_by_id, cache = {}, {}
    for row in plan["placements"]:
        if "rig_root_id" in row:
            continue
        path, packet, parsed = packets[row["variant_id"]]
        mid = row["mesh_id"]
        if mid in mesh_by_id:
            obj = bpy.data.objects.new(packet["geometry"]["name"] or "Mesh", mesh_by_id[mid])
            for key, value in identity(packet["geometry"]).items():
                obj[key] = value
        else:
            obj = build_geometry(packet["geometry"], scenes.axes(parsed))
            bpy.context.collection.objects.unlink(obj)
            mesh_by_id[mid] = obj.data
            coords = plan["secondary"].get(mid, {}).get("uv")
            if coords is not None:
                layer = obj.data.uv_layers.new(name="UV1", do_init=False)
                for loop in obj.data.loops:
                    layer.data[loop.index].uv = coords[loop.vertex_index]
                obj.data.uv_layers.active_index = 0
                obj.data.uv_layers[0].active_render = True
            obj.data["gdatb_mesh_id"] = mid
        groups[row["category"]].objects.link(obj)
        obj.parent = nodes[row["instance_id"]]
        set_tags(obj, row, *PLACEMENT)
        material(obj, packet, path, cache)
    if plan.get("rigs"):
        scene_rig.build(plan, nodes, groups["Characters"])
    projected = {obj["gdatb_renderer_id"]:obj for obj in col.all_objects if obj.type == "MESH"}
    for row in plan["placements"]:
        obj = projected[row["renderer_id"]]
        for k, value in scene_rig.projection_tags(row).items():
            obj[k] = value
    bpy.context.view_layer.update()
    center, q, span, angle, diagonal = fit(col)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.shading.color_type = "TEXTURE"
                space.shading.type = "MATERIAL"
                space.shading.use_scene_lights = space.shading.use_scene_world = False
                space.overlay.show_overlays = False
                space.clip_end = max(diagonal * 20, 1000.)
                space.clip_start = min(diagonal * .01, .01)
                region = space.region_3d
                region.view_perspective = "ORTHO"
                region.view_rotation, region.view_location = q, center
                region.view_distance = span * 1.7
    verify_views()
    require(not os.path.lexists(asset), "existing scene")
    with tempfile.TemporaryDirectory(dir=asset.parent) as scratch:
        thumbnail(col, scene, Path(scratch) / "preview.png", center, q, span, angle)
        work = Path(scratch) / "asset.blend"
        require("FINISHED" in bpy.ops.wm.save_as_mainfile(
            filepath=str(work), compress=True, relative_remap=False), "save failed")
        os.link(work, asset)


def unity_world(nodes):
    """Independent double-precision Unity reference; no Blender TRS helpers."""
    @lru_cache(None)
    def evaluate(key):
        node = nodes[key]
        x, y, z, w = np.asarray(node["rotation"], dtype="f8")
        factor = 2. / (x*x + y*y + z*z + w*w)
        rotation = np.eye(3) + factor * np.array([
            [-y*y-z*z, x*y-z*w, x*z+y*w],
            [x*y+z*w, -x*x-z*z, y*z-x*w],
            [x*z-y*w, y*z+x*w, -x*x-y*y]])
        trs = np.eye(4)
        trs[:3, :3] = rotation @ np.diag(node["scale"])
        trs[:3, 3] = node["position"]
        return evaluate(node["parent_id"]) @ trs if node["parent_id"] else trs
    return evaluate


def verified_delta(expected, actual, tolerance):
    err = float(np.max(np.abs(expected - actual)))
    require(np.isfinite(err) and err < tolerance + 5e-7 * float(np.max(np.abs(expected))),
            f"world error {err} outside float precision")
    return err


def portability(asset, plan, col):
    scene_rig.verify_map_actions(plan, col)
    allowed = {asset.resolve()} if asset else set()
    require(not bpy.data.texts and not bpy.data.cameras and not bpy.data.lights
            and all(Path(p).resolve() in allowed for p in bpy.utils.blend_paths(absolute=True, packed=False))
            and all(Path(lib.filepath).resolve() in allowed for lib in bpy.data.libraries)
            and all(data.library is None for data in bpy.data.user_map()), "external scene dependency")
    for image in bpy.data.images:
        require(image.source == "FILE" and not image.is_dirty and len(image.packed_files) == 1,
                "missing or altered packed dependency")
    require(all(layer.material_override is None for layer in bpy.context.scene.view_layers),
            "layer material override")
    for obj in bpy.data.objects:
        require((obj.get("gdatb_actor_root") or not obj.modifiers and not obj.animation_data)
                and not obj.constraints and obj.matrix_parent_inverse == Matrix.Identity(4)
                and not obj.hide_render and not obj.hide_viewport
                and all(obj.visible_get(view_layer=layer) for layer in bpy.context.scene.view_layers),
                "unexpected transform or hidden object")


def readback(plan, packets, plan_sha, asset=None):
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    col, = scene.collection.children
    require(len(bpy.data.scenes) == 1 and col.name == title(plan)
            and col.get("gdatb_fixed_lod0") == (plan["lod_level"] == 0)
            and col.get("gdatb_plan_sha256") == plan_sha and col.asset_data
            and col.get("gdatb_missing") == len(plan["omitted"]), "source Collection")
    tags_ok(col, plan, *SCOPE)
    if asset is None:
        require(col.preview and min(col.preview.image_size) > 0 and col.asset_data.catalog_id == MAPS_CATALOG
                and {t.name for t in col.asset_data.tags} == set(scenes.asset_tags(plan)), "missing catalog, tags or preview")
    groups = {child.name: child for child in col.children}
    require(set(groups) == set(scenes.CATEGORIES) and len(bpy.data.collections) == len(groups) + 1,
            "categories")
    actor = [o for o in col.all_objects if o.get("gdatb_actor_root")]
    nodes = {obj["gdatb_instance_id"]: obj for obj in col.all_objects
             if obj.type == "EMPTY" and not obj.get("gdatb_actor_root")}
    placements = {obj["gdatb_renderer_id"]: obj for obj in col.all_objects if obj.type == "MESH"}
    require(len(nodes) + len(placements) + sum(o.type != "MESH" for o in actor) == len(col.all_objects)
            == len(scene.objects) == len(bpy.data.objects)
            and set(nodes) == set(plan["nodes"])
            and set(placements) == {p["renderer_id"] for p in plan["placements"]}, "missing or duplicate object")
    portability(asset, plan, col)
    source = unity_world(plan["nodes"])
    basis = np.eye(4)[[0, 2, 1, 3]]
    me = ve = qe = 0.
    for key, obj in nodes.items():
        node = plan["nodes"][key]
        tags_ok(obj, node, *TRANSFORM)
        require(obj.get("gdatb_active_self") == node["active_self"]
                and obj.parent == nodes.get(node["parent_id"]) and tuple(obj.users_collection) == (col,)
                and obj.rotation_mode == "QUATERNION", "parent or pivot")
        pos, quat, scale = scenes.local_axes(node)
        expected_trs = json.dumps([node[k] for k in ("position", "rotation", "scale")],
                                  separators=(",", ":"), allow_nan=False)
        require(obj.get("gdatb_unity_trs") == expected_trs
                and np.array_equal(obj.location, np.asarray(pos, dtype="f4"))
                and np.array_equal(obj.scale, np.asarray(scale, dtype="f4"))
                and tuple(obj.delta_location) == (0., 0., 0.) and tuple(obj.delta_scale) == (1., 1., 1.)
                and tuple(obj.delta_rotation_quaternion) == (1., 0., 0., 0.), "authored local TRS")
        err = float(np.linalg.norm(np.asarray(obj.rotation_quaternion) - np.asarray(quat)/np.linalg.norm(quat)))
        require(err < 1e-6, "local source quaternion")
        qe = max(qe, err)
        expected = basis @ source(key) @ basis
        me = max(me, verified_delta(expected, np.asarray(obj.matrix_world), 2e-5))
    meshes, mats, packed, checked = {}, {}, {}, set()
    verts = triangles = loops = secondary_loops = override_count = 0
    for r in plan["placements"]:
        key, mid = r["instance_id"], r["mesh_id"]
        obj = placements[r["renderer_id"]]
        tags_ok(obj, r, *PLACEMENT)
        if "rig_root_id" in r:
            require(obj.get("gdatb_actor_root") == r["rig_root_id"]
                    and tuple(obj.users_collection) == (groups["Characters"],), "lost actor attachment")
            continue
        require(not obj.get("gdatb_actor_root") and obj.parent == nodes[key] and obj.matrix_basis == Matrix.Identity(4)
                and tuple(obj.users_collection) == (groups[r["category"]],)
                and obj.display_type == "TEXTURED" and obj.data.get("gdatb_mesh_id") == mid
                and not obj.data.shape_keys and not obj.data.animation_data, "exact parent or mesh")
        path, packet, parsed = packets[r["variant_id"]]
        data = obj.data
        require(all(obj.get(k) == v for k, v in identity(packet["geometry"]).items()), "OBJ binding")
        if mid not in meshes:
            verify_geometry(obj, packet["geometry"], scenes.axes(parsed))
            coords = plan["secondary"].get(mid, {}).get("uv")
            if coords is not None:
                uv1 = data.uv_layers["UV1"]
                require(all(np.array_equal(uv1.data[loop.index].uv,
                                           np.asarray(coords[loop.vertex_index], dtype="f4"))
                            for loop in data.loops), "exact UV1 from vertex payload")
            require(len(data.uv_layers) == 1 + int(coords is not None) and data.uv_layers.active.name == "UV0"
                    and data.uv_layers.active.active_render and all(p.material_index == i for p,i in zip(data.polygons, parsed[4], strict=True)),
                    "packed UV0 and submesh")
            meshes[mid] = data
        require(meshes[mid] == data, "mesh not reused")
        xyz = np.empty(3 * len(data.vertices), dtype="f4")
        data.vertices.foreach_get("co", xyz)
        xyz = xyz.reshape(-1, 3)
        src = np.asarray(parsed[0], dtype="f8")
        require(np.array_equal(xyz, src[:, [0, 2, 1]].astype("f4")), "source vertices")
        a = source(key)
        b = np.asarray(obj.matrix_world, dtype="f8")
        me = max(me, verified_delta(basis @ a @ basis, b, 2e-5))
        want = (src @ a[:3, :3].T + a[:3, 3])[:, [0, 2, 1]]
        ve = max(ve, verified_delta(want, xyz.astype("f8") @ b[:3, :3].T + b[:3, 3], 5e-5))
        verts += len(xyz)
        triangles += len(data.polygons)
        loops += len(data.loops)
        secondary_loops += len(data.loops) if "UV1" in data.uv_layers else 0
        slots = r["material_ids"]
        require(slots == [s["material_id"] for s in packet["authored"]["slots"]]
                and len(slots) == len(obj.material_slots) == len(data.materials), "placement slots")
        shared = [m.get("gdatb_material_id") for m in data.materials] == slots
        for slot, mid in zip(obj.material_slots, slots, strict=True):
            mat = slot.material
            require(mat and mat.get("gdatb_material_id") == mid
                    and slot.link == ("DATA" if shared else "OBJECT")
                    and not mat.animation_data and not mat.node_tree.animation_data
                    and mats.setdefault(mid, mat) == mat, "exact per-instance material")
        override_count += int(not shared)
        key = (r["variant_id"], shared)
        if key not in checked:
            proof = materials.verify_slots(obj, packet["manifest"], path, object_link=not shared)
            for slot in proof.get("slots", [proof]):
                for role in [slot, *(slot[k] for k in ("emission", "ao") if k in slot)]:
                    sha = role["packed_sha256"]
                    require(packed.setdefault(role["texture_id"], sha) == sha, "conflicting packed SHA")
            checked.add(key)
    result = dict(transforms=len(nodes), meshes=len(meshes), renderers=len(placements),
                  materials=len(mats), material_overrides=override_count, vertices=verts,
                  triangles=triangles, uv_loops=loops, uv1_loops=secondary_loops,
                  max_matrix_error=me, max_world_error=ve, max_static_quaternion_error=qe)
    image_roles = {(k, "NONE"):v for k,v in packed.items()}
    if plan.get("rigs"):
        rig = scene_rig.readback(plan, col, nodes, source, asset)
        result["rig_check"] = rig
        for k in ("transforms", "meshes", "materials", "vertices", "triangles", "uv_loops", "uv1_loops"):
            result[k] += rig[k]
        for k in ("max_matrix_error", "max_world_error"):
            result[k] = max(result[k], rig[k])
        for key, sha in rig["packed"].items():
            require(packed.setdefault(key, sha) == sha, "conflicting static and rig pixels")
            image_roles[key, "CHANNEL_PACKED"] = sha
    require(result["meshes"] == len(bpy.data.meshes) and result["materials"] == len(bpy.data.materials)
            and len(image_roles) == len(bpy.data.images)
            and image_roles == {(im["gdatb_texture_id"], im.alpha_mode):hashlib.sha256(im.packed_file.data).hexdigest()
                                for im in bpy.data.images}, "surplus or wrong dependencies")
    return dict(result, images=len(packed), packed_sha256=packed, image_datablocks=len(image_roles))


def verify(plan, packets, asset, plan_sha, receipt):
    before = digest(asset)
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(asset), load_ui=True, use_scripts=False),
            "scripts-off relocated reopen")
    reopened = readback(plan, packets, plan_sha)
    views = verify_views()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    require(not bpy.data.objects and not bpy.data.images and not bpy.data.materials, "empty scene")
    with bpy.data.libraries.load(str(asset), link=False, assets_only=True) as (avail, _):
        require(list(avail.collections) == [title(plan)], "map not independently discoverable")
    require("FINISHED" in bpy.ops.wm.append(directory=str(asset / "Collection") + os.sep, filename=title(plan),
                                            link=False, do_reuse_local_id=False, use_recursive=True),
            "fresh Collection append")
    appended = readback(plan, packets, plan_sha, asset)
    require(before == digest(asset) and reopened == appended, "portable asset proof")
    with receipt.open("x") as out:
        json.dump(dict(sha256=before, plan_sha256=plan_sha, collection=title(plan),
                       checks=dict(reopen=reopened, append=appended), size=asset.stat().st_size,
                       material_views=views, blender=bpy.app.version_string, catalog_id=MAPS_CATALOG,
                       asset_tags=list(scenes.asset_tags(plan)), asset_browser_discovered=True), out, allow_nan=False)


if __name__ == "__main__":
    div = sys.argv.index("--")
    startup = sys.argv[:div]
    require(bpy.app.background and bpy.app.version[:2] == (5, 3)
            and "--factory-startup" in startup and "--disable-autoexec" in startup
            and not ({"--enable-autoexec", "-y"} & set(startup))
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "scripts-off factory Blender 5.3 required")
    mode, spec, spec_sha, output, result, *folders = sys.argv[div + 1:]
    path, asset, receipt = Path(spec), Path(output), Path(result)
    require(mode in ("make", "verify") and not path.is_symlink() and path.is_file()
            and path.stat().st_size <= 64 << 20 and digest(path) == spec_sha, "invalid plan")
    roots = [Path(n).resolve(strict=True) for n in folders]
    require(not asset.is_symlink() and not os.path.lexists(receipt)
            and not any(x.resolve().is_relative_to(r) for x in (asset, receipt) for r in roots),
            "private scene output outside source packets")
    staged = scenes.validate_plan(dots.loads(path.read_bytes()))
    records = dependencies(staged, roots)
    if mode == "make":
        make(staged, records, asset, spec_sha)
    else:
        verify(staged, records, asset, spec_sha, receipt)
    require(digest(path) == spec_sha, "changed scene plan")
