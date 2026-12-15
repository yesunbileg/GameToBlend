"""Float64 reference for reviewed local material inputs, independent of bpy."""

from math import isfinite

from game_direct_api.dots import require

TOLERANCE = 1e-5


def inputs(material, base, *, glow=None, mask=None, palette=None):
    """Return linear Base Color and optional Emission Color; not lit output."""
    mode = material["kind"]
    require(
        mode in ("awake", "core", "wrapped", "worm")
        and (mode == "awake") == (palette is not None)
        and (mode == "worm") == (mask is not None)
        and (mode in ("core", "worm")) == (glow is not None),
        "unverified color inputs",
    )
    colors, params = material["colors"], material["floats"]
    emitted = None
    if glow is not None:
        emitted = tuple(
            g * k * params["_EmissiveIntensity"]
            for g, k in zip(glow, colors["_EmisColor"][:3], strict=True)
        )
    if mode == "core":
        return tuple(base[i] * colors["_StandaloneColor"][i] for i in range(3)), emitted
    w = params["_LambertWrapHack"]
    result = []
    for i, channel in enumerate(base):
        level = channel * colors["_TintColorHack"][i]
        if palette is not None:
            level *= palette[i]
        elif mask is not None:
            blood = colors["_BloodColor"]
            alpha = mask[3] * blood[3]
            level = level * (1 - alpha) + mask[i] * blood[i] * alpha + emitted[i]
        level = 1 + w * (level - 1)
        require(isfinite(level), "non-finite color")
        result.append(max(0.1, min(3.0, level)))
    return tuple(result), emitted


def check_samples(actual, reference):
    require(len(actual) == len(reference) > 0, "empty or incomplete witness grid")
    error = 0.0
    for sample, ref in zip(actual, reference, strict=True):
        require(
            len(sample) == 4
            and len(ref) == 3
            and all(map(isfinite, sample))
            and all(map(isfinite, ref))
            and abs(sample[3] - 1) < TOLERANCE,
            "invalid front-facing witness",
        )
        error = max(error, *(abs(a - b) for a, b in zip(sample[:3], ref, strict=True)))
    require(error < TOLERANCE, f"RGB error {error:.8g}")
    return error
