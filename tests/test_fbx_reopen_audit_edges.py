import subprocess
from pathlib import Path

from gametoblend.isolation import blender_executable


def test_fbx_reopen_audit_detects_muted_motion_curve(tmp_path):
    blender = blender_executable()
    assert blender, "Blender is required; set GAMETOBLEND_BLENDER"
    script = tmp_path / "fbx_reopen_audit.py"
    script.write_text(r'''
from pathlib import Path
import sys

import bpy

sys.path.insert(0, sys.argv[-1])
from gametoblend.blender_worker import action_channels, fbx_signature

def x_motion(action):
    curve, = [curve for _, channel in action_channels(action) for curve in channel
              if curve.data_path == "location" and curve.array_index == 0]
    return curve


stage = Path(__file__).parent
bpy.ops.wm.read_factory_settings(use_empty=True)
mesh = bpy.data.meshes.new("Triangle")
mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
mover = bpy.data.objects.new("Mover", mesh)
bpy.context.scene.collection.objects.link(mover)
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 5
for frame, value in ((1, 0.), (5, 2.)):
    mover.location.x = value
    mover.keyframe_insert(data_path="location", index=0, frame=frame)
fbx = stage / "motion.fbx"
bpy.ops.export_scene.fbx(filepath=str(fbx), bake_anim_use_all_actions=False,
                         bake_anim_use_nla_strips=False, bake_anim_simplify_factor=0.)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(fbx), anim_offset=0.0)
scene = bpy.context.scene
lib = bpy.data.collections.new("Packaged")
scene.collection.children.link(lib)
mover = bpy.data.objects["Mover"]
for collection in list(mover.users_collection):
    collection.objects.unlink(mover)
lib.objects.link(mover)
action = mover.animation_data.action
first, last = [int(value) for value in action.frame_range]
scene.frame_set(first)
action_name = action.name
signature = fbx_signature(lib)
clean = stage / "clean.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(clean))
bpy.ops.wm.open_mainfile(filepath=str(clean), use_scripts=False)
lib = bpy.data.collections["Packaged"]
mover = lib.objects["Mover"]
assert fbx_signature(lib) == signature, "unmodified FBX audit differs after reopening"
action = mover.animation_data.action
curve = x_motion(action)
curve.mute = True
saved = stage / "muted.blend"
bpy.ops.wm.save_as_mainfile(filepath=str(saved))
bpy.ops.wm.open_mainfile(filepath=str(saved), use_scripts=False)
lib = bpy.data.collections["Packaged"]
mover = lib.objects["Mover"]
assert mover.animation_data.action.name == action_name
muted_signature = fbx_signature(lib)
scene = bpy.context.scene
scene.frame_set(last)
muted = mover.evaluated_get(bpy.context.evaluated_depsgraph_get()).location.x
action = mover.animation_data.action
curve = x_motion(action)
assert curve.mute
curve.mute = False
scene.frame_set(first)
scene.frame_set(last)
active = mover.evaluated_get(bpy.context.evaluated_depsgraph_get()).location.x
assert abs(active - muted) > 1.9, (first, last, active, muted)
assert muted_signature != signature, f"reopen audit accepted FBX motion loss: {active=} {muted=}"
''')
    result = subprocess.run(
        [str(blender), "--background", "--threads", "2", "--factory-startup", "--disable-autoexec",
         "--python-exit-code", "90", "--python", str(script), "--", str(Path(__file__).resolve().parents[1])],
        capture_output=True, text=True, timeout=70,
    )
    assert result.returncode == 0, result.stdout + result.stderr
