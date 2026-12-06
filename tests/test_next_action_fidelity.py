"""Fail closed when packed animation cannot establish one authored rest value."""
import struct
from types import SimpleNamespace

import pytest

from gametoblend.animation import STREAM_SENTINEL, channel_sample, packed_channels
from gametoblend.common import Hold


def _clip(frames):
    payload = b"".join(
        struct.pack("<fi", time, len(keys))
        + b"".join(struct.pack("<i4f", channel, 0., 0., 0., value) for channel, value in keys)
        for time, keys in frames
    )
    stream = SimpleNamespace(data=struct.unpack(f"<{len(payload) // 4}I", payload), curveCount=3)
    data = SimpleNamespace(m_StreamedClip=stream, m_DenseClip=None, m_ConstantClip=None)
    muscle = SimpleNamespace(m_Clip=SimpleNamespace(data=data), m_StartTime=0., m_StopTime=1.)
    binding = SimpleNamespace(typeID=4, attribute=1)
    return SimpleNamespace(m_MuscleClip=muscle, m_ClipBindingConstant=SimpleNamespace(genericBindings=[binding]))


def test_duplicate_streamed_initial_channel_is_not_resolved_last_writer_wins():
    clip = _clip([
        (STREAM_SENTINEL, [(0, 1.), (1, 2.), (2, 3.)]),
        (STREAM_SENTINEL, [(0, 9.)]),
        (0.5, [(0, 8.)]),
    ])
    with pytest.raises(Hold, match="Duplicate packed streamed initial key in channel 0"):
        packed_channels(clip)


def test_disjoint_streamed_initial_records_preserve_pose_until_first_authored_key():
    clip = _clip([
        (STREAM_SENTINEL, [(0, 1.)]),
        (STREAM_SENTINEL, [(1, 2.), (2, 3.)]),
        (0.5, [(0, 8.)]),
    ])
    duration, [(_, curves)] = packed_channels(clip)
    assert duration == 1.
    for time, expected in [(0., [1., 2., 3.]), (0.25, [1., 2., 3.]), (0.5, [8., 2., 3.]), (1., [8., 2., 3.])]:
        assert [channel_sample(keys, time) for keys in curves] == expected
