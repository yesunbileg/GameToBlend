"""Timing edge regression for native Unity Collection Append (not FBX previews)."""
from pathlib import Path
import subprocess

from gametoblend.isolation import blender_executable


def test_native_append_rejected_retime_preserves_trimmed_clip(tmp_path):
    blender = blender_executable()
    assert blender is not None, "Set GAMETOBLEND_BLENDER to test Blender Append"
    script = tmp_path / "trimmed_native_append.py"
    script.write_text(r"""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, sys.argv[-1])
from gametoblend.blender_retime import note_native_timebase, retime_collection
from gametoblend.blender_worker import actions_for_nodes

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 30
collection = bpy.data.collections.new("Trimmed motion")
scene.collection.children.link(collection)
owner = bpy.data.objects.new("Mover", None)
collection.objects.link(owner)
actions_for_nodes({"actions": [{
    "id": "move", "name": "move", "owner": "mover", "wrap": 1, "duration": 1.,
    "curves": [{"node": "mover", "path": "location", "channels": [
        [[0., 0., 0., 0., "LINEAR", 0.],
         [1., 6. if axis == 0 else 0., 0., 0., "LINEAR", 0.]] for axis in range(3)]}],
}]}, {"mover": owner}, {})
owner.animation_data.nla_tracks[-1].strips[0].mute = False
note_native_timebase(collection, 30)
saved = Path(__file__).with_name("native.blend")
bpy.ops.wm.save_as_mainfile(filepath=str(saved))

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 60
with bpy.data.libraries.load(str(saved), link=False) as (_, target):
    target.collections = ["Trimmed motion"]
collection, = target.collections
scene.collection.children.link(collection)
assert retime_collection(collection, scene) == 2
owner = collection.objects["Mover"]
rest, track = owner.animation_data.nla_tracks
strip, = track.strips
assert tuple(strip.action.frame_range) == (1., 31.)
assert (strip.frame_start, strip.frame_end, strip.scale) == (1., 61., 2.)
# Trim the playback window without rewriting the source keys or timing scale.
strip.frame_end_raw = 40.
def mapping(s):
    return s.frame_start, s.frame_end, s.scale
before = mapping(strip), mapping(rest.strips[0])
assert before[0] == (1., 40., 2.)
scene.render.fps = 24
try:
    retime_collection(collection, scene)
except ValueError:
    pass
else:
    raise AssertionError("Manually trimmed strip must not be retimed")
after = mapping(strip), mapping(rest.strips[0])
scene.render.fps = 60
scene.frame_set(45)
x = owner.evaluated_get(bpy.context.evaluated_depsgraph_get()).location.x
assert after == before, f"Rejected retime mutated playback from {before} to {after}; x={x} at 44/60s"
assert abs(x) < 1e-6, f"Trimmed take must be inactive past 0.65s; got x={x}"
assert retime_collection(collection, scene) == 0
print("Source action [1,31] at 30 FPS, edited Append [1,40] unchanged at 60 FPS; x=0 at 44/60s.")
""")
    repo = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [str(blender), "--background", "--threads", "2", "--factory-startup",
         "--disable-autoexec", "--python-exit-code", "90", "--python", str(script),
         "--", str(repo)],
        capture_output=True, text=True, timeout=60,
    )
    log = result.stdout + result.stderr
    assert result.returncode == 0, log
    assert "edited Append [1,40] unchanged" in log
