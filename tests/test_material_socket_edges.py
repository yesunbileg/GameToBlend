"""Check actual Blender texture paths, not only the saved link/default metadata."""

import os
from pathlib import Path
import subprocess


def test_muted_base_tint_changes_render_and_fails_reopen_verification(required_blender, tmp_path):
    script = """
import hashlib
import sys
from pathlib import Path

import bpy

root, scratch = sys.argv[sys.argv.index("--") + 1:]
sys.path.insert(0, root)
from gametoblend.blender_worker import assign_material, verify_material
from gametoblend.common import Hold
from gametoblend.materials import plan_material

scratch = Path(scratch)
spec = plan_material(
    "panel", "Authored Panel", "Universal Render Pipeline/Unlit", "shader",
    textures={"_BaseMap": {"reference": [0, "1"], "scale": [1, 1], "offset": [0, 0]}},
    floats={}, ints={}, colors={"_BaseColor": (.125, .5, .875, 1)},
    keywords=[], render_queue=-1, preview=False,
    resolve_texture=lambda *_: {"image": "base-image", "scale": [1, 1], "offset": [0, 0]},
)
image = bpy.data.images.new("Synthetic White", width=2, height=2, alpha=True)
image.pixels[:] = [1, 1, 1, 1] * 4
image.filepath_raw = str(scratch / "white.png")
image.file_format = "PNG"
image.save()
image = bpy.data.images.load(image.filepath_raw, check_existing=False)
image.alpha_mode = "CHANNEL_PACKED"
image.pack()
images = {"base-image": {
    "color_space": 1, "alpha_mode": "CHANNEL_PACKED", "filter": 0, "wrap": 0,
    "sha256": hashlib.sha256(image.packed_file.data).hexdigest(), "size": list(image.size),
}}
material = assign_material(spec, {"base-image": image}, images)
name = material.name
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
bpy.ops.mesh.primitive_plane_add(size=2)
bpy.context.object.data.materials.append(material)
bpy.ops.object.camera_add(location=(0, 0, 2), rotation=(0, 0, 0))
scene = bpy.context.scene
scene.camera = bpy.context.object
scene.camera.data.type = "ORTHO"
scene.camera.data.ortho_scale = 1
scene.render.engine = "CYCLES"
scene.cycles.samples = 1
scene.cycles.use_denoising = False
scene.view_settings.view_transform = "Standard"
scene.render.resolution_x = scene.render.resolution_y = 8
scene.render.resolution_percentage = 100

def reopen_and_render(label):
    path = str(scratch / (label + ".blend"))
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
    render_path = str(scratch / (label + ".png"))
    bpy.context.scene.render.filepath = render_path
    bpy.ops.render.render(write_still=True)
    rendered = bpy.data.images.load(render_path, check_existing=False)
    return tuple(rendered.pixels[(4 * 8 + 4) * 4: (4 * 8 + 4) * 4 + 3])

control = reopen_and_render("control")
material = bpy.data.materials[name]
verify_material(material, spec, images)
material.node_tree.nodes["Source Tint"].mute = True
mutated = reopen_and_render("muted")
material = bpy.data.materials[name]
tint = material.node_tree.nodes["Source Tint"]
assert tint.mute and tint.inputs[1].is_linked and tint.outputs[0].is_linked
assert mutated[0] - control[0] > .3, (control, mutated)
print("Reopened authored RGB:", control, "muted RGB:", mutated, flush=True)
try:
    verify_material(material, spec, images)
except Hold as exc:
    assert "muted" in str(exc)
else:
    raise AssertionError("Material verification accepted the muted tint despite the measured color change")


for failure in ("muted image", "disconnected active output"):
    bpy.ops.wm.open_mainfile(filepath=str(scratch / "control.blend"), use_scripts=False)
    modified = bpy.data.materials[name]
    nodes = modified.node_tree.nodes
    if failure == "muted image":
        nodes["Source Base Texture"].mute = True
    else:
        nodes.new("ShaderNodeOutputMaterial").is_active_output = True
    path = str(scratch / (failure + ".blend"))
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
    try:
        verify_material(bpy.data.materials[name], spec, images)
    except Hold:
        pass
    else:
        raise AssertionError(f"Material verification accepted {failure}")
"""
    result = subprocess.run(
        [str(required_blender), "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
         "--python-exit-code", "73", "--python-expr", script, "--",
         str(Path(__file__).resolve().parents[1]), str(tmp_path)],
        env={**os.environ, "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
             "XDG_CONFIG_HOME": str(tmp_path / "config")},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
