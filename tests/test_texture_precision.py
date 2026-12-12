"""Check high-precision source metadata, mip layout and fail-closed EXR writing."""
import struct
from types import SimpleNamespace

import pytest
from UnityPy.enums import BuildTarget, TextureFormat

from gametoblend.common import Hold
from gametoblend.textures import write_rgba_half, write_rgba_precision


def texture_and_reader(payload, *, width=2, height=2, count=1, **overrides):
    texture = SimpleNamespace(**({
        "m_TextureFormat": TextureFormat.RGBAFloat, "m_TextureDimension": 2, "m_ImageCount": 1,
        "m_ColorSpace": 0, "m_PlatformBlob": None, "m_MipsStripped": 0, "m_MipCount": count,
        "m_MipMap": None, "m_Width": width, "m_Height": height, "m_CompleteImageSize": len(payload),
        "get_image_data": lambda: payload,
    } | overrides))
    reader = SimpleNamespace(path_id=100, assets_file=SimpleNamespace(
        header=SimpleNamespace(endian="<"), target_platform=BuildTarget.StandaloneWindows64,
    ))
    return texture, reader


def test_float_exr_stores_first_mip_top_down_and_keeps_original_channel_words(tmp_path):
    # 3x2 base mip plus 1x1 second mip; each asymmetric row has distinct RGBA values.
    bottom = (3.000244140625, -.25, .50006103515625, 0)
    top = (8, .25, 2, .75)
    payload = struct.pack("<28f", *(bottom * 3 + top * 3 + (99,) * 4))
    texture, reader = texture_and_reader(payload, width=3, height=2, count=2)
    path = tmp_path / "packed.exr"
    write_rgba_precision(path, texture, reader)
    data = path.read_bytes()
    assert struct.unpack_from("<II", data) == (20000630, 2)
    # After the channel list the spec writes FLOAT channels in A/B/G/R order.
    def expected(row):
        return tuple(row[i] for i in (3, 2, 1, 0) for _ in range(3))

    size = (8 + 12 * 4) * 2
    assert struct.unpack_from("<ii12f", data, len(data) - size) == (0, 48, *expected(top))
    assert struct.unpack_from("<ii12f", data, len(data) - size // 2) == (1, 48, *expected(bottom))


@pytest.mark.parametrize(("overrides", "reason"), [
    ({"m_MipCount": 2}, "needs 80 bytes"),
    ({"m_CompleteImageSize": 65}, "reports 65 payload bytes"),
    ({"m_ColorSpace": 1}, "requires a linear"),
    ({"m_MipsStripped": 1}, "no stripped mips"),
    ({"m_PlatformBlob": [1]}, "unswizzled"),
])
def test_precision_rejects_unverified_metadata(tmp_path, overrides, reason):
    texture, reader = texture_and_reader(bytes(64), **overrides)
    with pytest.raises(Hold, match=f"RGBAFloat Texture2D PathID 100.*{reason}"):
        write_rgba_precision(tmp_path / "encoded.exr", texture, reader)
    assert not list(tmp_path.iterdir())


def test_nonfinite_float_never_replaces_existing_output(tmp_path):
    payload = struct.pack("<16f", float("nan"), *([1] * 15))
    texture, reader = texture_and_reader(payload)
    path = tmp_path / "encoded.exr"
    path.write_bytes(b"previous")
    with pytest.raises(Hold, match="non-finite value in source row 0"):
        write_rgba_precision(path, texture, reader)
    assert path.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_half_never_replaces_existing_output(tmp_path, invalid):
    # Put the malformed pixel in the last scanline written so detecting it
    # after a valid row cannot publish a partial EXR over the old file.
    payload = struct.pack("<16e", invalid, *([1] * 15))
    texture, reader = texture_and_reader(payload, m_TextureFormat=TextureFormat.RGBAHalf)
    path = tmp_path / "encoded.exr"
    path.write_bytes(b"previous")
    with pytest.raises(Hold, match="non-finite value in source row 0"):
        write_rgba_half(path, texture, reader)
    assert path.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(("payload", "overrides", "reason"), [
    (bytes(32), {"m_MipCount": 2}, "needs 40 bytes"),
    (bytes(32), {"m_CompleteImageSize": 31}, "reports 31 payload bytes"),
    (bytes(33), {}, "needs 32 bytes"),
    (bytes(32), {"m_MipsStripped": 1}, "no stripped mips"),
    (bytes(32), {"m_PlatformBlob": [1]}, "unswizzled"),
    (bytes(32), {"m_MipCount": 3}, "Invalid mip count"),
    (bytes(32), {"m_MipCount": None}, "requires a declared mip count"),
])
def test_half_rejects_unverified_metadata(tmp_path, payload, overrides, reason):
    texture, reader = texture_and_reader(payload, m_TextureFormat=TextureFormat.RGBAHalf, **overrides)
    path = tmp_path / "encoded.exr"
    path.write_bytes(b"previous")
    with pytest.raises(Hold, match=f"RGBAHalf Texture2D PathID 100.*{reason}"):
        write_rgba_half(path, texture, reader)
    assert path.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [path]


def test_half_exr_keeps_base_mip_channel_words_from_valid_chain(tmp_path):
    # Unequal rows, negative zero, smallest subnormal, and a distinct lower mip.
    bottom = (0x8000, 0x0001, 0x3c00, 0x3800)
    top = (0x4000, 0xb400, 0x4c00, 0x0000)
    payload = struct.pack("<28H", *(bottom * 3 + top * 3 + (0x3555,) * 4))
    texture, reader = texture_and_reader(payload, width=3, height=2, count=2,
                                         m_TextureFormat=TextureFormat.RGBAHalf)
    path = tmp_path / "encoded.exr"
    write_rgba_half(path, texture, reader)
    data = path.read_bytes()
    assert struct.unpack_from("<II", data) == (20000630, 2)
    assert b"A\0" + struct.pack("<iB3xii", 1, 0, 1, 1) in data
    size = struct.calcsize("<ii12H")
    for y, row in enumerate((top, bottom)):
        expected = tuple(row[i] for i in (3, 2, 1, 0) for _ in range(3))
        assert struct.unpack_from("<ii12H", data, len(data) - (2 - y) * size) == (y, 24, *expected)


@pytest.mark.parametrize(("fmt", "layout", "values", "expected"), [
    (TextureFormat.RHalf, "e", (1.125,), (1., 0., 0., 1.125)),
    (TextureFormat.RGHalf, "2e", (.5, -2.5), (1., 0., -2.5, .5)),
    (TextureFormat.RFloat, "f", (1.0000001192092896,), (1., 0., 0., 1.0000001192092896)),
    (TextureFormat.RGFloat, "2f", (1.5, -.25), (1., 0., -.25, 1.5)),
    (TextureFormat.RG32, "2H", (32768, 32769), (1., 0., 32769 / 65535, 32768 / 65535)),
])
def test_exr_preserves_linear_red_and_green_channels(tmp_path, fmt, layout, values, expected):
    payload = struct.pack("<" + layout, *values)
    texture, reader = texture_and_reader(payload, width=1, height=1, m_TextureFormat=fmt)
    path = tmp_path / "linear.exr"
    write_rgba_precision(path, texture, reader)
    assert struct.unpack("<4f", path.read_bytes()[-16:]) == pytest.approx(expected, abs=1e-7)


@pytest.mark.parametrize(("fmt", "layout"), [(TextureFormat.RHalf, "e"), (TextureFormat.RGFloat, "2f")])
def test_nonfinite_red_or_green_cannot_be_published(tmp_path, fmt, layout):
    payload = struct.pack("<" + layout, *([float("inf")] if layout == "e" else [1., float("nan")]))
    texture, reader = texture_and_reader(payload, width=1, height=1, m_TextureFormat=fmt)
    with pytest.raises(Hold, match="non-finite"):
        write_rgba_precision(tmp_path / "linear.exr", texture, reader)
    assert not list(tmp_path.iterdir())
