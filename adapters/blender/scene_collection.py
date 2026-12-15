"""Offline DOTS scene Collection witness. Executed only by game_direct_api.scene_export."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import inspect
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
from preview_mesh import build_geometry, parse_obj
from preview_static import digest, verify_views
from proof_static import check_packet
from verify_geometry import identity, verify_geometry


MAPS_CATALOG = str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:gdatb:preview:1:Maps"))
TAGS = ("Static", "PREVIEW", "Maps")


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
        require(key == scenes.packet_variant(packet) and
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


def material(obj, packet, path, cache, by_id):
    """One mesh datablock, with object-linked slots for actual authored overrides."""
    manifest = packet["manifest"]
    mid = packet["authored"]["slots"][0]["material_id"]
    if obj.material_slots and obj.active_material.get("gdatb_material_id") == mid:
        require(obj.active_material == by_id[mid], "duplicated material")
        return
    override = bool(obj.material_slots)
    if mid in by_id:
        if override:
            obj.material_slots[0].link = "OBJECT"
            obj.material_slots[0].material = by_id[mid]
        else:
            obj.data.materials.append(by_id[mid])
    else:
        params = inspect.signature(materials.apply).parameters
        kwargs = {"cache": cache} if "cache" in params else {}
        if override:
            require("object_link" in params, "object override API unavailable")
            kwargs["object_link"] = True
        materials.apply(obj, manifest, path, **kwargs)
        by_id[mid] = obj.active_material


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
    col.asset_mark()
    col.asset_data.description = (f"Static source projection: {len(plan['placements'])}/{plan['selected']} "
                                  "renderer placements in scope. No gameplay or lightmaps.")
    col.asset_data.catalog_id = MAPS_CATALOG
    for label in TAGS:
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
    for key, item in plan["nodes"].items():
        obj = nodes[key]
        obj.parent = nodes.get(item["parent_id"])
        obj.rotation_mode = "QUATERNION"
        pos, q, scale = scenes.local_axes(item)
        obj.location, obj.rotation_quaternion, obj.scale = pos, Quaternion(q).normalized(), scale

    mesh_by_id, cache, by_id = {}, {}, {}
    for row in plan["placements"]:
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
        material(obj, packet, path, cache, by_id)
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


def portability(asset):
    allowed = {asset.resolve()} if asset else set()
    require(not bpy.data.texts and not bpy.data.actions and not bpy.data.cameras
            and not bpy.data.lights and not bpy.data.armatures
            and all(Path(p).resolve() in allowed for p in bpy.utils.blend_paths(absolute=True, packed=False))
            and all(Path(lib.filepath).resolve() in allowed for lib in bpy.data.libraries)
            and all(data.library is None for data in bpy.data.user_map()), "external scene dependency")
    for image in bpy.data.images:
        require(image.source == "FILE" and not image.is_dirty and len(image.packed_files) == 1,
                "missing or altered packed dependency")
    require(all(layer.material_override is None for layer in bpy.context.scene.view_layers),
            "layer material override")
    for obj in bpy.data.objects:
        require(not obj.modifiers and not obj.constraints and not obj.animation_data
                and obj.matrix_parent_inverse == Matrix.Identity(4)
                and not obj.hide_render and not obj.hide_viewport
                and all(obj.visible_get(view_layer=layer) for layer in bpy.context.scene.view_layers),
                "unexpected transform or hidden object")


def readback(plan, packets, plan_sha, asset=None):
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    col, = scene.collection.children
    require(len(bpy.data.scenes) == 1 and col.name == title(plan)
            and col.get("gdatb_plan_sha256") == plan_sha and col.asset_data
            and col.get("gdatb_missing") == len(plan["omitted"]), "source Collection")
    tags_ok(col, plan, *SCOPE)
    if asset is None:
        require(col.preview and min(col.preview.image_size) > 0 and col.asset_data.catalog_id == MAPS_CATALOG
                and {t.name for t in col.asset_data.tags} == set(TAGS), "missing catalog, tags or preview")
    groups = {child.name: child for child in col.children}
    require(set(groups) == set(scenes.CATEGORIES) and len(bpy.data.collections) == len(groups) + 1,
            "categories")
    nodes = {obj["gdatb_instance_id"]: obj for obj in col.all_objects if obj.type == "EMPTY"}
    placements = {obj["gdatb_renderer_id"]: obj for obj in col.all_objects if obj.type == "MESH"}
    require(len(nodes) + len(placements) == len(col.all_objects) == len(scene.objects) == len(bpy.data.objects)
            and set(nodes) == set(plan["nodes"])
            and set(placements) == {p["renderer_id"] for p in plan["placements"]}, "missing or duplicate object")
    portability(asset)
    source = unity_world(plan["nodes"])
    basis = np.eye(4)[[0, 2, 1, 3]]
    me = ve = 0.
    for key, obj in nodes.items():
        node = plan["nodes"][key]
        tags_ok(obj, node, *TRANSFORM)
        require(obj.parent == nodes.get(node["parent_id"]) and tuple(obj.users_collection) == (col,)
                and obj.rotation_mode == "QUATERNION", "parent or pivot")
        expected = basis @ source(key) @ basis
        me = max(me, verified_delta(expected, np.asarray(obj.matrix_world), 2e-5))
    meshes, mats, packed = {}, {}, {}
    verts = triangles = loops = secondary_loops = override_count = 0
    for r in plan["placements"]:
        key, mid = r["instance_id"], r["mesh_id"]
        obj = placements[r["renderer_id"]]
        tags_ok(obj, r, *PLACEMENT)
        require(obj.parent == nodes[key] and obj.matrix_basis == Matrix.Identity(4)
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
                    and data.uv_layers.active.active_render and all(p.material_index == 0 for p in data.polygons),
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
        mat_id, = r["material_ids"]
        slot, = obj.material_slots
        mat = slot.material
        shared = data.materials[0].get("gdatb_material_id") == mat_id
        require(mat and mat.get("gdatb_material_id") == mat_id
                and slot.link == ("DATA" if shared else "OBJECT")
                and obj.active_material == mat and not mat.animation_data and not mat.node_tree.animation_data,
                "exact per-instance material")
        override_count += int(not shared)
        if mat_id not in mats:
            kwargs = {} if shared else dict(object_link=True)
            proof = materials.verify(obj, packet["manifest"], path, **kwargs)
            packed[proof["texture_id"]] = proof["packed_sha256"]
            if "emission" in proof:
                glow = proof["emission"]
                packed[glow["texture_id"]] = glow["packed_sha256"]
            mats[mat_id] = mat
        require(mats[mat_id] == mat, "material duplicated")
        for filename, field in (("texture.png", "texture_id"), ("emission.png", "emission_texture_id")):
            m = packet["manifest"]
            if field in m:
                require(packed[m[field]] == m["files"][filename], "texture disagrees with source")
    require(len(meshes) == len(bpy.data.meshes) and len(mats) == len(bpy.data.materials)
            and len(packed) == len(bpy.data.images)
            and packed == {im["gdatb_texture_id"]: hashlib.sha256(im.packed_file.data).hexdigest()
                           for im in bpy.data.images}, "surplus or wrong dependencies")
    return dict(transforms=len(nodes), meshes=len(meshes), renderers=len(placements),
                images=len(packed), packed_sha256=packed, materials=len(mats), material_overrides=override_count,
                vertices=verts, triangles=triangles, uv_loops=loops, uv1_loops=secondary_loops,
                max_matrix_error=me, max_world_error=ve)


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
                       asset_tags=list(TAGS), asset_browser_discovered=True), out, allow_nan=False)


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
