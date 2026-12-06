"""Packed Transform binding samples must keep distinct source time coordinates."""
from types import SimpleNamespace as NS

import pytest

from gametoblend.animation import channel_sample, packed_channels
from gametoblend.common import Hold


def _dense_position_clip(begin, rate, stop):
    dense = NS(m_CurveCount=3, m_FrameCount=3, m_BeginTime=begin, m_SampleRate=rate,
               m_SampleArray=[1., 2., 3., 4., 5., 6., 7., 8., 9.])
    data = NS(m_StreamedClip=None, m_DenseClip=dense, m_ConstantClip=None)
    return NS(m_MuscleClip=NS(m_Clip=NS(data=data), m_StartTime=begin, m_StopTime=stop),
              m_ClipBindingConstant=NS(genericBindings=[NS(typeID=4, attribute=1)]))


def test_distinct_dense_frames_that_collapse_to_same_time_are_held():
    # These values are all exactly representable serialized float32 scalars.
    # Their combined absolute frame timestamps are not distinguishable in float64.
    begin = float(2**24)
    clip = _dense_position_clip(begin, float(2**30), begin + 2.)
    with pytest.raises(Hold, match="dense sample times are not strictly increasing"):
        packed_channels(clip)


def test_dense_position_keeps_sample_major_bindings_at_nonzero_clip_origin():
    duration, [(_, curves)] = packed_channels(_dense_position_clip(2., 2., 3.))
    assert duration == 1.
    for time, expected in [(0., [1., 2., 3.]), (.25, [2.5, 3.5, 4.5]),
                           (.5, [4., 5., 6.]), (1., [7., 8., 9.])]:
        assert [channel_sample(keys, time) for keys in curves] == expected
