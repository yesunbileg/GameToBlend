"""Exact bounded mapping from Blender frames to a serialized clip phase."""
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, isfinite
from struct import pack, unpack


def _bits(value):
    return unpack("<I", pack("<f", value))[0]


def _f32(bits):
    return unpack("<f", pack("<I", bits))[0]


def _ceil_f32(value):
    bits = _bits(float(value))
    return bits + int(Fraction(_f32(bits)) < value)


@dataclass(frozen=True)
class LoopClock:
    fps: int
    period: Fraction
    seams: tuple
    keys: tuple

    def phase(self, frame):
        """Local time in seconds, with an exact half-open period."""
        if type(frame) not in (int, float) or not isfinite(frame) or frame < 1:
            raise ValueError("invalid native loop frame")
        return ((Fraction(frame) - 1) % self.period) / self.fps

    def local_frame(self, frame):
        return float(1 + self.phase(frame) * self.fps)


def build_clock(stop, fps, cycles):
    """Separate each seam using adjacent binary32 timeline coordinates.

    No Action keys, root transforms, or playback rate are changed. The
    bounded time curve supplies a fresh source phase for the original Action.
    """
    if (type(stop) not in (int, float) or not isfinite(stop) or not 0 < stop <= 30
            or type(fps) not in (int, float) or not 1 <= fps <= 120 or fps % 1 != 0
            or type(cycles) is not int or not 2 <= cycles <= 32):
        raise ValueError("unsupported native clock")
    period = Fraction(stop) * int(fps)
    if period < 1 or period * cycles > 1024:
        raise ValueError("bounded loop horizon")
    seams = []
    for index in range(1, cycles + 1):
        seam = 1 + index * period
        high = _ceil_f32(seam)
        before, after = _f32(high - 1), _f32(high)
        if not Fraction(before) < seam <= Fraction(after):
            raise ValueError("unrepresentable source seam")
        seams.append((before, after))
    start = 1.0
    # Continue past the final witnessed seam without relying on endpoint
    # selection rules in Blender's NLA. No additional seam is in this range.
    final = _f32(_ceil_f32(1 + cycles * period + period / 2))
    plan = LoopClock(int(fps), period, tuple(seams), ())
    anchors = [start, *(frame for pair in seams for frame in pair), final]
    if anchors != sorted(set(anchors)):
        raise ValueError("overlapping source seams")
    keys = [(x, _f32(_bits(plan.local_frame(x)))) for x in anchors]
    return LoopClock(plan.fps, plan.period, plan.seams, tuple(keys))


def sample_frames(clock):
    """All whole/half frames in this bounded witness and both seam sides."""
    horizon = clock.keys[-1][0]
    probes = {*(x for pair in clock.seams for x in pair), horizon}
    probes.update(x / 2 for x in range(2, ceil(2 * horizon)) if x / 2 <= horizon)
    return sorted(probes)
