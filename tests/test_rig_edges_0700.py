"""Saved native skin canary: structural faults invisible at the bind pose."""
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scale", [1., .01, 100.])
def test_native_skin_reopens_appends_and_rejects_disabled_deformation(tmp_path, required_blender, scale):
    script = tmp_path / "native_skin.py"
    script.write_text(r'''
from pathlib import Path
import sys

import bpy
from mathutils import Matrix
sys.path.insert(0, sys.argv[-2])
scale = float(sys.argv[-1])
from gametoblend.blender_worker import bind_frame, create_skin, tag, verify_skin
from gametoblend.common import Hold

bpy.ops.wm.read_factory_settings(use_empty=True)
collection = bpy.data.collections.new("Synthetic rig")
bpy.context.scene.collection.children.link(collection)
collection.asset_mark()
nodes = {}
for uid in ("root", "bone_left", "bone_right"):
    node = tag(bpy.data.objects.new(uid, None), uid, "Same bone label")
    collection.objects.link(node)
    if uid != "root":
        node.parent = nodes["bone_left" if uid == "bone_right" else "root"]
    nodes[uid] = node
nodes["bone_right"].location.x = .75
nodes["bone_right"].scale = (scale,) * 3
for invalid in [Matrix.Diagonal((-1., 1., 1., 1.)), Matrix.Diagonal((2., 3., 2., 1.)),
                Matrix.Diagonal((0., 0., 0., 1.)), Matrix.Shear('XY', 4, (.1, 0.))]:
    try:
        bind_frame(invalid)
    except Hold:
        pass
    else:
        raise AssertionError("Accepted an unsupported bind")
mesh = bpy.data.meshes.new("Rigid rest triangle")
mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
obj = tag(bpy.data.objects.new("Skin surface", mesh), "skin", "Skin surface")
collection.objects.link(obj)
obj.parent = nodes["root"]
renderer = {"id": "skin", "skin": {
    "bones": ["bone_left", "bone_right"],
    "bind": [list(map(list, bind)) for bind in
             (Matrix.Identity(4), Matrix.Scale(1/scale, 4) @ Matrix.Translation((-.75, 0., 0.)))],
    "weights": [[[0, 1]], [[1, 1]], [[0, .25], [1, .75]]],
}}
create_skin(collection, renderer, obj, nodes)
file = Path(__file__).with_suffix(".blend")
bpy.ops.wm.save_as_mainfile(filepath=str(file))

def verify():
    bpy.context.view_layer.update()
    verify_skin(obj, renderer, nodes, bpy.context.evaluated_depsgraph_get())

def vertices():
    bpy.context.view_layer.update()
    eval_obj = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [tuple(v.co) for v in eval_obj.data.vertices]

def rejects_no_effect(getter, attribute, bad, reason):
    target = getter()
    original = getattr(target, attribute)
    before = vertices()
    setattr(target, attribute, bad)
    assert vertices() == before, (attribute, vertices(), before)
    try:
        verify()
    except Hold as exc:
        assert reason in str(exc), str(exc)
    else:
        raise AssertionError(f"Fault {attribute} passed despite breaking live skin")
    finally:
        setattr(target, attribute, original)

for append in (False, True):
    if append:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(file), link=False, assets_only=True) as (source, data):
            assert "Synthetic rig" in source.collections
            data.collections = ["Synthetic rig"]
        bpy.context.scene.collection.children.link(data.collections[0])
    else:
        bpy.ops.wm.open_mainfile(filepath=str(file), use_scripts=False)
    collection = bpy.data.collections["Synthetic rig"]
    nodes = {o["unity_id"]: o for o in collection.objects if o.type == "EMPTY" and "unity_id" in o}
    obj = collection.objects["Skin surface"]
    mod = obj.modifiers["Unity Skin"]
    rig = mod.object
    active_bone = [b for b in rig.data.bones if b["unity_transform"] == "bone_right"][0]
    link = rig.pose.bones[active_bone.name].constraints["Unity Transform"]
    verify()
    nodes["bone_right"].location.x += 2
    verify()
    assert all(abs(a - b) < .00015 for row, target in zip(vertices(), [(0., 0., 0.), (3., 0., 0.), (1.5, 1., 0.)])
               for a, b in zip(row, target)), vertices()
    nodes["bone_right"].location.x = .75
    verify()
    if scale != 1.:
        helper = link.target
        helper.scale.x *= 2
        try:
            verify()
        except Hold as exc:
            assert "Bind scale correction changed" in str(exc)
        else:
            raise AssertionError("Corrupt scale helper accepted")
        helper.scale.x /= 2
        verify()
    rejects_no_effect(lambda: mod, "show_viewport", False, "skin modifier")
    rejects_no_effect(lambda: mod, "show_render", False, "skin modifier")
    rejects_no_effect(lambda: mod, "use_vertex_groups", False, "skin modifier")
    rejects_no_effect(lambda: mod, "vertex_group", active_bone.name, "skin modifier")
    rejects_no_effect(lambda: rig.data, "pose_position", "REST", "rig pose deformation")
    rejects_no_effect(lambda: active_bone, "use_deform", False, "bone deformation")
    rejects_no_effect(lambda: link, "mute", True, "source Transform")
    rejects_no_effect(lambda: link, "influence", .5, "source Transform")
    verify()
    print(f"CANARY append={append}: mixed deformation (1.5, 1, 0); eight latent faults rejected")
''')
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [str(required_blender), "-b", "--disable-autoexec", "--factory-startup", "-t", "1",
         "--python-exit-code", "55", "--python", str(script), "--", str(root), str(scale)],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CANARY append=False" in result.stdout and "CANARY append=True" in result.stdout
