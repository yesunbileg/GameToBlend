"""A zero rest weight must not hide a broken native morph in a saved asset."""
from pathlib import Path
import subprocess


def test_native_morph_reopens_and_appends_with_live_relative_deformation(tmp_path, required_blender):
    script = tmp_path / "morph.py"
    script.write_text(r'''
from pathlib import Path
from math import isclose
import sys

import bpy

sys.path.insert(0, sys.argv[-1])
from gametoblend.blender_worker import (
    actions_for_nodes, create_shapes, verify_actions, verify_shape_controls, verify_shape_data,
)
from gametoblend.common import Hold

bpy.ops.wm.read_factory_settings(use_empty=True)
collection = bpy.data.collections.new("Synthetic face")
bpy.context.scene.collection.children.link(collection)
collection.asset_mark()
source = {"vertices": [(0, 0, 0), (1, 0, 0), (0, 0, 1)], "blend_shapes": [
    {"name": "Smile", "hash": 1, "frames": [
        {"weight": 50., "normal": False, "tangent": False, "deltas": [[1, (0.5, 0, 0), (), ()]]},
        {"weight": 100., "normal": False, "tangent": False, "deltas": [[1, (1.5, 0, 0), (), ()]]},
    ]},
]}
mesh = bpy.data.meshes.new("Face triangle")
mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
obj = bpy.data.objects.new("Face surface", mesh)
collection.objects.link(obj)
renderer = {"id": "face", "skin": None, "blend_weights": [0.]}
clip = {"id": "synthetic-clip", "name": "Smile Rise", "owner": "synthetic-owner",
        "duration": 1., "wrap": 2, "encoding": "packed", "curves": [
            {"renderer": "face", "shape": 1, "path": "blendShape",
             "channels": [[[0., 0., 0., 0., "LINEAR", 0.], [1., 100., 0., 0., "LINEAR", 0.]]]},
        ]}
create_shapes(obj, renderer, source)
actions_for_nodes({"actions": [clip]}, {}, {"face": obj})
file = Path(__file__).with_suffix(".blend")
bpy.ops.wm.save_as_mainfile(filepath=str(file))

def state(frame):
    bpy.context.scene.frame_set(int(frame), subframe=frame % 1)
    return bpy.context.evaluated_depsgraph_get()

def position(obj, graph):
    return tuple(obj.evaluated_get(graph).data.vertices[1].co)

def rest(obj):
    verify_shape_controls(obj, source, [0.], state(1.), "zero-weight rest")

for append in (False, True):
    if append:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(str(file), link=False, assets_only=True) as (src, dst):
            assert "Synthetic face" in src.collections
            dst.collections = ["Synthetic face"]
        bpy.context.scene.collection.children.link(dst.collections[0])
    else:
        bpy.ops.wm.open_mainfile(filepath=str(file), use_scripts=False)
    obj = bpy.data.collections["Synthetic face"].objects["Face surface"]
    keys = obj.data.shape_keys
    smile = keys.key_blocks["Smile"]
    verify_shape_data(obj, source)
    rest(obj)
    if not append:
        # Blender clears the appended Action's fake user flag; worker reopen
        # QA expects the flag in the original library, so test playback below.
        verify_actions([clip], {}, {"face": obj}, [], [(obj, renderer, source)],
                       {clip["id"]: {"file": "synthetic", "path_id": 19}})
    strip, = (strip for track in keys.animation_data.nla_tracks for strip in track.strips
              if strip.action.get("unity_id") == clip["id"])
    strip.mute = False
    strip.use_animated_time = False  # sample inclusive original endpoint
    strip.frame_end = 31.
    for weight, expected in ((25., 1.25), (50., 1.5), (75., 2.), (100., 2.5)):
        graph = state(1 + 30 * weight / 100)
        verify_shape_controls(obj, source, [weight], graph, f"Smile {weight:g}")
        actual = position(obj, graph)
        assert all(isclose(a, b, abs_tol=1e-5) for a, b in zip(actual, (expected, 0., 0.))), (weight, actual)

    for field, invalid, broken_x in (("mute", True, 1.), ("relative_key", keys.key_blocks[1], 2.)):
        before = getattr(smile, field)
        setattr(smile, field, invalid)
        rest(obj)  # the original control/position math sees zero and cannot detect either fault
        assert position(obj, state(1.)) == (1., 0., 0.)
        assert position(obj, state(31.)) == (broken_x, 0., 0.)
        state(1.)
        try:
            verify_shape_data(obj, source)
        except Hold as exc:
            assert "relative deformation" in str(exc), str(exc)
        else:
            raise AssertionError(f"{field} broke actual playback but passed native shape QA at rest")
        setattr(smile, field, before)
    print(f"MORPH CANARY append={append}: 25/50/75/100 positions and two latent corruptions verified")
''')
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [str(required_blender), "-b", "--disable-autoexec", "--factory-startup", "-t", "1",
         "--python-exit-code", "55", "--python", str(script), "--", str(root)],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MORPH CANARY append=False" in result.stdout and "MORPH CANARY append=True" in result.stdout
