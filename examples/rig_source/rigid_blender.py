"""Build or independently replay a reviewed bounded offline rigid prop Action."""

import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT_DIR / "adapters/blender"), str(ROOT_DIR)]
from rig_contract import BUILD, digest, scalar_samples, standalone_origin
from rig_material import image_from_packet, make_material
from rig_oracle import Vertices, error, verify_vertices, world_pose
from rig_source import create_action, mesh_object, transform
from verify_geometry import NORMAL_TOLERANCE
from verify_rig import check_action, check_maps

from adapters.blender.rigid_contract import PROFILE, PROFILES, read_prop
from examples.rig_source.check_color import probe, reference
from examples.worm_pilot.qa_privacy import matches, plaintext
from game_direct_api.dots import loads, require
from game_direct_api.library_blender import catalog

FILENAME = PROFILES[PROFILE].filename
LABEL = PROFILES[PROFILE].label


def source_ids(row):
    p = PROFILES[row["profile"]]
    return {
        "owner": [row["root"]["id"]],
        "root": [p.root],
        "target": [p.target],
        "animator": [row["animator"]["id"]],
        "controller": [row["controller"]["source"]["id"]],
        "clip": [row["clip"]["source"]["id"]],
        "renderer": [p.renderer],
        "mesh": [row["mesh_id"]],
        "material": list(row["materials"]),
        "shader": [m["shader"]["id"] for m in row["materials"].values()],
        "texture": list(row["images"]),
    }


def build(row, out):
    p = PROFILES[row["profile"]]
    rate = row["clip"]["sample_rate"]
    require(
        not out.exists() and not out.is_symlink(), "expected new private prop stage"
    )
    out.mkdir()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    col = bpy.data.collections.new(p.label)
    scene.collection.children.link(col)
    scene.render.fps = int(rate)
    scene.render.fps_base = 1
    scene.frame_start = 1
    scene.frame_end = int(1 + p.stop * rate)
    scene.render.filepath = "x" * 1023
    scene.render.filepath = "//"
    bpy.context.preferences.filepaths.save_version = 0
    col.asset_mark()
    col.asset_data.catalog_id = catalog("Props")
    for tag in ("Animated", "PREVIEW", "Props"):
        col.asset_data.tags.new(tag)
    part = "gate" if row["profile"] == PROFILE else p.part_label
    col.asset_data.description = f"One source-local, single-pass rigid {part} Action. Not a map or runtime controller."
    col["build_id"] = row["build_id"]
    col["status"] = "PREVIEW"
    col["runtime_verified"] = False
    col["direct_source_ids"] = json.dumps(source_ids(row), sort_keys=True)
    targets = {}
    for n in row["nodes"]:
        targets[n["id"]] = transform(col, n, targets)
    xy = standalone_origin(row["profile"], True, row["nodes"][0])
    col["standalone_origin"] = xy
    targets[p.root].delta_location = tuple(-n for n in xy)
    images = {k: image_from_packet(i) for k, i in row["images"].items()}
    mats = {k: make_material(m, images) for k, m in row["materials"].items()}
    (part,) = row["surfaces"]
    obj = mesh_object(col, part, row, mats, targets)
    action = create_action(row["clip"], targets)
    action["source_unkeyed_trs"] = "{}"
    scene.frame_set(1)
    bpy.context.view_layer.update()
    points = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    center = sum(points, Vector()) / len(points)
    extent = max((p - center).length for p in points)
    require(extent > 0, "empty prop mesh")
    for screen in bpy.data.screens:
        for area in screen.areas:
            for slot in area.spaces:
                if slot.type == "FILE_BROWSER" and slot.params:
                    slot.params.directory = b"x" * 2048
                    slot.params.directory = b"//"
            if area.type == "VIEW_3D":
                area.spaces.active.shading.type = "MATERIAL"
                area.spaces.active.overlay.show_overlays = False
                area.spaces.active.region_3d.view_location = center
                area.spaces.active.region_3d.view_distance = 2.6 * extent
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    require(
        "FINISHED"
        in bpy.ops.wm.save_as_mainfile(filepath=str(out / p.filename), compress=True),
        "cannot save prop",
    )


def read_scene(row, append_source=None):
    p = PROFILES[row["profile"]]
    rate = row["clip"]["sample_rate"]
    lanes = 3 * len(p.attrs)
    col = bpy.data.collections[p.label]
    props = source_ids(row)
    allowed = set() if append_source is None else {append_source}
    scene = bpy.context.scene
    require(
        col.asset_data
        and col.asset_data.catalog_id == catalog("Props")
        and {t.name for t in col.asset_data.tags} == {"Animated", "PREVIEW", "Props"}
        and col["build_id"] == BUILD
        and col["status"] == "PREVIEW"
        and not col["runtime_verified"]
        and loads(col["direct_source_ids"]) == props
        and len(col.all_objects) == 1 + len(row["nodes"])
        and not bpy.data.texts
        and not bpy.data.sounds
        and not bpy.data.armatures
        and all(not x.library for x in bpy.data.user_map())
        and all(
            Path(p).resolve() in allowed
            for p in bpy.utils.blend_paths(absolute=True, packed=False)
        )
        and all(Path(x.filepath).resolve() in allowed for x in bpy.data.libraries),
        "wrong portable rigid prop asset scope",
    )
    if append_source is None:
        require(
            (
                scene.render.fps,
                scene.render.fps_base,
                scene.frame_start,
                scene.frame_end,
                scene.frame_current,
            )
            == (rate, 1, 1, 1 + p.stop * rate, 1),
            "wrong authored prop timeline",
        )
    (obj,) = [o for o in col.all_objects if o.type == "MESH"]
    nodes = {o["source_id"]: o for o in col.all_objects if o.type == "EMPTY"}
    require(
        set(nodes) == {n["id"] for n in row["nodes"]}
        and all(
            nodes[n["id"]].parent == nodes.get(n["parent_id"])
            for n in row["nodes"]
        )
        and obj.parent == nodes[p.target]
        and obj["source_renderer"] == p.renderer
        and all(o.is_editable and not o.hide_render for o in col.all_objects)
        and all(o.matrix_parent_inverse == Matrix.Identity(4) for o in col.all_objects)
        and not obj.modifiers
        and not obj.animation_data
        and not obj.data.shape_keys,
        "wrong rigid hierarchy/renderer",
    )
    (part,) = row["surfaces"]
    native = Vertices(row, part)
    mesh = obj.data
    error(
        [list(v.co) for v in mesh.vertices],
        native.base[:, [0, 2, 1]],
        "authored prop vertices",
    )
    require(
        [list(p.vertices) for p in mesh.polygons]
        == [[a, c, b] for a, b, c in part["faces"]],
        "authored prop triangles",
    )
    indices = np.asarray([q.vertex_index for q in mesh.loops])
    expected = np.asarray(part["normals"])[:, [0, 2, 1]]
    norms = np.linalg.norm(expected, axis=1)
    require(
        np.isfinite(norms).all() and (norms > 0).all() and mesh.has_custom_normals,
        "prop normals absent",
    )
    corners = (expected / norms[:, None])[indices]
    got = np.asarray([list(n.vector) for n in mesh.corner_normals])
    normal_error = float(np.max(np.linalg.norm(got - corners, axis=1)))
    require(normal_error <= NORMAL_TOLERANCE, "source prop normal precision")
    require(len(mesh.uv_layers) == len(part["uv"]), "unrepresented prop UV")
    for i, v in enumerate(part["uv"]):
        data = mesh.uv_layers[f"UV{i}"].data
        error([list(q.uv) for q in data], np.asarray(v)[indices], "prop corner UV")
    require(
        all(
            not layer.material_override and obj.visible_get(view_layer=layer)
            for layer in scene.view_layers
        ),
        "prop hidden or overridden",
    )
    graph = check_maps(row, {p.renderer: obj}, append_source)
    assets, key_counts = check_action(row, nodes)
    require(
        len(assets) == 1
        and len(bpy.data.actions[0].slots) == 1
        and len(key_counts) == 1,
        "wrong prop Action scope",
    )
    origin = standalone_origin(row["profile"], True, row["nodes"][0])
    require(list(col["standalone_origin"]) == origin, "wrong prop origin ledger")
    clip = row["clip"]
    times = clip["times"]
    sw = np.eye(4)[[0, 2, 1, 3]]
    dg = bpy.context.evaluated_depsgraph_get()
    max_local = max_world = max_transform = 0.0
    var = set()
    for t, sample in zip(times, scalar_samples(clip), strict=True):
        f = 1 + t * rate
        scene.frame_set(math.floor(f), subframe=f - math.floor(f))
        _, world = world_pose(row, sample)
        for key, node in nodes.items():
            mat = np.asarray(node.evaluated_get(dg).matrix_world, dtype=float)
            mat[:3, 3] += origin
            max_transform = max(
                max_transform,
                error(mat, sw @ world[key] @ sw, "source prop Transform", 2e-5),
            )
        solved = nodes[p.target].evaluated_get(dg)
        var.add(tuple(solved.location) + tuple(solved.scale))
        near, far = verify_vertices(obj, native, world, dg, origin=origin)
        max_local, max_world = max(max_local, near), max(max_world, far)
    require(len(var) > 1, "authored prop motion did not play")
    scene.frame_set(1)
    return {
        "source_frames": len(times),
        "scalar_checks": len(times) * lanes,
        "vertex_checks": len(native.base) * len(times),
        "max_local": max_local,
        "max_world": max_world,
        "max_transform": max_transform,
        "distinct_evaluated_states": len(var),
        "authored_keys": next(iter(key_counts.values())),
        "slots": 1,
        "curves": lanes,
        "source_action": assets[0],
        "source_normals": len(indices),
        "max_corner_normal": normal_error,
        "packed": len(bpy.data.images),
        "material_proof": graph,
    }


def verify(row, packet_sha, artifact, witness, report):
    p = PROFILES[row["profile"]]
    source = loads(witness.read_bytes())
    require(
        source["packet_sha256"] == packet_sha
        and source["runtime_verified"] is False
        and source["animator_id"] == row["animator"]["id"]
        and source["clip_id"] == row["clip"]["source"]["id"]
        and source["renderer_id"] == p.renderer
        and source["source_files"] == 77,
        "missing independent prop source witness",
    )
    raw_sha = digest(artifact.read_bytes())
    require(
        not any(matches(plaintext(artifact)).values()), "private path in prop artifact"
    )
    with bpy.data.libraries.load(str(artifact), link=False, assets_only=True) as (
        visible,
        _,
    ):
        require(
            visible.collections == [p.label]
            and visible.actions == [row["clip"]["name"]],
            "prop Action or Collection not discoverable",
        )
    bpy.ops.wm.open_mainfile(filepath=str(artifact), load_ui=True, use_scripts=False)
    reopen = read_scene(row)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = int(row["clip"]["sample_rate"])
    with tempfile.TemporaryDirectory(prefix="rigid-prop-reopen-") as private:
        copy = (Path(private) / p.filename).resolve()
        shutil.copyfile(artifact, copy)
        require(digest(copy.read_bytes()) == raw_sha, "wrong Append copy")
        require(
            "FINISHED"
            in bpy.ops.wm.append(
                directory=str(copy / "Collection") + os.sep,
                filename=p.label,
                link=False,
                do_reuse_local_id=False,
                use_recursive=True,
                clear_asset_data=False,
            ),
            "prop Append",
        )
    require(not copy.parent.exists(), "Append source retained")
    appended = read_scene(row, copy)
    require(
        reopen == appended
        and reopen["scalar_checks"] == source["scalar_comparisons"]
        and reopen["vertex_checks"] == source["vertices"] * source["source_instants"],
        "prop playback changed across independent passes",
    )
    bpy.ops.wm.open_mainfile(filepath=str(artifact), load_ui=False, use_scripts=False)
    col = bpy.data.collections[p.label]
    (obj,) = [x for x in col.all_objects if x.type == "MESH"]
    obj.hide_render = True
    (part,) = row["surfaces"]
    native_mat = row["materials"][part["material_id"]]
    color = probe(
        obj, part, native_mat, {k: reference(i) for k, i in row["images"].items()}
    )
    require(
        color["backface_culled"] and digest(artifact.read_bytes()) == raw_sha,
        "saved artifact/color witness changed",
    )
    data = {
        "schema": "gdatb.rigid-local-preview.v1",
        "kind": "animated_prop",
        "status": "PREVIEW",
        "ready": False,
        "runtime_verified": False,
        "scope": f"one authored local rigid {p.part_label} Action; scene context and runtime excluded",
        "game_id": "wz2",
        "build_id": BUILD,
        "file": p.filename,
        "collection": p.label,
        "source_asset_browser": True,
        "sha256": raw_sha,
        "size_bytes": artifact.stat().st_size,
        "blender": bpy.app.version_string,
        "source_report": source,
        "direct_ids": source_ids(row),
        "source_packet_sha256": packet_sha,
        "checks": {
            "reopen": reopen,
            "append": dict(appended, removed_source_before_playback=True),
        },
        "swatches": color,
        "material_maps": {k: i["output_sha256"] for k, i in row["images"].items()},
    }
    body = json.dumps(data, sort_keys=True, allow_nan=False)
    require(not any(matches(body.encode()).values()), "private path in prop receipt")
    with report.open("x") as out:
        out.write(body + "\n")
    print(
        "RIGID_PROP_PREVIEW",
        raw_sha,
        appended["source_frames"],
        appended["vertex_checks"],
        appended["authored_keys"],
        appended["max_world"],
        flush=True,
    )


def main():
    pos = sys.argv.index("--")
    require(
        bpy.app.background
        and "--disable-autoexec" in sys.argv[:pos]
        and "--factory-startup" in sys.argv[:pos]
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
        "scripts off",
    )
    mode, packet, sha, artifact, *args = sys.argv[pos + 1 :]
    row = read_prop(packet, sha)
    if mode == "build" and not args:
        build(row, Path(artifact))
    else:
        require(mode == "verify" and len(args) == 2, "wrong prop QA arguments")
        verify(row, sha, Path(artifact).resolve(), *(Path(a) for a in args))


if __name__ == "__main__":
    main()
