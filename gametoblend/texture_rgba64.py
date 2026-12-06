"""Decode Unity RGB(A) UNorm16 rows as normalized little-endian float32 RGBA."""

import struct

_RGB48 = struct.Struct("<3H")
_RGBA64 = struct.Struct("<4H")
_RGBA_FLOAT = struct.Struct("<4f")


def decode_rgba64_row(raw: bytes | bytearray | memoryview, width: int) -> bytes:
    """Convert one tightly packed row without changing pixel or channel order.

    All four Unity channels are unsigned 16-bit values. Store their normalized
    values as IEEE float32, which keeps all 65,536 codes distinct, including
    alpha. The image writer decides row orientation and color-space handling.
    """
    if type(width) is not int or width <= 0:
        raise ValueError("RGBA64 row width must be a positive integer")
    try:
        view = memoryview(raw)
        packed_row = view.c_contiguous and view.nbytes == width * _RGBA64.size
    except (TypeError, ValueError):
        raise ValueError("RGBA64 row must be a contiguous byte buffer") from None
    if not packed_row:
        raise ValueError(f"RGBA64 row must contain exactly {width * _RGBA64.size} contiguous bytes")

    return bytes(_decode_unorm16_row(view, width, _RGBA64))


def decode_rgb48_row(raw, width):
    """Convert a checked packed RGB48 row, supplying opaque alpha."""
    return _decode_unorm16_row(raw, width, _RGB48)


def _decode_unorm16_row(raw, width, layout):
    output = bytearray(width * _RGBA_FLOAT.size)
    pack = _RGBA_FLOAT.pack_into
    has_alpha = layout is _RGBA64
    for index, channels in enumerate(layout.iter_unpack(raw)):
        a = channels[3] / 65535 if has_alpha else 1.0
        pack(output, index * _RGBA_FLOAT.size,
             channels[0] / 65535, channels[1] / 65535, channels[2] / 65535, a)
    return output
