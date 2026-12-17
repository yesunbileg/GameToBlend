"""Bounded float32 raster witnesses; the RGB tolerance never changes."""
from math import copysign, isfinite
from struct import pack, unpack

RGB_TOLERANCE = 1e-5
MAX_RASTER_UV_ULP = 3
MAX_FIXED_CONTROLS = 128


def raster_coordinates(points, measured):
    """Restore known signs after ABSOLUTE UV measurements and bound each ULP."""
    def bits(value):
        return unpack("<I", pack("<f", abs(value)))[0]

    coords, peak = [], 0
    for point, values in zip(points, measured, strict=True):
        distances = []
        for expected, value in zip(point, values, strict=True):
            if not isfinite(expected) or not isfinite(value) or value < 0:
                raise ValueError("invalid raster UV magnitude")
            distances.append(abs(bits(expected) - bits(value)))
        peak = max(peak, *distances)
        coords.append(tuple(copysign(value, expected)
                            for expected, value in zip(point, values, strict=True)))
    if peak > MAX_RASTER_UV_ULP:
        raise ValueError("raster UV beyond float32 interpolation bound")
    return coords, peak


def verify_raster_witness(row, count, allowed):
    """Validate optional transport proof on the reviewed no-AO core profile."""
    if "raster_uv_witness" not in row:
        return
    try:
        from .material_sampling import swatch_ranges
    except ImportError:
        from material_sampling import swatch_ranges
    # Each tile can contribute one additional bright-texel control.
    limit = sum(min(MAX_FIXED_CONTROLS, end - start + 1) for start, end in swatch_ranges(count))
    metrics = row["raster_uv_witness"]
    if not (allowed and isinstance(metrics, dict)
            and set(metrics) == {"raster_error", "fixed_error", "ideal_error", "max_ulp", "fixed_count"}
            and type(metrics["max_ulp"]) is int and 0 <= metrics["max_ulp"] <= MAX_RASTER_UV_ULP
            and type(metrics["fixed_count"]) is int and 0 < metrics["fixed_count"] <= limit
            and type(metrics["ideal_error"]) in (int, float)
            and isfinite(metrics["ideal_error"]) and metrics["ideal_error"] >= RGB_TOLERANCE
            and all(type(metrics[k]) in (int, float)
                    and 0 <= metrics[k] < RGB_TOLERANCE
                    and metrics[k] <= row["max_linear_rgb_error"]
                    for k in ("raster_error", "fixed_error"))):
        raise ValueError("inconsistent raster UV and fixed-coordinate proof")
