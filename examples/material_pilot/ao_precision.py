"""Private, diagnostic-only decomposition of AO RGB error in Blender 5.3.1.

Usage: blender -b --factory-startup --disable-autoexec --threads 1
       --python-exit-code 91 --python ao_precision.py -- PACKET ASSET.blend [...]
No saved material is edited. No per-point acceptance selection or UV substitution.
"""
from math import ceil, isfinite, sqrt
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "adapters/blender"))
import verify_swatches as sw
from verify_geometry import require


def delta(a, b, n):
    return max(abs(a[i] - b[i]) for i in range(n))


def worst(left, right, n=3):
    require(len(left) == len(right) > 0, "matching counts")
    return max(delta(x, y, n) for x, y in zip(left, right, strict=True))


def report(directory, asset):
    import json
    checked, before = sw.check_packet(directory), sw.digest(asset)
    manifest = checked["manifest"]
    view, = manifest["slots"]
    require(view["shader_sha256"] == sw.AO_SHADER and "ao" in view, "one real AO binding")
    geometry = sw.parse_obj(directory / "mesh.obj", manifest["files"]["mesh.obj"])
    require("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(asset), load_ui=False, use_scripts=False),
            "scripts-disabled asset")
    sw.validate(checked, directory, sw.digest(directory / "manifest.json"), geometry)
    obj, = bpy.context.scene.objects
    count = len(geometry[3])
    require(0 < count <= 16384, "diagnostic limit")

    def centers(stream):
        return [tuple(sum(stream[v][axis] for v in face)/3 for axis in (0, 1)) for face in geometry[3]]

    original = [centers(stream) for stream in (geometry[1], manifest["mesh"]["uv1"]["uv"])]
    n = ceil(sqrt(count + 2))
    target, first = sw.grid(obj, original[0] + original[0][:1], n)
    mesh = target.data
    second = mesh.uv_layers.new(name="UV1", do_init=False)
    for poly, uv in zip(mesh.polygons, original[1] + original[1][:1]*2, strict=True):
        for k in poly.loop_indices:
            second.data[k].uv = uv
    stored = [first[:count], [second.data[p.loop_start].uv.copy() for p in list(mesh.polygons)[:count]]]
    mesh.uv_layers.active = mesh.uv_layers["UV0"]
    mesh.uv_layers["UV0"].active_render = True
    mat = obj.active_material
    _, emission = sw.emission(mat)
    single, fixed = [sw.sample(n, count, spp=s) for s in (1, 16)]
    sampled = []
    for name in ("UV0", "UV1"):
        uv, = [node for node in mat.node_tree.nodes if node.type == "UVMAP" and node.uv_map == name]
        mat.node_tree.links.new(uv.outputs["UV"], emission.inputs["Color"])
        sampled.append(sw.sample(n, count))
    require(all(isfinite(x) for samples in (single, fixed, *sampled) for row in samples for x in row),
            "finite controls")
    base_image = sw.read_pixels(directory / view["texture_file"])
    ao_image = sw.read_pixels(directory / view["ao_file"])
    tint = sw.recipe(checked, view, 0)

    def reference(sets):
        colors = []
        for uv0, uv1 in zip(*sets, strict=True):
            base, _ = sw.expected(*base_image, True, uv0[:2], tint, **sw._params(view["texture"]))
            ao, _ = sw.expected(*ao_image, True, uv1[:2], [1.]*3, **sw._params(view["ao"]))
            colors.append(tuple(c * ao[0]**view["ao_intensity"] for c in base))
        return colors

    source, saved, measured = map(reference, (original, stored, sampled))
    sources = [delta(x, y, 3) for x, y in zip(single, saved, strict=True)]
    failures = [i for i, err in enumerate(sources) if err >= sw.TOLERANCE]
    result = dict(mesh_id=manifest["mesh_id"], triangles=count, blend_sha256=before,
                  uv1_sha256=view["uv1_sha256"], one_ray_failing_faces=failures, one_ray_rgb=max(sources),
                  uv_storage=[worst(original[i], stored[i], 2) for i in (0, 1)],
                  ray_uv=[worst(stored[i], sampled[i], 2) for i in (0, 1)],
                  storage_rgb=worst(source, saved), interpolation_rgb=worst(saved, measured),
                  sampling_rgb=worst(single, measured), fixed16_rgb=worst(fixed, saved),
                  fixed16_native_rgb=worst(fixed, source), runtime_verified=False)
    print("AO_PRECISION", json.dumps(result, sort_keys=True, allow_nan=False), flush=True)
    require(result["fixed16_rgb"] < sw.TOLERANCE and result["fixed16_native_rgb"] < sw.TOLERANCE
            and result["sampling_rgb"] < sw.TOLERANCE and before == sw.digest(asset), "AO proof")


if __name__ == "__main__":
    index = sys.argv.index("--")
    flags = set(sys.argv[:index])
    require(bpy.app.background and {"--disable-autoexec", "--factory-startup"} <= flags
            and not flags & {"--enable-autoexec", "-y"} and bpy.app.version_string == "5.3.1"
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts-off Blender 5.3.1")
    args = sys.argv[index + 1:]
    require(args and len(args) % 2 == 0, "packet and asset pairs")
    for root, path in zip(args[::2], args[1::2], strict=True):
        report(Path(root).resolve(strict=True), Path(path).resolve(strict=True))
