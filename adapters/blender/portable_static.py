"""Upright, editable presentation for an object-local static PREVIEW.

Only the object and saved UI change. Never rotate the stored coordinates,
bake a pivot, synthesize a texture, or promote a packet to READY here.
"""
import math
import os

import bpy
from mathutils import Euler, Vector

from verify_geometry import require


def basis():
    return Euler((math.pi / 2, 0, 0)).to_matrix().to_4x4()


def frame(obj):
    obj.rotation_euler.x = math.pi / 2
    bpy.context.view_layer.update()
    transform = obj.matrix_world
    center = transform @ ((Vector(obj.bound_box[0]) + Vector(obj.bound_box[6])) / 2)
    normals = [(transform.to_3x3() @ p.normal, p.area) for p in obj.data.polygons]
    # Score front-facing projected area, including bottom views for ceiling parts.
    candidates = [(0.57, -1, 0.43), (-0.57, 1, 0.43), (1, 0.57, 0.43), (-1, -0.57, 0.43),
                  (0.46, -0.62, 1.2), (-0.46, 0.62, 1.2), (0.46, -0.62, -1.2), (-0.46, 0.62, -1.2)]
    views = [Vector(v).normalized() for v in candidates]
    scores = [sum(max(0, n.dot(v)) * a for n, a in normals) for v in views]
    best = max(scores)
    require(math.isfinite(best) and best > 0, "front-facing area")
    direction = next(v for v, score in zip(views, scores) if score >= 0.91 * best)
    view = (-direction).to_track_quat("-Z", "Y")
    # Replace full fixed-length fields first so a shorter relative path cannot
    # leave the tail of an absolute directory in the saved Blender structure.
    bpy.context.scene.render.filepath = "x" * 1023
    bpy.context.scene.render.filepath = "//"
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "FILE_BROWSER" and space.params:
                    space.params.directory = b"x" * 2048
                    space.params.directory = b"//"
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_location = center
                space.region_3d.view_rotation = view
                space.region_3d.view_distance *= 0.82
                overlay = space.overlay
                overlay.show_overlays = True  # Maintain vertex and edge visibility in Edit Mode.
                overlay.show_floor = overlay.show_cursor = overlay.show_outline_selected = False
                overlay.show_axis_x = overlay.show_axis_y = overlay.show_axis_z = False
    return center, view


def verify_saved(path, framing, validate):
    """Check the serialized transform, original mesh and packed shader before publication."""
    from library_asset import saved_edit
    from preview_static import digest, verify_views

    initial = digest(path)
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True,
                                                   use_scripts=False), "portable reopen")
    name, material = validate(None)
    obj = bpy.context.scene.objects[0]
    require(obj.select_get() and obj == bpy.context.view_layer.objects.active
            and obj.is_editable and obj.data.is_editable
            and all(m.is_editable for m in obj.data.materials), "active editable object")
    center, view = framing
    verify_views()
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            region = space.region_3d
            require(space.overlay.show_overlays and (region.view_location - center).length < 1e-5
                    and abs(region.view_rotation.dot(view)) > 0.99999, "saved framing")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    require(not bpy.data.objects and not bpy.data.images and not bpy.data.materials, "fresh scene")
    require("FINISHED" in bpy.ops.wm.append(directory=str(path / "Object") + os.sep,
                                             filename=name, link=False, do_reuse_local_id=False,
                                             use_recursive=True), "portable Append")
    require(validate(path) == (name, material), "Append preserves geometry and material")
    require(saved_edit({"file": path}) and digest(path) == initial, "portable edit and reopen")
