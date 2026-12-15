"""Diagnostic only: compare SDR source PNG against PNG and DX10 DDS via Cycles.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python verify_texture_pair.py -- DIRECTORY_WITH_PAIR_JSON [...]
No production material, rendering, or file is saved. Both samplers and the
nontrivial transform are deliberately selected controls, not authored state.
"""
from math import ceil, sqrt
from pathlib import Path
import json
import sys
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from material_sampling import expected
from preview_material import _material, _check_path
from slot_packet import read_color_pair
from verify_swatches import grid, emission, read_pixels, check_channel, require, TOLERANCE

SCALE, OFFSET = [2, 2], [.25, -.25]


def probe_uvs(source):
    pixels, width, height = source
    rgb = np.frombuffer(pixels, dtype=np.float32).reshape(height, width, 4)[:, :, :3]
    diff = np.max(np.abs(rgb - rgb[::-1]), axis=2)
    y, x = divmod(int(diff.argmax()), width)
    test = [((x+.5)/width, (y+.5)/height), (.125, .25), (.25, .75), (.75, .5),
            (1., 0.), (0., 1.), (.5, .5), (1.25, -.25), (-.25, .625), (-1., 1.)]
    # Invert this diagnostic's ST so e.g. the first probe is the texel whose
    # vertical reflection differs the most *after* applying the transform.
    return [tuple((v-o)/s for v, o, s in zip(p, OFFSET, SCALE, strict=True)) for p in test]


def compare(root):
    png, dds = read_color_pair(root)
    source = read_pixels(root / png["file"])
    srgb = png["color_space"] == "sRGB"
    centers = probe_uvs(source)
    tint = [1., 1., 1., 1.]
    n = ceil(sqrt(len(centers) + 1))
    records = []
    for row in (png, dds):
        for sampler in ("repeat", "clamp"):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            obj = bpy.data.objects.new("Witness holder", bpy.data.meshes.new("Witness holder"))
            info = dict(row, scale=SCALE, offset=OFFSET, sampler=sampler)
            manifest = dict(texture=info, texture_file=row["file"], texture_id=row["texture_id"],
                            files={row["file"]: row["sha256"]})
            tags = dict(gdatb_material_id="diagnostic", gdatb_serialized_slot="control")
            mat = _material(root, manifest, tags, tint, row["color_space"], None, {})
            obj.data.materials.append(mat)
            tree = mat.node_tree
            shader_uv = next(node for node in tree.nodes if node.type == "UVMAP")
            tex = next(node for node in tree.nodes if node.type == "TEX_IMAGE")
            links = []
            _check_path(links, shader_uv, tex, info)
            require(all(len(dst.links) == 1 and dst.links[0].from_socket == src for src, dst in links),
                    "unverified transform links")
            paths = {node for node in tree.nodes if node.type == "VECT_MATH"}
            require(len(paths) == (2 if row is dds else 1), "not exactly one correction after ST")
            _, samples = grid(obj, centers, n)
            emission(mat)
            # Canonical samples always come from the PNG, never a DDS re-read.
            actual, error, _ = check_channel(n, samples, source, srgb, tint[:3],
                                             sampler=sampler, scale=SCALE, offset=OFFSET)
            wrong, _ = expected(*source, srgb, samples[0], tint[:3], sampler=sampler,
                                scale=SCALE, offset=OFFSET, orientation="flip_v")
            sensitivity = max(abs(x - y) for x, y in zip(actual[0][:3], wrong, strict=True))
            require(sensitivity > TOLERANCE, "no discriminating vertically asymmetric control")
            records.append(dict(encoding=row["encoding"], sampler=sampler, orientation=row["orientation"],
                                samples=len(centers), max_linear_rgb_error=error,
                                delta_if_reversed=sensitivity))
    return dict(blender=bpy.app.version_string, texture_id=png["texture_id"], encoding=png["source_format"],
                color_space=png["color_space"], png_sha256=png["sha256"], dds_sha256=dds["sha256"],
                checks=records, runtime_verified=False, ready=False)


if __name__ == "__main__":
    pos = sys.argv.index("--")
    flags = set(sys.argv[:pos])
    require(bpy.app.background and {"--factory-startup", "--disable-autoexec"} <= flags
            and not ({"--enable-autoexec", "-y"} & flags)
            and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts off")
    require(sys.argv[pos+1:], "expected pair directory")
    for directory in sys.argv[pos+1:]:
        print("CPU_PAIR_PASS", json.dumps(compare(Path(directory).absolute())))
