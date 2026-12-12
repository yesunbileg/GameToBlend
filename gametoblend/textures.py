"""Write supported linear Unity texture data as OpenEXR scanlines."""
from UnityPy.enums import BuildTarget, TextureFormat

from .common import Hold
from .texture_precision import (
    HALF,
    PRECISION_LAYOUTS,
    check_layout,
    mip_payload_size,
    write_rgba_precision_exr,
    write_scanlines,
)

_PIXEL_BYTES = {
    TextureFormat.Alpha8: 1, TextureFormat.R8: 1, TextureFormat.RG16: 2, TextureFormat.RGB565: 2,
    TextureFormat.ARGB4444: 2, TextureFormat.RGBA4444: 2, TextureFormat.RGB24: 3,
    TextureFormat.RGBA32: 4, TextureFormat.ARGB32: 4, TextureFormat.BGRA32: 4,
}
_BLOCK_BYTES = {
    TextureFormat.DXT1: 8, TextureFormat.BC4: 8, TextureFormat.DXT5: 16,
    TextureFormat.BC5: 16, TextureFormat.BC7: 16,
}


def validate_texture(texture, reader, size):
    """Validate layout metadata before invoking a decoder or reading a stream."""
    fmt = TextureFormat(texture.m_TextureFormat)
    label = f"{fmt.name} Texture2D PathID {reader.path_id}"
    width, height = texture.m_Width, texture.m_Height
    if width <= 0 or height <= 0 or size <= 0:
        stream = getattr(texture, "m_StreamData", None)
        raise Hold(f"{label}: empty texture {width}x{height}, {size} bytes, "
                   f"stream {getattr(stream, 'path', None)!r}. Restore the authored image if needed.")
    if fmt in _PIXEL_BYTES or fmt in _BLOCK_BYTES:
        if texture.m_ImageCount != 1 or texture.m_TextureDimension != 2:
            raise Hold(f"{label} requires a single 2D texture")
        if texture.m_MipsStripped:
            raise Hold(f"{label} has stripped mips")
        if (texture.m_PlatformBlob or reader.assets_file.header.endian != "<"
                or reader.assets_file.target_platform in {BuildTarget.Switch, BuildTarget.XBOX360}):
            raise Hold(f"{label} requires an unswizzled layout")
        mips = texture.m_MipCount
        if mips is None and texture.m_MipMap is False:
            mips = 1
    elif fmt in PRECISION_LAYOUTS or fmt == TextureFormat.RGBAHalf:
        mips = _precision_mip_count(texture, reader, label)
    else:
        # Crunch and other variable-length payloads have no fixed block count.
        if texture.m_CompleteImageSize != size:
            raise Hold(f"{label} reports {texture.m_CompleteImageSize} payload bytes, found {size}")
        return
    if mips is None or not 1 <= mips <= max(width, height).bit_length():
        raise Hold(f"{label}: invalid mip count {mips}")
    if texture.m_CompleteImageSize != size:
        raise Hold(f"{label} reports {texture.m_CompleteImageSize} payload bytes, found {size}")
    if fmt in _BLOCK_BYTES:
        # Even a 1x1 tail mip occupies one complete 4x4 compression block.
        expected = _BLOCK_BYTES[fmt] * sum(
            ((max(1, width >> level) + 3) // 4) * ((max(1, height >> level) + 3) // 4)
            for level in range(mips)
        )
    else:
        pixel_size = PRECISION_LAYOUTS[fmt][0] if fmt in PRECISION_LAYOUTS else _PIXEL_BYTES.get(fmt, 8)
        expected = mip_payload_size(width, height, mips, pixel_size)
    if size != expected:
        raise Hold(f"{label}: payload needs {expected} bytes, found {size}")


def _precision_mip_count(texture, reader, label):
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
    return mip_count


def _precision_payload(texture, label):
    payload = texture.get_image_data()
    if texture.m_CompleteImageSize != len(payload):
        raise Hold(f"{label} reports {texture.m_CompleteImageSize} payload bytes, found {len(payload)}")
    return payload


def write_rgba_half(path, texture, reader):
    label = f"RGBAHalf Texture2D PathID {reader.path_id}"
    mip_count = _precision_mip_count(texture, reader, label)
    width, height = texture.m_Width, texture.m_Height
    try:
        check_layout(width, height, mip_count, HALF, dimensions_label="")
    except ValueError as exc:
        raise Hold(f"{label}: {exc}") from None
    source = _precision_payload(texture, label)
    # Export only the first mip, but verify the entire declared byte layout.
    expected_size = mip_payload_size(width, height, mip_count, HALF.pixel_size)
    if len(source) != expected_size:
        raise Hold(f"{label}: payload needs {expected_size} bytes, found {len(source)}")
    write_scanlines(
        path, source, width, height, HALF, source_pixel_size=HALF.pixel_size,
        nonfinite_error=lambda row: Hold(f"{label} has a non-finite value in source row {row}"),
    )


def write_rgba_precision(path, texture, reader):
    """Check the Unity serialization before using the raw FLOAT EXR route."""
    texture_format = TextureFormat(texture.m_TextureFormat)
    label = f"{texture_format.name} Texture2D PathID {reader.path_id}"
    mip_count = _precision_mip_count(texture, reader, label)
    payload = _precision_payload(texture, label)
    try:
        write_rgba_precision_exr(path, payload, texture.m_Width, texture.m_Height,
                                 texture_format=texture_format, mip_count=mip_count)
    except ValueError as exc:
        raise Hold(f"{label}: {exc}") from exc
