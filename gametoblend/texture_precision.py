"""Shared uncompressed, planar OpenEXR writer for Unity precision textures."""
from array import array
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from struct import iter_unpack, pack, pack_into
from sys import byteorder
from tempfile import NamedTemporaryFile

from UnityPy.enums import TextureFormat

from .texture_rgba64 import decode_rgb48_row, decode_rgba64_row

_COMPONENTS = ((b"A", 3), (b"B", 2), (b"G", 1), (b"R", 0))
_SIGNED_INT_MAX = 0x7fffffff


@dataclass(frozen=True)
class ScanlineFormat:
    exr_pixel_type: int
    word_type: str
    word_size: int
    exponent_mask: int

    @property
    def pixel_size(self):
        return 4 * self.word_size


HALF = ScanlineFormat(1, "H", 2, 0x7c00)
_FLOAT = ScanlineFormat(2, "I", 4, 0x7f800000)


def _expand_channels(raw, width, *, layout):
    """Expand linear Unity R and RG samples to float RGBA with zero blue and opaque alpha."""
    row = bytearray(width * _FLOAT.pixel_size)
    normalized = layout.endswith("H")
    for index, channels in enumerate(iter_unpack("<" + layout, raw)):
        red, green = channels if len(channels) == 2 else (channels[0], 0.)
        if normalized:
            red, green = red / 65535, green / 65535
        pack_into("<4f", row, index * _FLOAT.pixel_size, red, green, 0., 1.)
    return row


PRECISION_LAYOUTS = {
    TextureFormat.R16: (2, partial(_expand_channels, layout="H")),
    TextureFormat.RG32: (4, partial(_expand_channels, layout="2H")),
    TextureFormat.RHalf: (2, partial(_expand_channels, layout="e")),
    TextureFormat.RGHalf: (4, partial(_expand_channels, layout="2e")),
    TextureFormat.RFloat: (4, partial(_expand_channels, layout="f")),
    TextureFormat.RGFloat: (8, partial(_expand_channels, layout="2f")),
    TextureFormat.RGBAFloat: (16, None),
    TextureFormat.RGBA64: (8, decode_rgba64_row),
    TextureFormat.RGB48: (6, decode_rgb48_row),
}


def _attribute(name, kind, payload):
    return name + b"\0" + kind + b"\0" + pack("<I", len(payload)) + payload


def _header(width, height, scanline_format):
    channels = b"".join(
        name + b"\0" + pack("<iB3xii", scanline_format.exr_pixel_type, 0, 1, 1)
        for name, _ in _COMPONENTS
    ) + b"\0"
    window = pack("<4i", 0, 0, width - 1, height - 1)
    return b"".join((
        pack("<II", 20000630, 2),
        _attribute(b"channels", b"chlist", channels),
        _attribute(b"compression", b"compression", b"\0"),
        _attribute(b"dataWindow", b"box2i", window),
        _attribute(b"displayWindow", b"box2i", window),
        _attribute(b"lineOrder", b"lineOrder", b"\0"),
        _attribute(b"pixelAspectRatio", b"float", pack("<f", 1)),
        _attribute(b"screenWindowCenter", b"v2f", pack("<2f", 0, 0)),
        _attribute(b"screenWindowWidth", b"float", pack("<f", 1)),
        b"\0",
    ))


def check_layout(width, height, mip_count, scanline_format, *, dimensions_label):
    # OpenEXR uses signed 32-bit coordinates and scanline byte counts.
    if not (1 <= width <= _SIGNED_INT_MAX // scanline_format.pixel_size and 1 <= height <= _SIGNED_INT_MAX):
        raise ValueError(f"Invalid {dimensions_label}dimensions {width}x{height}")
    if not (1 <= mip_count <= max(width, height).bit_length()):
        raise ValueError(f"Invalid mip count {mip_count} for {width}x{height} texture")


def mip_payload_size(width, height, mip_count, source_pixel_size):
    return source_pixel_size * sum(
        max(1, width >> level) * max(1, height >> level)
        for level in range(mip_count)
    )


def write_scanlines(path, source, width, height, scanline_format, *, source_pixel_size,
                    nonfinite_error, decode=None):
    """Atomically write the first mip of a validated little-endian layout."""
    row_size_input = width * source_pixel_size
    row_size_output = width * scanline_format.pixel_size
    header = _header(width, height, scanline_format)
    first_scanline = len(header) + 8 * height
    path = Path(path)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as target:
            temporary = Path(target.name)
            target.write(header)
            for y in range(height):
                target.write(pack("<Q", first_scanline + y * (8 + row_size_output)))
            for y in range(height):
                # Unity's interleaved rows run bottom-up. EXR's planar rows run top-down.
                source_row = height - y - 1
                start = source_row * row_size_input
                raw = source[start:start + row_size_input]
                if decode is not None:
                    raw = decode(raw, width)
                words = array(scanline_format.word_type)
                if words.itemsize != scanline_format.word_size:
                    bits = 8 * scanline_format.word_size
                    raise ValueError(f"Platform does not provide {bits}-bit unsigned array words")
                words.frombytes(raw)
                if byteorder != "little":
                    words.byteswap()
                mask = scanline_format.exponent_mask
                if any((word & mask) == mask for word in words):
                    raise nonfinite_error(source_row)
                target.write(pack("<ii", y, row_size_output))
                for _, component in _COMPONENTS:
                    plane = words[component::4]
                    if byteorder != "little":
                        plane.byteswap()
                    target.write(plane)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_rgba_precision_exr(path, payload, width, height, *, texture_format, mip_count=1):
    """Write a base mip with FLOAT channels, retaining native f32 words."""
    layout = PRECISION_LAYOUTS.get(texture_format)
    if layout is None:
        raise ValueError(f"Unsupported high-precision texture format {texture_format!r}")
    source_pixel_size, decode = layout
    check_layout(width, height, mip_count, _FLOAT, dimensions_label="high-precision texture ")
    source = memoryview(payload).cast("B")
    expected_size = mip_payload_size(width, height, mip_count, source_pixel_size)
    if len(source) != expected_size:
        raise ValueError(f"High-precision texture payload needs {expected_size} bytes, found {len(source)}")
    write_scanlines(
        path, source, width, height, _FLOAT, source_pixel_size=source_pixel_size, decode=decode,
        nonfinite_error=lambda row: ValueError(f"High-precision texture has a non-finite value in source row {row}"),
    )
