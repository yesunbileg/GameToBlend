"""Source-to-Blender regressions for animation falsely certified at the clip boundary."""
import subprocess
from pathlib import Path
from zlib import crc32

import pytest

import tests.fixture as beacon
import tests.test_activation as display
from gametoblend.common import dump, read
from gametoblend.learning import METHODS
from gametoblend.unity import extract


def build_and_append(tmp_path, blender, source, filename, asset_name, owner_name, oracle):
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "candidates").mkdir()
    entries = extract(source, stage, {"unity-native": [filename]}, only=asset_name)["entries"]
    asset, = [entry for entry in entries if entry["name"] == asset_name]
    assert asset["status"] == "BUILD", asset
    dump(stage / "jobs.json", [{
        "id": asset["id"], "spec": asset["spec"], "recipe": next(iter(METHODS)),
        "catalog": "da57639e-5bab-4a7a-bc63-7c53b09843f7",
    }])
    root = Path(__file__).resolve().parents[1]
    cmd = [str(blender), "-b", "-t", "1", "--factory-startup", "--disable-autoexec", "--python-exit-code", "55"]
    result = subprocess.run(
        [*cmd, "--python", str(root / "gametoblend" / "blender_worker.py"),
         "--", str(stage), "jobs.json", "results.json"], capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    exported, = read(stage / "results.json")
    assert "action_playback" in exported.get("checks", []), exported
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import bpy\n"
        f"with bpy.data.libraries.load({str(stage / exported['file'])!r}, link=False, assets_only=True) as (src, dst):\n"
        "    dst.collections = src.collections\n"
        "collection, = dst.collections\n"
        "bpy.context.scene.collection.children.link(collection)\n"
        f"owner, = [obj for obj in collection.all_objects if obj.get('unity_name') == {owner_name!r}]\n"
        "strip, = [s for t in owner.animation_data.nla_tracks for s in t.strips if s.action.get('unity_animation_owner')]\n"
        "strip.mute = False\n"
        "def value(frame, axis):\n"
        "    bpy.context.scene.frame_set(int(frame), subframe=frame-int(frame))\n"
        "    return owner.evaluated_get(bpy.context.evaluated_depsgraph_get()).location[axis]\n"
        + oracle
    )
    result = subprocess.run([*cmd, "--python", str(probe)], capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    return exported["checks"]


def test_dense_authored_start_and_next_sample_survive_append(tmp_path, required_blender, monkeypatch):
    serialize = display.serialize

    def with_dense_take(objects):
        clip = objects[22][1]
        muscle = clip["m_MuscleClip"]
        muscle.update(m_StopTime=16384., m_LoopTime=False)
        storage = muscle["m_Clip"]["data"]
        storage["m_StreamedClip"].update(curveCount=0, data=[])
        storage["m_DenseClip"].update(
            m_CurveCount=3, m_FrameCount=3, m_SampleRate=1024., m_BeginTime=0.,
            m_SampleArray=[0., 0., 0., 50., 0., 0., 0., 0., 0.],
        )
        clip["m_ClipBindingConstant"]["genericBindings"] = [{
            "path": crc32(b"Display/Panel"), "attribute": 1, "script": beacon.ptr(),
            "typeID": 4, "customType": 0, "isPPtrCurve": 0,
        }]
        objects[15][1]["m_IsActive"] = True
        return serialize(objects)

    monkeypatch.setattr(display, "serialize", with_dense_take)
    source = display.activation_fixture(tmp_path / "input")
    build_and_append(tmp_path, required_blender, source, "display.bundle", "Display Fixture", "Panel", """
actual = [value(1 + i * 30/1024, 0) for i in range(3)]
assert all(abs(a - b) < 1e-4 for a, b in zip(actual, [0., 50., 0.], strict=True)), actual
""")


def inherited_wrap_fixture(tmp_path, monkeypatch, component_wrap, clip_wrap=0):
    serialize = beacon.serialize

    def with_component_wrap(objects, *args, **kwargs):
        if 13 in objects and objects[13][0] == "Animation":
            objects[13][1]["m_WrapMode"] = component_wrap
        return serialize(objects, *args, **kwargs)

    monkeypatch.setattr(beacon, "serialize", with_component_wrap)
    return beacon.make_fixture(tmp_path / "input", wrap_mode=clip_wrap)


@pytest.mark.parametrize(("clip_wrap", "source_loop"), [(0, True), (1, False)])
def test_legacy_loop_inherits_component_only_for_default_clip(tmp_path, required_blender, monkeypatch,
                                                           clip_wrap, source_loop):
    source = inherited_wrap_fixture(tmp_path, monkeypatch, component_wrap=2, clip_wrap=clip_wrap)
    checks = build_and_append(tmp_path, required_blender, source, "beacons.bundle", "Calibration Beacon", "Slider", f"""
first, second = value(19, 2), value(49, 2)
assert abs(first - 1.15) < 1e-4, first
assert abs(second - {1.15 if source_loop else .85}) < 1e-4, (first, second)
assert strip.use_animated_time_cyclic is {source_loop}
""")
    assert ("action_loop" in checks) is source_loop


def test_legacy_unsupported_inherited_wrap_holds_before_build(tmp_path, monkeypatch):
    source = inherited_wrap_fixture(tmp_path, monkeypatch, component_wrap=4)
    stage = tmp_path / "stage"
    stage.mkdir()
    entries = extract(source, stage, {"unity-native": ["beacons.bundle"]}, only="Calibration Beacon")["entries"]
    asset, = [entry for entry in entries if entry["name"] == "Calibration Beacon"]
    assert asset["status"] == "HOLD" and "spec" not in asset, asset
    assert any("wrap mode" in reason for reason in asset["reasons"]), asset
