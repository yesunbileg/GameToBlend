"""Round-trip native Actions must contain only the channels for their own source slot."""
from pathlib import Path
import subprocess


def test_reopen_and_append_reject_surplus_native_action_channels(tmp_path, required_blender):
    probe = tmp_path / "channels.py"
    probe.write_text(r"""
import sys
from pathlib import Path
import bpy

sys.path.insert(0, sys.argv[-1])
from gametoblend.blender_worker import actions_for_nodes, verify_actions
from gametoblend.common import Hold

bpy.ops.wm.read_factory_settings(use_empty=True)
collection = bpy.data.collections.new("Clock")
collection.asset_mark()
bpy.context.scene.collection.children.link(collection)
source_nodes = []
for name in ("Lift", "Twin", "Dial", "Hand"):
    obj = bpy.data.objects.new(name, None)
    obj["unity_active_self"] = True
    obj.rotation_mode = "QUATERNION"
    if name == "Lift":
        obj.location = (2.5, -1., 3.)
    source_nodes.append({"id": name, "position": (2.5, 3., -1.) if name == "Lift" else (0., 0., 0.),
                         "scale": (1., 1., 1.), "rotation": (0., 0., 0., 1.), "active_self": True})
    collection.objects.link(obj)

def keys(a, b):
    return [[0., a, 0., 0., "LINEAR", 0.], [1., b, 0., 0., "LINEAR", 0.]]

zero = keys(0., 0.)
clips = [
    {"id": "tick", "name": "Tick", "owner": "clock", "wrap": 1, "duration": 1., "encoding": "packed",
     "curves": [
         {"node": "Lift", "path": "location", "channels": [keys(0., 2.), zero, zero]},
         {"node": "Twin", "path": "location", "channels": [keys(0., 2.), zero, zero]},
         {"node": "Dial", "path": "rotation_euler", "rotation_order": "YXZ",
          "channels": [zero, keys(0., 45.), zero]},
         {"node": "Hand", "path": "rotation_quaternion", "channels": [zero, zero, zero, keys(1., 1.)]},
     ]},
    {"id": "reset", "name": "Reset", "owner": "clock", "wrap": 1,
     "curves": [{"node": "Lift", "path": "location",
                 "keys": [[t, (x, 0., 0.), (0.,)*3, (0.,)*3] for t, x in [(0., 2.), (1., 0.)]]}]},
]
dependencies = {clip["id"]: {"file": "synthetic", "path_id": i} for i, clip in enumerate(clips)}
actions_for_nodes({"actions": clips}, collection.objects, {})
file = Path(__file__).with_suffix(".blend")
bpy.ops.wm.save_as_mainfile(filepath=str(file))

def strip(name, clip_id):
    return next(s for t in nodes[name].animation_data.nla_tracks for s in t.strips
                if s.action.get("unity_id") == clip_id)

def channels(strip):
    if hasattr(strip.action, "slots"):
        return strip.action.layers[0].strips[0].channelbag(strip.action_slot).fcurves
    return strip.action.fcurves

def verify():
    verify_actions(clips, nodes, {}, [], [], dependencies, appended=append, source_nodes=source_nodes)

def reject(case):
    try:
        verify()
    except Hold as exc:
        assert any(word in str(exc).lower() for word in ("channel", "slot", "rest")), (case, exc)
    else:
        accepted.append((append, case))

accepted = []
for append in (False, True):
    if append:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(file), link=False, assets_only=True) as (_, dst):
            dst.collections = ["Clock"]
        bpy.context.scene.collection.children.link(dst.collections[0])
    else:
        bpy.ops.wm.open_mainfile(filepath=str(file), use_scripts=False)
    nodes = {o.name: o for o in bpy.data.collections["Clock"].objects}
    verify()
    # A quaternion needs a generated mode key; a stable Euler order must not gain one.
    assert channels(strip("Hand", "tick")).find("rotation_mode") is not None
    assert channels(strip("Dial", "tick")).find("rotation_mode") is None
    # A second, numerically identical default still has no basis in this clip.
    helper = channels(strip("Hand", "tick")).find("rotation_mode")
    point = helper.keyframe_points.insert(16., helper.keyframe_points[0].co[1])
    reject("extra mode key")
    helper.keyframe_points.remove(point)
    verify()
    for name, clip_id, path, value in [
        ("Lift", "tick", "scale", 3.), ("Lift", "reset", "scale", 3.),
        ("Lift", None, "scale", 1.),  # generated rest pose, at the default value
        ("Dial", "tick", "rotation_mode", bpy.types.Object.bl_rna.properties["rotation_mode"].enum_items["YXZ"].value),
    ]:
        target = strip(name, clip_id)
        curves = channels(target)
        extra = curves.new(path, index=0)
        extra.keyframe_points.insert(1., value)
        extra.update_autoflags(nodes[name])
        reject((name, clip_id, path))
        curves.remove(extra)
        if path == "rotation_mode":
            nodes[name].rotation_mode = "YXZ"
        verify()
    # Let the other source strips override Lift while active. Its reset
    # strip still has to restore the saved rest pose at every later frame.
    rest = strip("Lift", None)
    track = nodes["Lift"].animation_data.nla_tracks[0]
    reset = channels(rest).find("location", index=0)
    for target, field, changed in [
        (track, "lock", False), (track, "mute", True), (rest, "mute", True),
        (rest, "extrapolation", "NOTHING"), (rest, "frame_end", 3.),
        (rest, "use_reverse", True), (reset, "mute", True),
        (reset.keyframe_points[0], "interpolation", "LINEAR"),
        (reset.keyframe_points[1], "co", (2., 3.)),
        (reset.keyframe_points[1], "co", (3., 2.5)),
    ]:
        original = getattr(target, field)
        if field == "co":
            original = tuple(original)
        setattr(target, field, changed)
        reject(("rest", field, changed))
        setattr(target, field, original)
        verify()
    point = reset.keyframe_points.insert(1.5, 0.)
    reject("extra rest key")
    reset.keyframe_points.remove(point)
    verify()
    # Two matching but wrong rest keys must not redefine the reference.
    for key in reset.keyframe_points:
        key.co.y = 9.
    bpy.context.scene.frame_set(1)
    reject("wrong constant rest value")
    for key in reset.keyframe_points:
        key.co.y = 2.5
    bpy.context.scene.frame_set(1)
    verify()
    action = strip("Lift", "tick").action
    if hasattr(action, "slots"):
        assert len(action.slots) == 4
        twin = strip("Twin", "tick")
        original = twin.action_slot
        twin.action_slot = strip("Lift", "tick").action_slot
        reject("aliased slot with identical curves")
        twin.action_slot = original
        verify()
        orphan = action.slots.new(id_type="OBJECT", name="Orphan")
        bag = action.layers[0].strips[0].channelbag(orphan, ensure=True)
        bag.fcurves.new("scale", index=1).keyframe_points.insert(1., 5.)
        reject("unclaimed slot")
assert not accepted, ("non-source channels passed QA", accepted)
""")
    result = subprocess.run(
        [required_blender, "-b", "--disable-autoexec", "--factory-startup", "-t", "1",
         "--python-exit-code", "55", "--python", str(probe), "--", str(Path(__file__).resolve().parents[1])],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
