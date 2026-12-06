"""Ensure the shared precision writer's scanline table points to native words."""
import struct

import pytest
from UnityPy.enums import TextureFormat

from gametoblend.textures import write_rgba_half, write_rgba_precision

from .test_texture_precision import texture_and_reader


@pytest.mark.parametrize("texture_format,source_word,exr_word", [
    (TextureFormat.RGBAHalf, "H", "H"),
    (TextureFormat.RGBAFloat, "I", "I"),
    (TextureFormat.RGBA64, "H", "f"),
    (TextureFormat.RGB48, "H", "f"),
])
def test_scanline_offsets_and_channel_words(tmp_path, texture_format, source_word, exr_word):
    width, height = 3, 2
    top, bottom = (1, 2, 3, 4), (5, 6, 7, 8)
    channels = 3 if texture_format == TextureFormat.RGB48 else 4
    source_words = bottom[:channels] * width + top[:channels] * width
    payload = struct.pack(f"<{len(source_words)}{source_word}", *source_words)
    texture, reader = texture_and_reader(payload, width=width, height=height, m_TextureFormat=texture_format)
    path = tmp_path / "scanlines.exr"
    writer = write_rgba_half if texture_format == TextureFormat.RGBAHalf else write_rgba_precision
    writer(path, texture, reader)
    data = path.read_bytes()

    attributes = {}
    cursor = 8
    while data[cursor]:
        name_end = data.index(0, cursor)
        type_end = data.index(0, name_end + 1)
        (size,) = struct.unpack_from("<I", data, type_end + 1)
        start = type_end + 5
        attributes[data[cursor:name_end]] = data[start:start + size]
        cursor = start + size

    channel_type = 1 if exr_word == "H" else 2
    descriptor = struct.pack("<iB3xii", channel_type, 0, 1, 1)
    expected_channels = b"".join(name + b"\0" + descriptor for name in (b"A", b"B", b"G", b"R"))
    assert attributes[b"channels"] == expected_channels + b"\0"
    payload_bytes = width * 4 * struct.calcsize(exr_word)
    first_scanline = cursor + 1 + 8 * height
    assert struct.unpack_from("<2Q", data, cursor + 1) == (first_scanline, first_scanline + 8 + payload_bytes)
    for y, row in enumerate((top, bottom)):
        values = tuple(row[i] for i in (3, 2, 1, 0) for _ in range(width))
        if exr_word == "f":
            values = tuple(value / 65535 for value in values)
            if channels == 3:
                values = (1.0,) * width + values[width:]
        offset = first_scanline + y * (8 + payload_bytes)
        expected_scanline = struct.pack(f"<ii{width * 4}{exr_word}", y, payload_bytes, *values)
        assert data[offset:offset + 8 + payload_bytes] == expected_scanline
    assert len(data) == first_scanline + height * (8 + payload_bytes)
