"""Optional Blender CPU check for the reviewed base and emission paths.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python verify_swatches.py -- PACKET_DIR PREVIEW.blend

Sample each triangle at its UV centroid, not a camera view of the mesh.
Only the in-memory diagnostic scene is changed. No .blend or render is kept.
"""
from array import array
import json
from math import ceil, floor, isfinite, sqrt
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preview_static import digest, parse_obj, validate
from proof_static import CORE_SCHEMA, CORE_SHADER, check_packet, emission_strength
from verify_geometry import require

WZ_DIFFUSE = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"
TOLERANCE = 1e-5


def recipe(packet):
    slot = packet["authored"]["slots"][0]
    shader = next(a for a in packet["selection"]["linked"] if a["id"] == slot["shader_id"])
    core = packet["manifest"]["schema"] == CORE_SCHEMA
    require(shader["sha256"] == (CORE_SHADER if core else WZ_DIFFUSE), "unreviewed color recipe")
    return next(c["rgba"][:3] for c in slot["colors"] if c["property"] == "_StandaloneColor")


def expected(pixels, w, h, srgb, uv, tint):
    """Bilinear repeat on PNG bytes, not a readback of the packed texture."""
    x, y = uv.x * w - 0.5, uv.y * h - 0.5
    left, bottom = floor(x), floor(y)
    def linear(x):
        if not srgb:
            return x
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    rgb = [0.0, 0.0, 0.0]
    linear_first = [0.0, 0.0, 0.0]
    for px in (left, left + 1):
        for py in (bottom, bottom + 1):
            weight = (1.0 - abs(x - px)) * (1.0 - abs(y - py))
            offset = 4 * ((py % h) * w + px % w)
            for i, value in enumerate(pixels[offset:offset + 3]):
                rgb[i] += value * weight
                linear_first[i] += linear(value) * weight * tint[i]
    # Cycles CPU on 8-bit PNGs filters encoded taps, then decodes the result.
    # A mixed-texel synthetic test distinguishes the two orders. Never choose
    # whichever is closest to the render. The alternate is sensitivity only.
    rendered = tuple(linear(v) * scale for v, scale in zip(rgb, tint, strict=True))
    sensitivity = max(abs(v - ref) for v, ref in zip(rendered, linear_first, strict=True))
    return rendered, sensitivity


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
    return [layer.data[p.loop_start].uv.copy() for p in mesh.polygons]


def sample(n, count):
    scene = bpy.context.scene
    camera = bpy.data.cameras.new("Witness")
    camera.type, camera.ortho_scale = "ORTHO", n
    scene.camera = bpy.data.objects.new("Witness", camera)
    bpy.context.collection.objects.link(scene.camera)
    scene.camera.location = (n / 2, n / 2, 3)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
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
    require(0 < m["mesh"]["triangles"] <= 16384, "1 to 16384 triangle proof")
    before = digest(path)
    geometry = parse_obj(root / "mesh.obj", m["files"]["mesh.obj"])
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False,
                                                   use_scripts=False), "read preview")
    validate(packet, root, digest(root / "manifest.json"), geometry)
    tint = recipe(packet)
    obj = bpy.context.scene.objects[0]
    centers = [tuple(sum(geometry[1][v][axis] for v in face) / 3 for axis in (0, 1))
               for face in geometry[3]]
    srgb = m["texture"]["color_space"] == 1
    probes = list(centers)
    if "emission" in m:
        # UV centroids may all sample black. Also exercise the brightest
        # texel without counting this control as an actual mesh sample.
        import numpy as np
        glow = read_pixels(root / "emission.png")
        pixels, w, h = glow
        peak = int(np.frombuffer(pixels, dtype=np.float32).reshape(-1, 4)[:, :3].max(axis=1).argmax())
        probes.append(((peak % w + .5) / w, (peak // w + .5) / h))
    n = ceil(sqrt(len(probes) + 1))
    samples = grid(obj, probes, n)
    shader, emit = emission(obj.active_material)
    actual, error, sensitivity = check_channel(n, samples, read_pixels(root / "texture.png"), srgb, tint)
    report = {
        "blend_sha256": before, "uv_centroids": len(centers), "max_linear_rgb_error": error,
        "backface_culled": True, "tint": tint,
        "sampling": "bilinear_repeat_then_srgb_decode" if srgb else "bilinear_repeat_linear",
        "max_delta_if_decoded_before_filtering": sensitivity,
        "chromatic": sum(max(a[:3]) - min(a[:3]) > TOLERANCE for a in actual[:len(centers)]),
        "scope": "Base color and culling only; not gameplay, lighting or shader parity.",
    }
    if "emission" in m:
        color = shader.inputs["Emission Color"].links[0].from_socket
        obj.active_material.node_tree.links.new(color, emit.inputs["Color"])
        emit.inputs["Strength"].default_value = shader.inputs["Emission Strength"].default_value
        strength = emission_strength(packet["authored"]["slots"][0])
        values, delta, _ = check_channel(n, samples, glow, True, [strength] * 3)
        brightest = max(values[-2][:3])
        require(brightest > TOLERANCE, "emission control")
        report["emission"] = dict(max_linear_rgb_error=delta, control_peak=brightest,
                                  nonzero_centroids=sum(max(a[:3]) > TOLERANCE for a in values[:-2]))
        report["scope"] = "Base color, emission inputs and backface culling sampled independently."
    require(before == digest(path), "unmodified preview")
    print("CPU_SWATCH_PASS", json.dumps(report))


def read_pixels(path):
    source = bpy.data.images.load(str(path), check_existing=False)
    source.alpha_mode = "NONE"
    w, h = source.size
    require(not source.is_float and 0 < w * h <= 16_777_216, "8-bit source within swatch budget")
    pixels = array("f", [0.0]) * (4 * w * h)
    source.pixels.foreach_get(pixels)
    bpy.data.images.remove(source)
    return pixels, w, h


def check_channel(n, samples, source, srgb, tint):
    pixels, w, h = source
    expected_rgb, sensitivities = zip(*(expected(pixels, w, h, srgb, uv, tint) for uv in samples))
    actual = sample(n, len(samples))
    require(all(isfinite(c) for color in actual for c in color), "finite swatches")
    require(all(abs(a[3] - 1) < 1e-5 for a in actual[:-1]), "opaque front-facing samples")
    require(abs(actual[-1][3]) < 1e-5, "backface policy")
    error = max(abs(a[j] - b[j]) for a, b in zip(actual[:-1], expected_rgb[:-1], strict=True)
                for j in range(3))
    require(error < TOLERANCE, f"RGB error {error:.8g}")
    return actual, error, max(sensitivities)


if __name__ == "__main__":
    main()
