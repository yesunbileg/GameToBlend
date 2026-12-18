"""Optional Blender CPU check for the reviewed base and emission paths.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python verify_swatches.py -- PACKET_DIR PREVIEW.blend

Sample each triangle at its UV centroid, not a camera view of the mesh.
Only the in-memory diagnostic scene is changed. No .blend or render is kept.
"""
from array import array
import json
from math import ceil, isfinite, sqrt
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preview_static import digest, parse_obj, validate
from proof_static import AO_SHADER, CORE_SCHEMA, CORE_SHADER, NOFOG_SHADER, SLOT_PROFILE, check_packet, emission_strength
from verify_geometry import require
from swatch_raster import reproduce, rgb_errors
from material_sampling import expected, merge_swatch_reports, native_centers, swatch_ranges

WZ_DIFFUSE = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"
TOLERANCE = 1e-5


def recipe(packet, manifest, index):
    slot = packet["authored"]["slots"][index]
    shader = next(a for a in packet["selection"]["linked"] if a["id"] == slot["shader_id"])
    core = manifest["schema"] == CORE_SCHEMA
    require(shader["sha256"] in ((CORE_SHADER, NOFOG_SHADER, AO_SHADER) if core else (WZ_DIFFUSE,)),
            "unreviewed color recipe")
    return next(c["rgba"][:3] for c in slot["colors"] if c["property"] == "_StandaloneColor")


def emission(material):
    # Preserve all texture/UV nodes, authored multiply and front/back routing.
    tree = material.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    src = shader.inputs["Base Color"].links[0].from_socket
    surface = shader.outputs["BSDF"].links[0].to_socket
    emit = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(src, emit.inputs["Color"])
    tree.links.new(emit.outputs[0], surface)
    return shader, emit


def grid(obj, centers, n):
    mesh = bpy.data.meshes.new("UV centroid witnesses")
    vertices, faces = [], []
    for i in range(len(centers) + 1):
        x, y = i % n, i // n
        faces.append(tuple(range(len(vertices), len(vertices) + 4)))
        vertices.extend(((x, y, 0), (x + 1, y, 0), (x + 1, y + 1, 0), (x, y + 1, 0)))
    # One additional reversed quad witnesses the backface policy.
    faces[-1] = faces[-1][::-1]
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    layer = mesh.uv_layers.new(name="UV0")
    for face, point in zip(mesh.polygons, centers + centers[:1], strict=True):
        for index in face.loop_indices:
            layer.data[index].uv = point
    target = bpy.data.objects.new("Sampler", mesh)
    bpy.context.collection.objects.link(target)
    mesh.materials.append(obj.active_material)
    obj.hide_render = True
    return target, [layer.data[p.loop_start].uv.copy() for p in mesh.polygons]


def sample(n, count, *, spp=1):
    scene = bpy.context.scene
    camera = bpy.data.cameras.new("Witness")
    camera.type, camera.ortho_scale = "ORTHO", n
    scene.camera = bpy.data.objects.new("Witness", camera)
    bpy.context.collection.objects.link(scene.camera)
    scene.camera.location = (n / 2, n / 2, 3)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    require(type(spp) is int and spp in (1, 16, 64), "unreviewed sample count")
    scene.cycles.samples = spp
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = n * 8
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "32"
    with tempfile.TemporaryDirectory() as temp:
        scene.render.filepath = str(Path(temp) / "swatch.exr")
        require("FINISHED" in bpy.ops.render.render(write_still=True), "CPU color check")
        image = bpy.data.images.load(scene.render.filepath, check_existing=False)
        require(tuple(image.size) == (8 * n, 8 * n), "swatch grid")
        pixels = array("f", [0.0]) * (4 * (8 * n) ** 2)
        image.pixels.foreach_get(pixels)
        bpy.data.images.remove(image)
        out = []
        for i in range(count):
            x, y = (i % n) * 8 + 4, (i // n) * 8 + 4
            offset = 4 * (y * 8 * n + x)
            out.append(tuple(pixels[offset:offset + 4]))
        return out


def main():
    pos = sys.argv.index("--")
    flags = set(sys.argv[:pos])
    require(bpy.app.background and {"--factory-startup", "--disable-autoexec"} <= flags
            and not ({"--enable-autoexec", "-y"} & flags)
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts off")
    root, path = (Path(a).resolve(strict=True) for a in sys.argv[pos + 1:])
    packet = check_packet(root)
    m = packet["manifest"]
    swatch_ranges(m["mesh"]["triangles"])  # reserve the bounded all-face proof
    before = digest(path)
    geometry = parse_obj(root / "mesh.obj", m["files"]["mesh.obj"])
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False,
                                                   use_scripts=False), "read preview")
    validate(packet, root, digest(root / "manifest.json"), geometry)
    obj = bpy.context.scene.objects[0]
    reports = []
    for index, view in enumerate(m.get("slots", [m])):
        obj.active_material_index = index
        centers = [tuple(sum(geometry[1][v][axis] for v in face) / 3 for axis in (0, 1))
                   for face, group in zip(geometry[3], geometry[4], strict=True) if group == index]
        secondary = None
        if "ao" in view:
            uv1 = m["mesh"]["uv1"]["uv"]
            secondary = [tuple(sum(uv1[v][axis] for v in face) / 3 for axis in (0, 1))
                         for face, group in zip(geometry[3], geometry[4], strict=True) if group == index]
        source_uv = native_centers(geometry[1], geometry[3]) if m.get("source_scope") == "prefab" else None
        report = _sample_slot_tiled(packet, view, index, obj, centers, root, secondary, source_uv=source_uv)
        if m.get("profile") == SLOT_PROFILE:
            report.update(slot=index, material_id=m["material_ids"][index])
        reports.append(report)
    if m.get("profile") == SLOT_PROFILE:
        report = dict(slots=reports, uv_centroids=sum(r["uv_centroids"] for r in reports),
                      max_linear_rgb_error=max(r["max_linear_rgb_error"] for r in reports),
                      backface_culled=all(r["backface_culled"] for r in reports),
                      chromatic=sum(r["chromatic"] for r in reports),
                      scope="Per-slot base color and emission controls only, not lighting or runtime.")
    else:
        report = reports[0]
    require(report["uv_centroids"] == m["mesh"]["triangles"], "unverified faces")
    require(before == digest(path), "unmodified preview")
    print("CPU_SWATCH_PASS", json.dumps(dict(report, blend_sha256=before)))



def _sample_slot_tiled(packet, m, index, obj, centers, root, secondary=None, *, source_uv=None):
    bounds = tuple(swatch_ranges(len(centers)))
    if len(bounds) == 1:
        return _sample_slot(packet, m, index, obj, centers, root, secondary, source_uv=source_uv)
    # Prefab optimizations have their own exact small-mesh source-UV contract.
    require(source_uv is None and (secondary is None or len(secondary) == len(centers)),
            "tiled static slot scope")
    scene = bpy.context.scene
    original_material = obj.active_material
    camera, hidden = scene.camera, obj.hide_render
    # Every tile starts with the original graph. The swatch code temporarily
    # swaps its BSDF output, so reusing that material would change the proof.
    families = ("objects", "meshes", "cameras", "materials", "images")
    original_data = {name: {data.as_pointer() for data in getattr(bpy.data, name)}
                     for name in families}
    reports = []
    for start, end in bounds:
        obj.active_material = original_material.copy()
        try:
            witness = _sample_slot(packet, m, index, obj, centers[start:end], root,
                                   None if secondary is None else secondary[start:end])
            reports.append((end - start, witness))
        finally:
            obj.active_material, obj.hide_render, scene.camera = original_material, hidden, camera
            for name in families:
                family = getattr(bpy.data, name)
                for data in tuple(family):
                    if data.as_pointer() not in original_data[name]:
                        family.remove(data, do_unlink=True)
    return merge_swatch_reports(reports)


def _params(info):
    return {k: info[k] for k in ("scale", "offset", "orientation", "sampler") if k in info}


def _sample_slot(packet, m, index, obj, centers, root, secondary=None, *, include_alpha=False, source_uv=None):
    tint = recipe(packet, m, index)
    require(centers, "empty submesh")
    srgb = m["texture"]["color_space"] == 1
    probes = list(centers)
    if "emission" in m:
        # UV centroids may all sample black. Also exercise the brightest
        # texel without counting this control as an actual mesh sample.
        import numpy as np
        glow = read_pixels(root / m.get("emission_file", "emission.png"))
        pixels, w, h = glow
        peak = int(np.frombuffer(pixels, dtype=np.float32).reshape(-1, 4)[:, :3].max(axis=1).argmax())
        uv = [(peak % w + .5) / w, (peak // w + .5) / h]
        info = m["emission"]
        if info.get("orientation") == "flip_v":
            uv[1] = 1 - uv[1]
        require(all(info.get("scale", [1, 1])), "cannot invert zero scale for emission control")
        probes.append(tuple((v - offset) / scale for v, offset, scale in
                            zip(uv, info.get("offset", [0, 0]), info.get("scale", [1, 1]), strict=True)))
    n = ceil(sqrt(len(probes) + 1))
    target, samples = grid(obj, probes, n)
    factors = None
    if secondary is not None:
        # The bright emission control and reversed quad are not AO witnesses.
        mesh = target.data
        layer = mesh.uv_layers.new(name="UV1", do_init=False)
        source = read_pixels(root / m["ao_file"])
        factors = []
        for face, point in zip(mesh.polygons, secondary + secondary[:1] * 2, strict=True):
            for loop in face.loop_indices:
                layer.data[loop].uv = point
            uv = layer.data[face.loop_start].uv
            sample_rgb, _ = expected(*source, True, uv, [1., 1., 1.], **_params(m["ao"]))
            factors.append(sample_rgb[0] ** m["ao_intensity"])
        mesh.uv_layers.active = mesh.uv_layers["UV0"]
        mesh.uv_layers["UV0"].active_render = True
    # Fixed by verified source profile before sampling; no per-face retries.
    prefab = packet["manifest"].get("source_scope") == "prefab"
    require((source_uv is not None) == prefab, "prefab source controls")
    spp = 64 if prefab else (16 if secondary is not None else 1)
    shader, emit = emission(obj.active_material)
    pixels = read_pixels(root / m.get("texture_file", "texture.png"))
    # Use separate precision evidence only on the approved no-AO core recipe.
    source_slot = packet["authored"]["slots"][index]
    shader_sha = next(a["sha256"] for a in packet["selection"]["linked"]
                      if a["id"] == source_slot["shader_id"])
    witness = (target, emit) if shader_sha == CORE_SHADER and spp == 1 else None
    base_metrics = {}
    actual, error, sensitivity = check_channel(n, samples, pixels, srgb, tint, factors=factors,
                                               spp=spp, witness=witness, metrics=base_metrics,
                                               **_params(m["texture"]))
    sampler = m["texture"].get("sampler", "repeat")
    report = {
        "uv_centroids": len(centers), "max_linear_rgb_error": error,
        "backface_culled": True, "tint": tint,
        "sampling": f"bilinear_{sampler}_then_srgb_decode" if srgb else f"bilinear_{sampler}_linear",
        "max_delta_if_decoded_before_filtering": sensitivity,
        "chromatic": sum(max(a[:3]) - min(a[:3]) > TOLERANCE for a in actual[:len(centers)]),
        "scope": "Base color and culling only; not gameplay, lighting or shader parity.",
    }
    report.update(base_metrics)
    if prefab:
        # Preserve every existing OBJ probe. Independently evaluate the
        # centroid of the *source f32 vertices* on a second complete grid.
        require(not factors and "emission" not in m and len(source_uv) == len(centers), "prefab slot")
        bpy.data.objects.remove(target, do_unlink=True)
        target, points = grid(obj, source_uv, n)
        params = _params(m["texture"])
        controls, stored, _ = check_channel(n, points, pixels, srgb, tint, spp=spp, **params)

        def unrounded(values, coordinates):
            ref = [expected(*pixels, srgb, uv, tint, **params)[0] for uv in coordinates]
            delta = max(abs(a[c] - b[c]) for a, b in zip(values[:-1], ref, strict=True) for c in range(3))
            require(isfinite(delta) and delta < TOLERANCE, f"unrounded UV RGB error {delta:.8g}")
            return delta

        decimal = unrounded(actual, centers)
        native = unrounded(controls, source_uv)
        report["native_uv"] = dict(samples_per_pixel=spp, uv_centroids=len(source_uv), obj_rgb_error=error,
                                   decimal_rgb_error=decimal, stored_rgb_error=stored, source_rgb_error=native)
        report["max_linear_rgb_error"] = max(error, decimal, stored, native)
    del pixels
    if include_alpha:
        groups = (actual, controls) if prefab else (actual,)
        report["front_alpha_error"] = max(abs(a[3] - 1.) for group in groups for a in group[:-1])
        report["back_rgba_error"] = max(abs(a) for group in groups for a in group[-1])
    if "emission" in m:
        color = shader.inputs["Emission Color"].links[0].from_socket
        obj.active_material.node_tree.links.new(color, emit.inputs["Color"])
        emit.inputs["Strength"].default_value = shader.inputs["Emission Strength"].default_value
        authored = packet["authored"]["slots"][index]
        strength = emission_strength(authored)
        emission_tint, = [v["rgba"] for v in authored["colors"] if v["property"] == "_EmisColor"]
        factor = [v * strength for v in emission_tint[:3]]
        glow_metrics = {}
        values, delta, _ = check_channel(n, samples, glow, True, factor, spp=spp,
                                         witness=witness, metrics=glow_metrics, **_params(m["emission"]))
        brightest = max(values[-2][:3])
        require(brightest > TOLERANCE, "emission control")
        report["emission"] = dict(max_linear_rgb_error=delta, control_peak=brightest,
                                  nonzero_centroids=sum(max(a[:3]) > TOLERANCE for a in values[:-2]))
        report["emission"].update(glow_metrics)
        if emission_tint != [1., 1., 1., 1.]:
            report["emission"]["tint"] = emission_tint
        report["scope"] = "Base color, emission inputs and backface culling sampled independently."
    if factors is not None:
        report["ao"] = dict(samples_per_pixel=spp, uv1_centroids=len(centers), minimum=min(factors), maximum=max(factors),
                            power=m["ao_intensity"], uv_sha256=m["uv1_sha256"])
        report["scope"] = "Base color × AO Red (UV1), RGB emission and backface culling."
    bpy.data.objects.remove(target, do_unlink=True)
    return report


def read_pixels(path):
    source = bpy.data.images.load(str(path), check_existing=False)
    source.alpha_mode = "NONE"
    w, h = source.size
    require(not source.is_float and 0 < w * h <= 16_777_216, "8-bit source within swatch budget")
    pixels = array("f", [0.0]) * (4 * w * h)
    source.pixels.foreach_get(pixels)
    bpy.data.images.remove(source)
    return pixels, w, h


def check_channel(n, samples, source, srgb, tint, *, factors=None, spp=1,
                  witness=None, metrics=None, **params):
    pixels, w, h = source
    expected_rgb, sensitivities = zip(*(expected(pixels, w, h, srgb, uv, tint, **params) for uv in samples))
    if factors is not None:
        expected_rgb = [tuple(c * strength for c in rgb)
                        for rgb, strength in zip(expected_rgb, factors, strict=True)]
    actual = sample(n, len(samples), spp=spp)
    _validate_colors(actual)
    errors = rgb_errors(actual, expected_rgb[:-1])
    error = max(errors)
    if error >= TOLERANCE and witness is not None:
        require(spp == 1 and factors is None and isinstance(metrics, dict), "reviewed raster witness scope")
        target, emit = witness
        offenders = [i for i, delta in enumerate(errors) if delta >= TOLERANCE]
        def reference_at(uv):
            return expected(pixels, w, h, srgb, uv, tint, **params)[0]
        actual, evidence = reproduce(n, samples, actual, expected_rgb[:-1], reference_at,
                                     target, emit, offenders, error,
                                     sample=sample, validate=_validate_colors)
        metrics["raster_uv_witness"] = evidence
        error = max(evidence["raster_error"], evidence["fixed_error"])
    require(error < TOLERANCE, f"RGB error {error:.8g}")
    return actual, error, max(sensitivities)


def _validate_colors(actual):
    require(all(isfinite(c) for color in actual for c in color), "finite swatches")
    require(all(abs(a[3] - 1) < TOLERANCE for a in actual[:-1]), "opaque front-facing samples")
    require(all(abs(x) < TOLERANCE for x in actual[-1]), "backface RGBA policy")


if __name__ == "__main__":
    main()
