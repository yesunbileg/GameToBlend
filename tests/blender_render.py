"""Shared render settings for pixel comparisons inside Blender."""


def set_probe_engine(scene, engine):
    try:
        scene.render.engine = engine
    except TypeError:
        if engine != "BLENDER_EEVEE":
            raise
        # Blender 4.2–4.5 exposed Eevee under its development identifier.
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    if engine == "CYCLES":
        # Compare the sampled pixels directly on builds with and without OIDN.
        scene.cycles.use_denoising = False
