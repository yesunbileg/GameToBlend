"""Check thumbnail and saved viewport framing across source unit scales."""
import os
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("size", [0.0002, 20_000.], ids=["miniature", "large"])
def test_camera_respects_source_asset_scale(required_blender, tmp_path, size):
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

size = {size!r}
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
collection = bpy.data.collections.new("Preview Asset")
scene.collection.children.link(collection)
collection.asset_mark()
mesh = bpy.data.meshes.new("Panel")
corners = [(0., 0., 0.), (size, 0., 0.), (size, size, 0.), (0., size, 0.)]
mesh.from_pydata(corners, [], [(0, 1, 2, 3)])
obj = bpy.data.objects.new(mesh.name, mesh)
collection.objects.link(obj)
obj.location = (3 * size, -2 * size, size)
original = obj.matrix_basis.copy()
world = [original @ Vector(c) for c in corners]
frames = []

def observe(scene, *_):
    projected = [world_to_camera_view(scene, scene.camera, point) for point in world]
    frames.append(max(max(p[axis] for p in projected) - min(p[axis] for p in projected)
                      for axis in (0, 1)))

bpy.app.handlers.render_pre.append(observe)
image = Path({str(tmp_path)!r}) / "thumbnail.png"
try:
    thumbnail(collection, [obj], image)
finally:
    bpy.app.handlers.render_pre.remove(observe)
fraction, = frames
print("Thumbnail occupancy", size, fraction, flush=True)
assert .89 <= fraction <= .93, fraction
assert obj.matrix_basis == original and scene.camera is None and not bpy.data.cameras
loaded = bpy.data.images.load(str(image))
pixels = list(loaded.pixels)
assert sum(any(abs(pixels[p+j]-pixels[j]) > .1 for j in range(3))
           for p in range(0, len(pixels), 4)) > 1000, "thumbnail is blank"
bpy.data.images.remove(loaded)

blend = image.with_suffix(".blend")
bpy.ops.wm.save_as_mainfile(filepath=str(blend))
bpy.ops.wm.open_mainfile(filepath=str(blend))
view = next(a.spaces.active for a in bpy.data.screens["Layout"].areas if a.type == "VIEW_3D")
region = view.region_3d
center = sum(world, Vector((0., 0., 0.))) / 4
assert (region.view_location - center).length < size * 1e-4
assert .5 * size < region.view_distance < 4 * size, region.view_distance
direction = region.view_rotation @ Vector((0., 0., 1.))
distances = [region.view_distance - (point - center).dot(direction) for point in world]
assert view.clip_start < min(distances) <= max(distances) < view.clip_end, (
    view.clip_start, distances, view.clip_end
)
print("Saved viewport distance and clips", region.view_distance, view.clip_start, view.clip_end, flush=True)
""")
    result = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec",
         "-t", "1", "--python-exit-code", "73", "--python", str(script)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
             "XDG_CONFIG_HOME": str(tmp_path / "config")},
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
