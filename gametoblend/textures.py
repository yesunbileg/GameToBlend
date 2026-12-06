"""Write supported linear Unity texture data as OpenEXR scanlines."""
from array import array
from pathlib import Path
from struct import pack
from sys import byteorder
from tempfile import NamedTemporaryFile

from UnityPy.enums import BuildTarget, TextureFormat

from .common import Hold
from .texture_precision import write_rgba_precision_exr


def write_rgba_half(path, texture, reader):
    width, height = texture.m_Width, texture.m_Height
    if (width < 1 or height < 1 or texture.m_ImageCount != 1 or texture.m_TextureDimension != 2
            or texture.m_ColorSpace != 0 or reader.assets_file.header.endian != "<"
            or reader.assets_file.target_platform in {BuildTarget.Switch, BuildTarget.XBOX360}):
        raise Hold("RGBAHalf requires a linear, little-endian, unswizzled 2D texture")
    source = texture.get_image_data()
    row_size = width * 8
    if len(source) < row_size * height:
        raise Hold(f"RGBAHalf first mip needs {row_size * height} bytes, found {len(source)}")

    def attribute(name, kind, payload):
        return name + b"\0" + kind + b"\0" + pack("<I", len(payload)) + payload

    channel_order = (("A", 3), ("B", 2), ("G", 1), ("R", 0))
    channels = b"".join(name.encode("ascii") + b"\0" + pack("<iB3xii", 1, 0, 1, 1)
                        for name, _ in channel_order) + b"\0"
    window = pack("<4i", 0, 0, width - 1, height - 1)
    header = b"".join((
        pack("<II", 20000630, 2),
        attribute(b"channels", b"chlist", channels),
        attribute(b"compression", b"compression", b"\0"),
        attribute(b"dataWindow", b"box2i", window),
        attribute(b"displayWindow", b"box2i", window),
        attribute(b"lineOrder", b"lineOrder", b"\0"),
        attribute(b"pixelAspectRatio", b"float", pack("<f", 1)),
        attribute(b"screenWindowCenter", b"v2f", pack("<2f", 0, 0)),
        attribute(b"screenWindowWidth", b"float", pack("<f", 1)),
        b"\0",
    ))
    path = Path(path)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as target:
            temporary = Path(target.name)
            target.write(header)
            first_scanline = len(header) + 8 * height
            for y in range(height):
                target.write(pack("<Q", first_scanline + y * (8 + row_size)))
            for y in range(height):
                # Unity interleaves RGBA from the bottom row. OpenEXR stores planar channels from the top.
                source_row = height - y - 1
                start = source_row * row_size
                row = array("H")
                row.frombytes(source[start:start + row_size])
                if byteorder != "little":
                    row.byteswap()
                if any((word & 0x7c00) == 0x7c00 for word in row):
                    raise Hold(f"RGBAHalf Texture2D PathID {reader.path_id} has a non-finite value in source row {source_row}")
                target.write(pack("<ii", y, row_size))
                for _, component in channel_order:
                    plane = row[component::4]
                    if byteorder != "little":
                        plane.byteswap()
                    target.write(plane)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_rgba_precision(path, texture, reader):
    """Check the Unity serialization before using the raw FLOAT EXR route."""
    texture_format = TextureFormat(texture.m_TextureFormat)
    label = f"{texture_format.name} Texture2D PathID {reader.path_id}"
    if (texture.m_ImageCount != 1 or texture.m_TextureDimension != 2 or texture.m_ColorSpace != 0
            or reader.assets_file.header.endian != "<"
            or reader.assets_file.target_platform in {BuildTarget.Switch, BuildTarget.XBOX360}
            or texture.m_PlatformBlob or texture.m_MipsStripped):
        raise Hold(f"{label} requires a linear, little-endian, unswizzled 2D texture with no stripped mips")
    mip_count = texture.m_MipCount
    if mip_count is None and texture.m_MipMap is False:
        mip_count = 1
    if mip_count is None:
        raise Hold(f"{label} requires a declared mip count")
    payload = texture.get_image_data()
    if texture.m_CompleteImageSize != len(payload):
        raise Hold(f"{label} reports {texture.m_CompleteImageSize} payload bytes, found {len(payload)}")
    try:
        write_rgba_precision_exr(path, payload, texture.m_Width, texture.m_Height,
                                 texture_format=texture_format, mip_count=mip_count)
    except ValueError as exc:
        raise Hold(f"{label}: {exc}") from exc
