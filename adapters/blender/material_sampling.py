"""Offline linear-RGB reference. No Blender, no inferred material parameters."""
from math import floor, isfinite
from struct import pack, unpack


def native_centers(points, faces):
    """Restore the exact binary32 vertex values before averaging in binary64.

    Rust emits shortest-roundtrip OBJ decimals for source f32 UVs. Averaging
    the decimal spellings directly can move a centroid by an entire f32 ULP.
    """
    vertices = [unpack("<ff", pack("<ff", *point)) for point in points]
    return [tuple(sum(vertices[v][axis] for v in face) / 3 for axis in (0, 1)) for face in faces]


def mapped_uv(uv, scale, offset, orientation):
    """Unity scale/offset first, then compensate for the selected file's row order."""
    if orientation not in ("identity", "flip_v"):
        raise ValueError("unsupported texture orientation")
    u, v = (x * k + b for x, k, b in zip(uv, scale, offset, strict=True))
    if not isfinite(u) or not isfinite(v):
        raise ValueError("nonfinite UV transform")
    return u, (1.0 - v if orientation == "flip_v" else v)


def expected(pixels, w, h, srgb, uv, tint, *, scale=(1, 1), offset=(0, 0),
             orientation="identity", sampler="repeat"):
    """Return sampled RGB and sensitivity to decoding sRGB before filtering.

    pixels are bottom-up straight RGBA storage values, not premultiplied. These
    opaque recipes use RGB including taps with alpha zero. This is not mip or
    anisotropic filtering, or a Unity lighting or runtime equivalence claim.
    """
    if sampler not in ("repeat", "clamp"):
        raise ValueError("unsupported sampler")
    if w <= 0 or h <= 0 or len(pixels) != 4 * w * h:
        raise ValueError("invalid RGBA pixel dimensions")
    u, v = mapped_uv(uv, scale, offset, orientation)
    x, y = u * w - .5, v * h - .5
    left, bottom = floor(x), floor(y)

    def address(i, size):
        return i % size if sampler == "repeat" else max(0, min(i, size - 1))

    def linear(x):
        if not srgb:
            return x
        return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4

    rgb = [0., 0., 0.]
    linear_first = [0., 0., 0.]
    for px in (left, left + 1):
        for py in (bottom, bottom + 1):
            weight = (1. - abs(x - px)) * (1. - abs(y - py))
            index = 4 * (address(py, h) * w + address(px, w))
            for i, value in enumerate(pixels[index:index + 3]):
                if not isfinite(value):
                    raise ValueError("nonfinite texture channel")
                rgb[i] += value * weight
                linear_first[i] += linear(value) * weight * tint[i]
    # Cycles CPU on byte textures filters encoded taps, then decodes.
    # Do not choose the alternate based on whichever is nearer to a render.
    rendered = tuple(linear(v) * k for v, k in zip(rgb, tint, strict=True))
    sensitivity = max(abs(v - ref) for v, ref in zip(rendered, linear_first, strict=True))
    return rendered, sensitivity
