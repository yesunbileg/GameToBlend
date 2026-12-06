import struct
import subprocess
from pathlib import Path
from types import SimpleNamespace as ns

import pytest

from gametoblend.animation import channel_sample, packed_channels


def packed_scalar(start, stop, *, streamed=None, dense=None):
    stream = None
    if streamed is not None:
        payload = b"".join(struct.pack("<fii4f", time, 1, 0, 0., 0., slope, value)
                           for time, value, slope in streamed)
        stream = ns(curveCount=1, data=struct.unpack(f"<{len(payload) // 4}I", payload))
    storage = ns(m_StreamedClip=stream, m_DenseClip=dense, m_ConstantClip=None)
    muscle = ns(m_StartTime=start, m_StopTime=stop, m_Clip=ns(data=storage))
    binding = ns(typeID=137, attribute=123)
    clip = ns(m_MuscleClip=muscle, m_ClipBindingConstant=ns(genericBindings=[binding]))
    duration, decoded = packed_channels(clip)
    return duration, decoded[0][1][0]


def test_packed_stream_preserves_authored_steps_close_to_clip_boundaries():
    start, stop = 0., .125
    step = 2. ** -24
    duration, keys = packed_scalar(start, stop, streamed=[
        (start, 0., 0.), (start + step, 1., 0.),
        (stop - step, 2., 0.), (stop, 3., 0.),
    ])
    assert duration == stop
    assert [key[:2] for key in keys] == [[0., 0.], [step, 1.], [stop - step, 2.], [stop, 3.]]
    assert [channel_sample(keys, time) for time in [0., step / 2, step, .06, stop - step, stop]] == [
        0., 0., 1., 1., 2., 3.,
    ]


def test_packed_dense_clip_does_not_duplicate_rounding_neighbor():
    # At 30 Hz, 1/30 is slightly before its float32 representation (the serialized stop).
    stop = struct.unpack("<f", struct.pack("<f", 1. / 30))[0]
    dense = ns(m_CurveCount=1, m_FrameCount=2, m_SampleRate=30., m_BeginTime=0., m_SampleArray=[0., 1.])
    duration, keys = packed_scalar(0., stop, dense=dense)
    assert [key[:2] for key in keys] == [[0., 0.], [duration, 1.]]
    assert channel_sample(keys, duration / 2) == pytest.approx(.5)


def test_blender_round_trip_preserves_or_rejects_boundary_steps(tmp_path, required_blender):
    script = tmp_path / "boundary_steps.py"
    script.write_text(
        f"import sys\nsys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})\n"
        + """
import bpy
from gametoblend.animation import trim_keys
from gametoblend.blender_worker import animation_points, create_action_channels
from gametoblend.common import Hold

def action_with_steps(name, stop, step):
    owner = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(owner)
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    _, curves = create_action_channels(action, owner)
    curve = curves.new("location", index=0)
    keys = [[t, v, 0., 0., "CONSTANT", 0.]
            for t, v in [(0., 0.), (step, 1.), (stop - step, 2.), (stop, 3.)]]
    animation_points(curve, trim_keys(keys, 0., stop))

# These authored neighbors fall inside the decoder's former time margin but
# map to separable Blender frames.
action_with_steps("Representable", 16384., 2. ** -10)
path = sys.argv[-1]
bpy.ops.wm.save_as_mainfile(filepath=path)
bpy.ops.wm.open_mainfile(filepath=path)
action = bpy.data.actions["Representable"]
if hasattr(action, "slots"):
    curve = action.layers[0].strips[0].channelbags[0].fcurves[0]
else:
    curve = action.fcurves[0]
frames = [point.co[0] for point in curve.keyframe_points]
assert len(frames) == 4, frames
assert [curve.evaluate(frame) for frame in (*frames[:2], 2.8, *frames[2:])] == [0., 1., 1., 2., 3.]

try:
    action_with_steps("Unrepresentable", .125, 2. ** -24)
except Hold as exc:
    assert "4" in str(exc) and "location" in str(exc), str(exc)
else:
    raise AssertionError("Blender silently accepted collapsed source keyframes")
"""
    )
    result = subprocess.run(
        [required_blender, "-b", "-t", "1", "--disable-autoexec", "--python-exit-code", "1",
         "--python", str(script), "--", str(tmp_path / "boundary_steps.blend")],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
