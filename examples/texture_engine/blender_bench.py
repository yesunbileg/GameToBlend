"""Independent Blender storage qualification, not a material or GPU claim.

Run this file once for each transport in a fresh --factory-startup process:
    --python blender_bench.py -- PAIR_ROOT NEW_RESULT_DIR preview|dds

PAIR_ROOT is the output from verify.py --samples. Only synthetic, packed
image-only projects are built; they are not candidates for the READY library.
"""

import hashlib
import json
import resource
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from game_direct_api import dots


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pixels(image, d):
    w, h = image.size
    require([w, h] == [d["width"], d["height"]], "image dimensions")
    require(image.colorspace_settings.name == d["color_space"], "color space")
    require(image.alpha_mode == "CHANNEL_PACKED", "packed channels")
    p = np.empty((h, w, 4), np.float32)
    image.pixels.foreach_get(p.ravel())
    require(np.isfinite(p).all(), "nonfinite pixels")
    if d["orientation"] == "flip_v":
        p = p[::-1]
    return digest(p.tobytes())


def verify_image(image, d, expected, appended=False):
    require(image is not None and image.library is None, "missing or linked image")
    require(
        image.packed_file and digest(image.packed_file.data) == d["sha256"],
        "packed file",
    )
    require(
        len(image.packed_files) == 1 and image.source == "FILE" and not image.is_dirty,
        "image state",
    )
    if not appended:
        require(
            image.filepath == image.packed_files[0].filepath == "//" + d["file"],
            "external path",
        )
    else:
        require(Path(image.filepath).name == d["file"], "append path")

    require(pixels(image, d) == expected, "reloaded samples changed")


def bench(folder, d, destination):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    start = perf_counter()
    path = folder / d["file"]
    require(not path.is_symlink() and path.is_file(), "input path")
    raw = path.read_bytes()
    require(digest(raw) == d["sha256"], "input file")
    img = bpy.data.images.load(str(path), check_existing=False)
    img.name = "TransportProbe"
    img.colorspace_settings.name = d["color_space"]
    img.alpha_mode = "CHANNEL_PACKED"
    expected = pixels(img, d)
    img.use_fake_user = True
    img.filepath_raw = "//" + d["file"]
    img.pack(data=raw, data_len=len(raw))
    verify_image(img, d, expected)
    require(
        bpy.ops.wm.save_as_mainfile(
            filepath=str(destination), relative_remap=False, compress=True
        )
        == {"FINISHED"},
        "save",
    )
    require(
        bpy.ops.wm.open_mainfile(
            filepath=str(destination), load_ui=False, use_scripts=False
        )
        == {"FINISHED"},
        "reopen",
    )
    verify_image(bpy.data.images.get("TransportProbe"), d, expected)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(destination), link=False) as (existing, added):
        require("TransportProbe" in existing.images, "image absent")
        added.images = ["TransportProbe"]
    verify_image(added.images[0], d, expected, appended=True)
    return {
        "s": perf_counter() - start,
        "packed_bytes": destination.stat().st_size,
        "pixels": expected,
    }


def run(root, output, kind):
    require(kind in ("preview", "dds"), "choose preview or dds")
    output.mkdir(mode=0o700)
    report = {
        "version": bpy.app.version_string,
        "build": bpy.app.build_hash.decode(),
        "kind": kind,
        "timings": {},
        "failed": {},
    }
    begin = perf_counter()
    for folder in sorted(root.glob("sample-*")):
        preview, dds = dots.loads((folder / "pair.json").read_bytes())
        d = preview if kind == "preview" else dds
        dots.validate(d, d["build_id"])
        require(
            dots.asset_id(d["source"]) == preview["texture_id"] == dds["texture_id"],
            "texture ID",
        )
        path = output / (folder.name + ".blend")
        records = []
        for attempt in range(11):
            try:
                records.append(bench(folder, d, path))
                report.setdefault("first_verified_s", perf_counter() - begin)
            except (ValueError, RuntimeError) as exc:
                report["failed"][folder.name] = {
                    "reason": type(exc).__name__,
                    "step": str(exc).split(":")[0][:100],
                    "attempt": attempt,
                }
                break
            finally:
                if path.is_file():
                    path.unlink()
        if len(records) == 11:
            require(len({r["pixels"] for r in records}) == 1, "unstable Blender pixels")
            warm = [r["s"] for r in records[1:]]
            report["timings"][folder.name] = {
                "cold_s": records[0]["s"],
                "warm_s": warm,
                "median_s": median(warm),
                "p95_s": max(warm),
                "packed_bytes": records[-1]["packed_bytes"],
                "file_bytes": (folder / d["file"]).stat().st_size,
                "pixels": records[0]["pixels"],
                "warm_per_second": 10 / sum(warm),
            }
    require(report["timings"] or report["failed"], "no input pairs")
    report["peak_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report["elapsed_s"] = perf_counter() - begin
    (output / "benchmark.json").write_text(json.dumps(report, indent=2))
    print("TRANSPORT", kind, len(report["timings"]), len(report["failed"]))


if __name__ == "__main__":
    source, destination, mode = sys.argv[sys.argv.index("--") + 1 :]
    run(Path(source).resolve(), Path(destination).resolve(), mode)
