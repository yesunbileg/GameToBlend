"""Check Blender's actual thumbnail camera without changing asset geometry."""
import os
from pathlib import Path
import subprocess


def test_thumbnail_fits_both_orientations(required_blender, tmp_path):
    repo = Path(__file__).resolve().parents[1]
    script = tmp_path / "probe.py"
    script.write_text(f"""
import sys
sys.path.insert(0, {str(repo)!r})
from pathlib import Path
import bpy
from bpy_extras.object_utils import world_to_camera_view
from gametoblend.blender_worker import thumbnail
from mathutils import Vector

for i, (width, height) in enumerate(((10, .1), (.1, 10))):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    collection = bpy.data.collections.new("Preview Asset")
    scene.collection.children.link(collection)
    collection.asset_mark()
    mesh = bpy.data.meshes.new("Thin rectangle")
    corners = [(-width/2, -height/2, 0), (width/2, -height/2, 0),
               (width/2, height/2, 0), (-width/2, height/2, 0)]
    mesh.from_pydata(corners, [], [(0, 1, 2, 3)])
    obj = bpy.data.objects.new(mesh.name, mesh)
    collection.objects.link(obj)
    obj.location = (6, 3, 1)
    original = obj.matrix_basis.copy()
    world = [original @ Vector(c) for c in corners]
    frames = []

    def observe(scene, *_):
        projected = [world_to_camera_view(scene, scene.camera, point) for point in world]
        frames.append([(min(p[axis] for p in projected), max(p[axis] for p in projected))
                       for axis in (0, 1)])

    bpy.app.handlers.render_pre.append(observe)
    try:
        image = Path({str(tmp_path)!r}) / f"thumbnail-{{i}}.png"
        thumbnail(collection, [obj], image)
    finally:
        bpy.app.handlers.render_pre.remove(observe)
    assert frames and image.is_file() and min(collection.preview.image_size) > 0
    frame, = frames
    fraction = max(high-low for low, high in frame)
    print("Thumbnail orientation and occupancy:", i, fraction, flush=True)
    assert .89 <= fraction <= .93, (i, fraction)
    assert all(abs((low+high)/2 - .5) < 1e-4 for low, high in frame), frame
    assert scene.camera is None and not obj.hide_render and obj.matrix_basis == original
    assert len(bpy.data.cameras) == 0
""")
    result = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec",
         "-t", "1", "--python-exit-code", "73", "--python", str(script)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
             "XDG_CONFIG_HOME": str(tmp_path / "config")},
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
