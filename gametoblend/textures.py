"""Write supported linear Unity texture data as OpenEXR scanlines."""
from UnityPy.enums import BuildTarget, TextureFormat

from .common import Hold
from .texture_precision import (
    HALF,
    check_layout,
    mip_payload_size,
    write_rgba_precision_exr,
    write_scanlines,
)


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
