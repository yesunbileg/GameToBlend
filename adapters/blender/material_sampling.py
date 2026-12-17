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


# Keep the same upper bound per rendered grid, including its control cells.
# At most four grids per source mesh, with one witness for every face.
SWATCH_TILE_TRIANGLES = 16_384
MAX_SWATCH_TRIANGLES = 4 * SWATCH_TILE_TRIANGLES


def swatch_ranges(count):
    """Ordered, non-overlapping windows of actual face centroids."""
    if type(count) is not int or not 1 <= count <= MAX_SWATCH_TRIANGLES:
        raise ValueError("invalid triangle count")
    return ((start, min(count, start + SWATCH_TILE_TRIANGLES))
            for start in range(0, count, SWATCH_TILE_TRIANGLES))


def merge_swatch_reports(chunks):
    """Keep complete coverage and the worst error among all verified grids."""
    chunks = tuple(chunks)
    sizes, rows = zip(*chunks, strict=True)
    count = sum(sizes)
    if len(rows) < 2 or sizes != tuple(end - start for start, end in swatch_ranges(count)):
        raise ValueError("incomplete swatch tile coverage")
    first = rows[0]
    invariant = ("sampling", "tint", "scope", "backface_culled")
    required = {*invariant, "uv_centroids", "chromatic", "max_linear_rgb_error",
                "max_delta_if_decoded_before_filtering"}

    def counter(value, limit):
        return type(value) is int and 0 <= value <= limit

    def finite(value):
        return type(value) in (int, float) and isfinite(value)

    def error(value):
        return finite(value) and 0 <= value < 1.e-5

    witness_key = "raster_uv_witness"
    witness_fields = {"raster_error", "fixed_error", "max_ulp", "ideal_error", "fixed_count"}

    def witness(value, maximum, size):
        if (not isinstance(value, dict) or value.keys() != witness_fields
                or not all(error(value[k]) and value[k] <= maximum
                           for k in ("raster_error", "fixed_error"))
                or not counter(value["max_ulp"], 3)
                or not finite(value["ideal_error"]) or value["ideal_error"] < 1.e-5
                or not counter(value["fixed_count"], min(size + 1, 128))
                or not value["fixed_count"]):
            raise ValueError("invalid raster UV tile proof")
        return value

    def merge_witness(values):
        return {k: (sum if k == "fixed_count" else max)(v[k] for v in values)
                for k in sorted(witness_fields)}

    base_witnesses, emission_witnesses = [], []
    for size, row in chunks:
        if (not required <= row.keys() <= required | {"ao", "emission", witness_key}
                or row.keys() - {witness_key} != first.keys() - {witness_key}
                or any(row[k] != first[k] for k in invariant)
                or row["backface_culled"] is not True or row["uv_centroids"] != size
                or not counter(row["chromatic"], size) or not error(row["max_linear_rgb_error"])
                or not finite(row["max_delta_if_decoded_before_filtering"])
                or row["max_delta_if_decoded_before_filtering"] < 0):
            raise ValueError("invalid swatch tile proof")
        if witness_key in row:
            base_witnesses.append(witness(row[witness_key], row["max_linear_rgb_error"], size))
        if "ao" in row:
            ao = row["ao"]
            if (ao.keys() != {"uv1_centroids", "minimum", "maximum", "power",
                              "samples_per_pixel", "uv_sha256"}
                    or ao["uv1_centroids"] != size
                    or any(ao[k] != first["ao"][k] for k in ("power", "samples_per_pixel", "uv_sha256"))
                    or not all(finite(ao[k]) for k in ("minimum", "maximum"))
                    or not 0 <= ao["minimum"] <= ao["maximum"] <= 1):
                raise ValueError("invalid swatch AO tile proof")
        if "emission" in row:
            glow = row["emission"]
            keys = {"max_linear_rgb_error", "control_peak", "nonzero_centroids"}
            if (not keys <= glow.keys() <= keys | {"tint", witness_key}
                    or glow.get("tint") != first["emission"].get("tint")
                    or not error(glow["max_linear_rgb_error"])
                    or not finite(glow["control_peak"]) or glow["control_peak"] <= 1.e-5
                    or not counter(glow["nonzero_centroids"], size)):
                raise ValueError("invalid swatch emission tile proof")
            if witness_key in glow:
                emission_witnesses.append(witness(glow[witness_key], glow["max_linear_rgb_error"], size))
    out = dict(first, uv_centroids=count, chromatic=sum(row["chromatic"] for row in rows),
               max_linear_rgb_error=max(row["max_linear_rgb_error"] for row in rows),
               max_delta_if_decoded_before_filtering=
               max(row["max_delta_if_decoded_before_filtering"] for row in rows))
    if "ao" in first:
        out["ao"] = dict(first["ao"], uv1_centroids=count,
                         minimum=min(row["ao"]["minimum"] for row in rows),
                         maximum=max(row["ao"]["maximum"] for row in rows))
    if "emission" in first:
        out["emission"] = dict(first["emission"],
                               max_linear_rgb_error=max(row["emission"]["max_linear_rgb_error"] for row in rows),
                               control_peak=min(row["emission"]["control_peak"] for row in rows),
                               nonzero_centroids=sum(row["emission"]["nonzero_centroids"] for row in rows))
    if base_witnesses:
        out[witness_key] = merge_witness(base_witnesses)
    if emission_witnesses:
        out["emission"][witness_key] = merge_witness(emission_witnesses)
    return out
