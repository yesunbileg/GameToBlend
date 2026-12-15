"""Optional CPU diagnostic: evaluate the existing, verified rig material graphs.

Run under Blender using --background --factory-startup --disable-autoexec.
The read-only packet and receipt directory must correspond exactly. Neither
the .blend nor its receipt is rewritten. No gameplay or lighting parity.
"""

import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "adapters/blender"), str(ROOT)]
from rig_contract import BUILD, digest, read_packet
from verify_rig import by_id, check_maps
from verify_swatches import emission, expected, grid, sample

from examples.rig_source.color_reference import TOLERANCE, check_samples, inputs
from game_direct_api.dots import loads, require, validate


def reference(image):
    """Recover straight, bottom-up storage values from the packet, not the shader."""
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp, "reference.png")
        png.write_bytes(bytes.fromhex(image["png_hex"]))
        data = bpy.data.images.load(str(png), check_existing=False)
        data.alpha_mode = "CHANNEL_PACKED"
        data.colorspace_settings.name = "Non-Color"
        w, h = data.size
        require(
            (w, h) == (image["width"], image["height"]) and not data.is_float and 0 < w * h <= 4194304,
            "invalid dimensions",
        )
        rgba = np.empty(w * h * 4, np.float32)
        data.pixels.foreach_get(rgba)
        bpy.data.images.remove(data)
    raw = np.rint(rgba * 255).astype(np.uint8)
    require(digest(raw) == image["source_rgba_sha256"], "raw orientation or alpha mismatch")
    srgb = image["color_space"] == "sRGB"
    alpha = None if srgb else memoryview(np.repeat(rgba[3::4], 4))
    return memoryview(rgba), w, h, srgb, alpha


def color(data, point):
    pixels, w, h, srgb, alpha = data
    rgb = expected(pixels, w, h, srgb, point, (1, 1, 1))[0]
    if alpha is not None:
        return (*rgb, expected(alpha, w, h, False, point, (1, 1, 1))[0][0])
    return rgb


def centers(obj, part, index):
    layer = obj.data.uv_layers[f"UV{index}"]
    values = part["uv"][index]
    points = []
    for poly, (a, b, c) in zip(obj.data.polygons, part["faces"], strict=True):
        require(tuple(poly.vertices) == (a, c, b), "triangle indices")
        for i, v in zip(poly.loop_indices, (a, c, b), strict=True):
            require(tuple(layer.data[i].uv) == tuple(Vector(values[v])), "triangle UV")
        points.append(Vector(tuple(sum(values[v][k] for v in (a, b, c)) / 3 for k in (0, 1))))
    return points


def raster_uv(tree, emit, key, points, n):
    # Measure interpolated UV magnitudes *before* the sampler. The signs are
    # known independently from the exact, inspected UV corners. ABSOLUTE
    # keeps a negative coordinate from being clipped by an emission pass.
    link = emit.inputs[0].links[0].from_socket
    meter = tree.nodes.new("ShaderNodeVectorMath")
    meter.operation = "ABSOLUTE"
    tree.links.new(tree.nodes[key + " UV"].outputs[0], meter.inputs[0])
    tree.links.new(meter.outputs[0], emit.inputs[0])
    original = np.asarray(points, dtype=np.float32)
    measured = np.asarray(sample(n, len(points)))[:, :2]
    seen = np.copysign(measured, original)
    difference = np.abs(seen - original)
    require(
        np.all(difference <= 3 * np.abs(np.spacing(original))),
        "raster UV beyond triangle float32 interpolation bound",
    )
    tree.nodes.remove(meter)
    tree.links.new(link, emit.inputs[0])
    return list(map(Vector, seen)), float(difference.max())


def mask_controls(target, n, emit, mat, textures, base, mask, actual, source):
    # A one-ULP shift in an out-of-tile UV can cross a high contrast mask
    # boundary. Check the live graph at *measured* UVs and, independently,
    # require the exact-coordinate color for every such cell. No nearest-
    # value selection or larger tolerance for the RGB comparison.
    tree = target.active_material.node_tree
    uv0, d0 = raster_uv(tree, emit, "_MainTex", base, n)
    uv1, d1 = raster_uv(tree, emit, "_BloodTexture", mask, n)
    at_raster = [
        inputs(
            mat,
            color(textures["_MainTex"], u),
            glow=color(textures["_EmissivieTexture"], u),
            mask=color(textures["_BloodTexture"], v),
        )[0]
        for u, v in zip(uv0, uv1, strict=True)
    ]
    raster_error = check_samples(actual, at_raster)
    drift = np.max(np.abs(np.asarray(actual)[:, :3] - np.asarray(source)), axis=1)
    indices = np.flatnonzero(drift >= TOLERANCE).tolist()
    require(len(indices) <= 32, "too many high-gradient cells for bounded proof")
    fixed = actual
    if indices:
        for index in indices:
            # Duplicate the exact material *only in this throwaway witness
            # scene*. Override coordinates, never color, alpha, or texture.
            witness = target.active_material.copy()
            target.data.materials.append(witness)
            target.data.polygons[index].material_index = len(target.data.materials) - 1
            witness_tree = witness.node_tree
            for key in textures:
                coords = mask[index] if key == "_BloodTexture" else base[index]
                socket = witness_tree.nodes[key].inputs["Vector"]
                constant = witness_tree.nodes.new("ShaderNodeCombineXYZ")
                constant.inputs[0].default_value = coords[0]
                constant.inputs[1].default_value = coords[1]
                witness_tree.links.new(constant.outputs[0], socket)
        fixed = sample(n, len(base))
        for index in indices:
            target.data.polygons[index].material_index = 0
    return {
        "base_error": check_samples(fixed, source),
        "raster_error": raster_error,
        "raster_uv_absolute_error": max(d0, d1),
        "raster_vs_ideal": float(drift.max()),
        "fixed_coordinate_controls": indices,
    }


def probe(obj, part, mat, images):
    count = len(part["faces"])
    require(
        0 < count <= 16384
        and obj.data.uv_layers.active.name == "UV0"
        and obj.data.uv_layers[0].active_render,
        "mesh UV scope",
    )
    base = centers(obj, part, 0)
    textures = {}
    for key, slot in mat["bindings"].items():
        if slot["active"]:
            require(
                slot["scale"] == [1, 1]
                and slot["offset"] == [0, 0]
                and slot["uv"] == int(key == "_BloodTexture"),
                "unsupported ST",
            )
            textures[key] = images[slot["texture_id"]]
    glow = textures.get("_EmissivieTexture")
    blood = textures.get("_BloodTexture")
    if glow:
        # A real peak texel is a separate control, never a mesh sample.
        pixels, w, h, _, _ = glow
        peak = int(np.frombuffer(pixels, dtype=np.float32).reshape(-1, 4)[:, :3].max(axis=1).argmax())
        base.append(Vector(((peak % w + 0.5) / w, (peak // w + 0.5) / h)))
    n = math.ceil(math.sqrt(len(base) + 1))
    # Use the new witness object, not its generated display name.
    before = set(bpy.data.objects)
    grid(obj, base, n)
    (target,) = set(bpy.data.objects) - before
    mask = [None] * len(base)
    palette = [None] * len(base)
    if blood:
        mask = centers(obj, part, 1)
        mask.extend(mask[: len(base) - count])
        layer = target.data.uv_layers.new(name="UV1", do_init=False)
        layer.data.foreach_set("uv", [k for uv in mask + mask[:1] for _ in range(4) for k in uv])
        target.data.uv_layers.active_index = 0
        target.data.uv_layers[0].active_render = True
    if mat["kind"] == "awake":
        palette = []
        actual = obj.data.color_attributes["UnityAwakePaletteRGB"].data
        for face in part["faces"]:
            bins = {int(u * 4) * 4 + int(v * 4) for u, v in (part["uv"][2][i] for i in face)}
            require(len(bins) == 1, "palette crosses cell")
            value = mat["palette"]["colors"][bins.pop()]
            require(
                all(tuple(actual[i].color) == tuple(Vector(value)) for i in face),
                "wrong palette",
            )
            palette.append(value)
        attr = target.data.color_attributes.new(
            name="UnityAwakePaletteRGB", type="FLOAT_COLOR", domain="POINT"
        )
        attr.data.foreach_set(
            "color", [k for rgb in palette + palette[:1] for _ in range(4) for k in rgb]
        )
    samples = [
        inputs(
            mat,
            color(textures["_MainTex"], uv),
            glow=color(glow, uv) if glow else None,
            mask=color(blood, other) if blood else None,
            palette=local,
        )
        for uv, other, local in zip(base, mask, palette, strict=True)
    ]
    source, emitted = zip(*samples, strict=True)
    material = obj.active_material
    tree = material.node_tree
    shader, emit = emission(material)
    actual = sample(n, len(base) + 1)
    require(abs(actual.pop()[3]) < TOLERANCE, "base back face is not transparent")
    metrics = (
        mask_controls(target, n, emit, mat, textures, base, mask, actual, source)
        if blood
        else {"base_error": check_samples(actual, source)}
    )
    report = {
        "renderer": part["renderer"]["id"],
        "material": part["material_id"],
        "base": count,
        **metrics,
        "backface_culled": True,
        "chromatic": sum(max(a[:3]) - min(a[:3]) > TOLERANCE for a in actual[:count]),
    }
    if glow:
        socket = shader.inputs["Emission Color"].links[0].from_socket
        tree.links.new(socket, emit.inputs["Color"])
        emit.inputs["Strength"].default_value = shader.inputs["Emission Strength"].default_value
        lit = sample(n, len(base) + 1)
        require(abs(lit.pop()[3]) < TOLERANCE, "emission back face is not transparent")
        report.update(
            emission=count,
            emission_error=check_samples(lit, emitted),
            nonzero_emission=sum(max(a[:3]) > TOLERANCE for a in lit[:count]),
            emission_control=max(lit[-1][:3]),
        )
        require(report["emission_control"] > TOLERANCE, "emission control failed")
    tree.links.new(shader.outputs[0], tree.nodes["Face culling"].inputs[1])
    tree.nodes.remove(emit)
    bpy.data.objects.remove(target, do_unlink=True)
    return report


def verify(row, receipt, folder):
    validate(receipt, BUILD)
    key = row["profile"]
    expected_sha = digest(json.dumps(row, sort_keys=True, separators=(",", ":")).encode())
    path = folder / (key + ".blend")
    require(
        receipt["schema"] == "gdatb.receipt.v1"
        and receipt["status"] == "PREVIEW"
        and receipt["profile"] == key
        and receipt["renderer_id"] == row["renderer_id"]
        and receipt["blender"] == bpy.app.version_string
        and receipt["recipe_version"] == "rig-local-2"
        and receipt["dependency_sha256"] == expected_sha
        and path.name == receipt["file"]
        and path.is_file()
        and not path.is_symlink()
        and path.stat().st_size <= 32 << 20
        and digest(path.read_bytes()) == receipt["sha256"],
        "wrong preview, build or receipt",
    )
    require(
        "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False),
        "open preview",
    )
    require(
        not bpy.data.libraries
        and not bpy.data.texts
        and not bpy.utils.blend_paths(absolute=True, packed=False),
        "unexpected dependencies",
    )
    objects = by_id(bpy.context.scene.objects, "source_renderer")
    require(
        set(objects) == {p["renderer"]["id"] for p in row["surfaces"]},
        "renderer coverage",
    )
    evidence = check_maps(row, objects, None)
    require(
        all(receipt["checks"][stage]["material_proof"] == evidence for stage in ("reopen", "append")),
        "changed material receipt",
    )
    for obj in objects.values():
        obj.hide_render = True
    images = {key: reference(v) for key, v in row["images"].items()}
    reports = []
    for part in row["surfaces"]:
        result = probe(
            objects[part["renderer"]["id"]],
            part,
            row["materials"][part["material_id"]],
            images,
        )
        reports.append(result)
    require(digest(path.read_bytes()) == receipt["sha256"], "preview changed")
    return {"profile": key, "sha256": receipt["sha256"], "surfaces": reports}


def main():
    i = sys.argv.index("--")
    flags = set(sys.argv[:i])
    require(
        bpy.app.background
        and {"--factory-startup", "--disable-autoexec"} <= flags
        and not {"--enable-autoexec", "-y"} & flags
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
        "scripts off",
    )
    packet, sha, root, selection = sys.argv[i + 1 :]
    rows = read_packet(packet, sha)
    folder = Path(root).resolve(strict=True)
    path = folder / "rig-receipts.json"
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= 1 << 20,
        "receipts",
    )
    receipts = loads(path.read_bytes())
    pairs = list(zip(rows, receipts, strict=True))
    results = [verify(row, r, folder) for row, r in pairs if selection in ("all", row["profile"])]
    require(results, "no such profile")
    print("RIG_SWATCH_PASS", json.dumps(results, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
