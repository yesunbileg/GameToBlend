"""Exercise inactive native activation previews in real Blender."""
import os
from pathlib import Path
import subprocess


def test_initially_inactive_preview_keeps_source_state(required_blender, tmp_path):
    root = Path(__file__).resolve().parents[1]
    probe = tmp_path / "probe.py"
    probe.write_text(f"""
import bpy
import sys
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0, {str(root)!r})
from gametoblend.blender_worker import thumbnail, verify_preview_center, visual_activation_drivers

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
lib = bpy.data.collections.new("Display")
scene.collection.children.link(lib)
lib.asset_mark()
node = bpy.data.objects.new("Activation owner", None)
lib.objects.link(node)
node["unity_id"] = "owner"
node["unity_active_self"] = False
mesh = bpy.data.meshes.new("Display Shape")
mesh.from_pydata([(0, 0, 0), (4, 0, 0), (4, 0, 3), (0, 0, 3)], [], [(0, 1, 2, 3)])
obj = bpy.data.objects.new("Display", mesh)
lib.objects.link(obj)
obj.parent = node
obj.location = (5, 0, 1)
obj.hide_render = True
visual_activation_drivers(
    {{"actions": [{{"curves": [{{"node": "owner", "path": "activation"}}]}}]}},
    {{"owner": node}}, [(obj, {{"enabled": False, "component_enabled": True}})],
)
lower_lod = bpy.data.objects.new("Excluded Lower LOD", mesh)
lib.objects.link(lower_lod)
lower_lod.location = (200, 0, 0)
lower_lod.hide_render = True
lower_lod.hide_viewport = True
lower_lod["unity_lod_preview_visible"] = False
lower_lod["unity_static_viewport_visibility"] = True
mod, = obj.modifiers
drivers = obj.animation_data.drivers
seen = []
def evaluated():
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    actual = obj.evaluated_get(deps)
    return len(actual.data.vertices), actual.hide_render

assert evaluated() == (0, True)
def observe(scene, *_):
    seen.append((evaluated(), lower_lod.hide_render, lower_lod.hide_viewport))

bpy.app.handlers.render_pre.append(observe)
try:
    filename = Path({str(tmp_path)!r}) / "thumbnail.png"
    thumbnail(lib, [obj, lower_lod], filename)
finally:
    bpy.app.handlers.render_pre.remove(observe)
assert seen == [((4, False), True, True)], seen
assert evaluated() == (0, True) and obj.hide_render
assert all(not curve.mute for curve in drivers) and mod.show_viewport and mod.show_render
assert node["unity_active_self"] == 0.
assert scene.camera is None and not bpy.data.cameras
assert filename.is_file() and min(lib.preview.image_size) > 0
image = bpy.data.images.load(str(filename))
pixels = list(image.pixels)
rgb = pixels[:3]
assert sum(any(abs(pixels[i + j] - rgb[j]) > .1 for j in range(3))
           for i in range(0, len(pixels), 4)) > 1_000, "thumbnail is blank"
with patch("gametoblend.blender_worker._thumbnail_visible", side_effect=RuntimeError("synthetic failure")):
    try:
        thumbnail(lib, [obj, lower_lod], filename)
    except RuntimeError as exc:
        assert str(exc) == "synthetic failure"
    else:
        raise AssertionError("Expected thumbnail failure")
assert evaluated() == (0, True)
assert all(not curve.mute for curve in drivers) and mod.show_viewport and mod.show_render
assert lower_lod.hide_render and lower_lod.hide_viewport
verify_preview_center(lib.objects)
assert evaluated() == (0, True)
blend = filename.with_suffix(".blend")
bpy.ops.wm.save_as_mainfile(filepath=str(blend))
bpy.ops.wm.open_mainfile(filepath=str(blend))
lib = bpy.data.collections["Display"]
obj = bpy.data.objects["Display"]
node = bpy.data.objects["Activation owner"]
verify_preview_center(lib.objects)
assert evaluated() == (0, True)
node["unity_active_self"] = 1.
node.update_tag()
assert evaluated() == (4, False)
""")
    result = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec",
         "-t", "1", "--python-exit-code", "73", "--python", str(probe)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
             "XDG_CONFIG_HOME": str(tmp_path / "config")},
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
