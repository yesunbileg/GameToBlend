"""Verify local NLA timing ownership using synthetic native Blender strips."""
from pathlib import Path
import subprocess
import sys


def _run_probe(mode):
    from gametoblend.isolation import blender_executable

    blender = blender_executable()
    assert blender is not None, "Set GAMETOBLEND_BLENDER to verify retime ownership"
    subprocess.run([str(blender), "--background", "--factory-startup", "--disable-autoexec", "-t", "1",
                    "--python-exit-code", "7", "--python", str(Path(__file__).resolve()), "--", mode],
                   check=True, timeout=90)


def test_retime_same_fps_still_requires_local_exclusive_scene_ownership():
    _run_probe("same-rate-shared")


def test_nested_tagged_collections_do_not_retime_each_others_strips():
    _run_probe("nested")


def test_independent_collections_track_their_own_rates_across_repeated_retimes():
    _run_probe("independent")


def _probe(mode):
    import math
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from gametoblend.blender_retime import TIMEBASE, note_native_timebase, retime_collection
    from gametoblend.blender_worker import actions_for_nodes

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = 30, 1.

    def fixture(label, parent):
        collection = bpy.data.collections.new(label)
        parent.children.link(collection)
        note_native_timebase(collection, 30)
        obj = bpy.data.objects.new(label, None)
        collection.objects.link(obj)
        actions_for_nodes({"actions": [{"id": label, "name": label, "owner": label, "wrap": 1, "duration": 1.,
                                       "curves": [{"node": label, "path": "location", "channels": [
                                           [[0., 0., 0., 0., "LINEAR", 0.],
                                            [1., 6. if axis == 0 else 0., 0., 0., "LINEAR", 0.]]
                                           for axis in range(3)]}]}]}, {label: obj}, {})
        obj.animation_data.nla_tracks[-1].strips[0].mute = False
        return collection, obj

    def state(asset):
        collection, obj = asset
        strips = tuple((strip.frame_start, strip.frame_end, strip.scale)
                       for track in obj.animation_data.nla_tracks for strip in track.strips)
        return collection[TIMEBASE]["current_effective_fps"], strips

    def refused(asset, scene, fragment):
        try:
            retime_collection(asset[0], scene)
        except ValueError as exc:
            assert fragment in str(exc), str(exc)
        else:
            raise AssertionError(f"Expected ownership error: {fragment}")

    a = fixture("Asset A", scene.collection)
    if mode == "same-rate-shared":
        before = state(a)
        other = bpy.data.scenes.new("Other scene")
        other.render.fps, other.render.fps_base = 30, 1.
        refused(a, other, "as local editable data")
        other.collection.children.link(a[0])
        refused(a, scene, "reused")
        assert state(a) == before
    elif mode == "nested":
        b = fixture("Asset B", a[0])
        before = (state(a), state(b))
        scene.render.fps = 60
        refused(a, scene, "overlapping native")
        refused(b, scene, "overlapping native")
        assert (state(a), state(b)) == before
    else:
        assert mode == "independent"
        b = fixture("Asset B", scene.collection)
        before_a, before_b = state(a), state(b)
        scene.render.fps = 60
        assert retime_collection(a[0], scene) == 2
        sixty_a = state(a)
        assert sixty_a[0] == 60
        assert retime_collection(a[0], scene) == 0
        assert state(a) == sixty_a
        assert state(b) == before_b

        scene.render.fps = 24
        for asset in (b, a):
            assert retime_collection(asset[0], scene) == 2
            scene.frame_set(13)
            evaluated = asset[1].evaluated_get(bpy.context.evaluated_depsgraph_get())
            assert math.isclose(evaluated.location.x, 3., abs_tol=2e-5)
        scene.render.fps = 30
        for asset, before in ((a, before_a), (b, before_b)):
            assert retime_collection(asset[0], scene) == 2
            assert state(asset) == before
        assert scene.render.fps == 30


if __name__ == "__main__":
    _probe(sys.argv[-1])
