"""Paired source image/material diagnostics, not a READY or Unity runtime proof.

Blender 5.3.1 -b --factory-startup --disable-autoexec --threads 1
--python-exit-code 91 --python blender_material.py -- VERIFIED NEW_OUTPUT
"""
import hashlib
import json
import math
import resource
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

import bpy
import numpy as np
import OpenImageIO as oiio

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "adapters/blender")]
from examples.texture_engine.verify import BUILD, V1_BOUND
from game_direct_api import dots
from game_direct_api.dots import require
from material_sampling import expected
from preview_material import _check_path, _connect
from verify_swatches import grid, sample

SCALE, OFFSET = [2, 2], [.25, -.25]
LIMIT = 1.e-5


def sha(data):
    return hashlib.sha256(data).hexdigest()


def reference(path, d):
    cfg = oiio.ImageSpec()
    cfg.attribute("oiio:UnassociatedAlpha", 1)
    source = oiio.ImageInput.open(str(path), cfg)
    require(source is not None, "unreadable oracle")
    try:
        require(tuple(source.spec().channelnames) == ("R", "G", "B", "A"), "oracle channels")
        # OIIO FLOAT conversion can flush HALF subnormals. Widen half words directly.
        pixels = (source.read_image(oiio.HALF).astype(np.float32) if d["encoding"] == "EXR"
                  else source.read_image(oiio.FLOAT))
        require(pixels.shape == (d["height"], d["width"], 4) and np.isfinite(pixels).all(),
                "oracle dimensions or finite channels")
        return pixels[::-1].copy()
    finally:
        source.close()


def controls(ref):
    h, w, _ = ref.shape
    contrast = np.max(np.abs(ref - ref[::-1]), axis=2)
    points = []
    rgb = ref[:, :, :3]
    least = np.where(rgb > 0, rgb, np.inf).min(axis=2)
    for i in (contrast.argmax(), least.argmin(), ref[:, :, 3].argmin(), ref[:, :, 3].argmax(),
              ref[:, :, :3].max(axis=2).argmax()):
        y, x = divmod(int(i), w)
        points.append(((x + .5) / w, (y + .5) / h))
    points.extend(((.125, .25), (.25, .75), (.75, .5), (1., 0.), (0., 1.),
                   (.5, .5), (1.25, -.25), (-.25, .625), (-1., 1.)))
    return [tuple((v - o) / s for v, o, s in zip(point, OFFSET, SCALE, strict=True))
            for point in points], float(contrast.max())


def model(folder, d, centers):
    path = folder / d["file"]
    require(path.is_file() and not path.is_symlink(), "input path")
    raw = path.read_bytes()
    require(sha(raw) == d["sha256"], "input hash")
    image = bpy.data.images.load(str(path), check_existing=False)
    require(list(image.size) == [d["width"], d["height"]], "load dimensions")
    image.colorspace_settings.name = d["color_space"]
    image.alpha_mode = "CHANNEL_PACKED"
    image.filepath_raw = "//" + d["file"]
    image.pack(data=raw, data_len=len(raw))
    mat = bpy.data.materials.new("Channel probe")
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UV0"
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.interpolation = "Linear"
    _connect(tree, uv, tex, d, "Probe")
    emit = tree.nodes.new("ShaderNodeEmission")
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(tex.outputs["Color"], emit.inputs["Color"])
    tree.links.new(emit.outputs[0], out.inputs["Surface"])
    holder = bpy.data.objects.new("Holder", bpy.data.meshes.new("Holder"))
    holder.data.materials.append(mat)
    target, _ = grid(holder, centers, 4)
    require(target.name == "Sampler", "unexpected grid object")
    return target


def verify(obj, d, centers, ref, appended=False):
    require(obj.library is None and obj.active_material.library is None, "linked object")
    tree = obj.active_material.node_tree
    uv, = (n for n in tree.nodes if n.type == "UVMAP")
    tex, = (n for n in tree.nodes if n.type == "TEX_IMAGE")
    emit, = (n for n in tree.nodes if n.type == "EMISSION")
    out, = (n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
    links = [(tex.outputs["Color"], emit.inputs["Color"]), (emit.outputs[0], out.inputs["Surface"])]
    _check_path(links, uv, tex, d)
    require(uv.uv_map == "UV0" and tex.interpolation == "Linear"
            and all(len(dst.links) == 1 and dst.links[0].from_socket == src for src, dst in links)
            and sum(n.type == "VECT_MATH" for n in tree.nodes) == (2 if d["encoding"] == "DDS" else 1),
            "shader links or extra orientation correction")
    image = tex.image
    require(image.library is None and not image.is_dirty and image.source == "FILE"
            and image.alpha_mode == "CHANNEL_PACKED" and image.colorspace_settings.name == d["color_space"]
            and list(image.size) == [d["width"], d["height"]]
            and len(image.packed_files) == 1 and sha(image.packed_file.data) == d["sha256"],
            "packed image state")
    if not appended:
        require(image.filepath == image.packed_files[0].filepath == "//" + d["file"], "packed path")
    values = np.empty_like(ref)
    image.pixels.foreach_get(values.ravel())
    require(np.isfinite(values).all(), "nonfinite image")
    # Normalize only the diagnostic array, never the mesh UVs or the image.
    if d["orientation"] == "flip_v":
        values = values[::-1]
    delta = np.abs(values - ref)
    layer = obj.data.uv_layers["UV0"]
    for poly, center in zip(obj.data.polygons, centers + centers[:1], strict=True):
        for loop in poly.loop_indices:
            require(tuple(layer.data[loop].uv) == center, "UV changed")
    return dict(rgb=float(delta[:, :, :3].max()), alpha=float(delta[:, :, 3].max()),
                pixel_hash=sha(values.tobytes()))


def shader(obj, d, centers, ref):
    rgb = ref.ravel()
    alpha_rgb = np.repeat(ref[:, :, 3:4], 4, axis=2).ravel()
    tree = obj.active_material.node_tree
    tex, = (n for n in tree.nodes if n.type == "TEX_IMAGE")
    emit, = (n for n in tree.nodes if n.type == "EMISSION")
    errors = {}
    for channel, pixels in (("Color", rgb), ("Alpha", alpha_rgb)):
        tree.links.new(tex.outputs[channel], emit.inputs["Color"])
        actual = sample(4, len(centers))
        worst = 0.
        for uv, rgba in zip(centers, actual, strict=True):
            require(all(math.isfinite(v) for v in rgba) and abs(rgba[3] - 1) < LIMIT,
                    "unexpected render coverage")
            want, _ = expected(pixels, d["width"], d["height"],
                               channel == "Color" and d["color_space"] == "sRGB", uv,
                               [1., 1., 1.], sampler=d["sampler"], scale=SCALE, offset=OFFSET)
            for a, b in zip(rgba[:3], want, strict=True):
                worst = max(worst, abs(a - float(b)) / max(1., abs(float(b))))
        errors[channel] = worst
    tree.links.new(tex.outputs["Color"], emit.inputs["Color"])
    return errors


def trial(folder, d, path, centers, ref):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    start = perf_counter()
    model_obj = model(folder, d, centers)
    base = verify(model_obj, d, centers, ref)
    require(bpy.ops.wm.save_as_mainfile(filepath=str(path), relative_remap=False, compress=True)
            == {"FINISHED"}, "save")
    require(bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
            == {"FINISHED"}, "open")
    reopened = bpy.data.objects["Sampler"]
    require(verify(reopened, d, centers, ref) == base, "reopen pixels")
    open_error = shader(reopened, d, centers, ref)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(path), link=False) as (existing, added):
        require("Sampler" in existing.objects, "object absent")
        added.objects = ["Sampler"]
    appended = added.objects[0]
    bpy.context.collection.objects.link(appended)
    require(verify(appended, d, centers, ref, appended=True) == base, "Append pixels")
    append_error = shader(appended, d, centers, ref)
    elapsed = perf_counter() - start
    passed = (max(base["rgb"], base["alpha"]) <= 1.e-7
              and max(*open_error.values(), *append_error.values()) < LIMIT)
    return dict(wall_s=elapsed, blend_bytes=path.stat().st_size, pixels=base,
                reopen=open_error, append=append_error, matched=passed)


def run(root, output):
    flags = set(sys.argv[:sys.argv.index("--")])
    require(bpy.app.version[:3] == (5, 3, 1) and bpy.app.background
            and {"--factory-startup", "--disable-autoexec"} <= flags
            and not {"--enable-autoexec", "-y"} & flags
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "require Blender 5.3.1 scripts off")
    oiio.attribute("threads", 1)
    output.mkdir(mode=0o700)
    report = dict(blender=bpy.app.version_string, build=bpy.app.build_hash.decode(),
                  runtime_verified=False, material_scope="diagnostic only", pairs=[])
    start = perf_counter()
    inventory = dots.loads((root / "inventory.json").read_bytes())
    require(len(inventory) == len({r["asset"]["id"] for r in inventory}) == 674, "texture inventory")
    hashes = dots.loads((root / "images.json").read_bytes())
    selected = {}
    for row in inventory:
        tid = row["asset"]["id"]
        if "dds" not in row:
            continue
        if tid in V1_BOUND:
            selected["used-" + tid] = row
        elif 64 <= min(row["width"], row["height"]) and max(row["width"], row["height"]) <= 256:
            selected.setdefault(f"sample-{row['format']}-{row['color_space']}", row)
    require(len(selected) == 19 and {"used-" + tid for tid in V1_BOUND} <= selected.keys(),
            "require eight format/space controls and all eleven v1 texture IDs")
    for name, row in sorted(selected.items()):
        folder = root / name
        require(not folder.is_symlink() and not (folder / "pair.json").is_symlink(), "redirected sample")
        preview, dds = dots.loads((folder / "pair.json").read_bytes())
        require(row["build_id"] == BUILD and row["descriptor"] == preview and row["dds"] == dds
                and hashes[preview["texture_id"]]["preview_sha256"] == preview["sha256"],
                "unbound diagnostic pair")
        dots.validate(preview, BUILD)
        image = folder / preview["file"]
        require(not image.is_symlink() and sha(image.read_bytes()) == preview["sha256"], "oracle hash")
        ref = reference(image, preview)
        centers, sensitivity = controls(ref)
        item = dict(v1_dependency=name.startswith("used-"), texture_id=preview["texture_id"],
                    format=row["format"], color_space=row["color_space"], samples=len(centers),
                    vertical_sensitivity=sensitivity, comparison={})
        for kind, desc in (("preview", preview), ("dds", dds)):
            dots.validate(desc, row["build_id"])
            require(dots.asset_id(desc["source"]) == preview["texture_id"] == dds["texture_id"]
                    and desc["payload_sha256"] == row["sha256"]
                    and desc["orientation"] == ("identity" if kind == "preview" else "flip_v"),
                    "invalid pair")
            spec = dict(desc, sampler="repeat", scale=SCALE, offset=OFFSET)
            results = []
            path = output / (kind + ".blend")
            series = dict(encoding=desc["encoding"], trials=results, qualified=False)
            item["comparison"][kind] = series
            for _ in range(3):
                try:
                    results.append(trial(folder, spec, path, centers, ref))
                except (ValueError, RuntimeError) as exc:
                    series["failure"] = str(exc).split(":")[0][:90]
                    break
                finally:
                    if path.is_file():
                        path.unlink()
            if len(results) == 3:
                series.update(qualified=all(t["matched"] for t in results) and sensitivity > LIMIT,
                              cold_composite_s=row[kind + "_us"] / 1e6 + results[0]["wall_s"],
                              cached_median_s=median(t["wall_s"] for t in results[1:]))
        report["pairs"].append(item)
    report.update(elapsed_s=perf_counter() - start,
                  peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    with (output / "material.json").open("x") as out:
        json.dump(report, out, indent=2, allow_nan=False)
    print("PAIRED_MATERIAL", len(report["pairs"]), report["elapsed_s"])
    require(all(p["comparison"]["preview"]["qualified"] for p in report["pairs"]),
            "one or more PNG / EXR controls did not qualify")


if __name__ == "__main__":
    a, b = sys.argv[sys.argv.index("--") + 1:]
    run(Path(a).resolve(), Path(b).resolve())
