"""Run the ignored Rust texture test against OpenImageIO, streaming one pair at a time.

Use the Python bundled with Blender (OpenImageIO + numpy). Input and output
directories are never reused. No game data or machine paths are copied to Git.
"""

import argparse
import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic

import numpy as np
import OpenImageIO as oiio

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from game_direct_api import dots

BUILD = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
TEST = "backend::texture_inventory::pinned_textures_have_identity_exact_ranges_and_dds"


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_file(folder, row, name):
    d = dots.validate(row[name], BUILD)
    check(
        dots.asset_id(d["source"]) == d["texture_id"] == row["asset"]["id"],
        "identity mismatch",
    )
    check(d["payload_sha256"] == row["sha256"], "payload mismatch")
    check(d["source_format"] == row["format"], "format mismatch")
    check(
        d["orientation"] == ("flip_v" if name == "dds" else "identity"),
        "invalid orientation",
    )
    file = folder / d["file"]
    check(not file.is_symlink() and file.is_file(), "invalid texture file")
    with file.open("rb") as stream:
        check(
            hashlib.file_digest(stream, "sha256").hexdigest() == d["sha256"],
            "file mismatch",
        )
        if name == "dds":
            stream.seek(148)
            check(
                hashlib.file_digest(stream, "sha256").hexdigest() == row["sha256"],
                "DDS payload mismatch",
            )
    return file


def opened(file, width, height):
    cfg = oiio.ImageSpec()
    cfg.attribute("oiio:UnassociatedAlpha", 1)
    inp = oiio.ImageInput.open(str(file), cfg)
    if inp is None:
        raise ValueError(oiio.geterror())
    spec = inp.spec()
    check((spec.width, spec.height) == (width, height), "dimension mismatch")
    return inp


def compare(row, dds, preview):
    """Independent DDS decoder or directly mapped half bits vs reopened PNG/EXR.

    DXGI 10 isn't supported by OIIO: compare all source half bits including alpha,
    RGB below zero alpha, negative zero, and subnormals. No display transform.
    """
    w, h, fmt = row["width"], row["height"], row["format"]
    hdr = fmt in (17, 24)
    kind = oiio.HALF if hdr else oiio.UINT8
    out = opened(preview, w, h)
    source = None
    different = maximum = superwhite = 0
    try:
        check(tuple(out.spec().channelnames) == ("R", "G", "B", "A"), "RGBA required")
        if fmt == 17:
            reference = np.memmap(
                dds, dtype="<f2", offset=148, mode="r", shape=(h, w, 4)
            )
        else:
            source = opened(dds, w, h)
        for y in range(0, h, 128):
            end = min(y + 128, h)
            image = out.read_scanlines(h - end, h - y, 0, 0, 4, kind)[::-1]
            if source is None:
                expected = reference[y:end]
            else:
                expected = source.read_scanlines(
                    y, end, 0, 0, source.spec().nchannels, kind
                )
            check(expected is not None, "DDS decoder failed")
            if expected.shape[-1] == 3:
                check(np.all(image[..., 3] == (1 if hdr else 255)), "non-opaque RGB")
                image = image[..., :3]
            check(image.shape == expected.shape, "channel mismatch")
            if hdr:
                image, expected = image.view(np.uint16), expected.view(np.uint16)
                magnitudes = image & 0x7FFF
                check(magnitudes.max() < 0x7C00, "nonfinite HDR image")
                superwhite += int(np.count_nonzero((image < 0x8000) & (image > 0x3C00)))
            if not np.array_equal(image, expected):
                different += int(np.count_nonzero(np.any(image != expected, axis=2)))
                maximum = max(
                    maximum, int(np.abs(image.astype(np.int32) - expected).max())
                )
    finally:
        out.close()
        if source is not None:
            source.close()
    return {
        "compared": w * h,
        "different": different,
        "max_component_delta": maximum,
        "above_one": superwhite,
    }


def process(folder, row, samples):
    preview = verify_file(folder, row, "descriptor")
    if "dds" not in row:
        return {}
    dds = verify_file(folder, row, "dds")
    if (
        samples
        and 64 <= min(row["width"], row["height"])
        and max(row["width"], row["height"]) <= 256
    ):
        directory = folder / f"sample-{row['format']}-{row['color_space']}"
        if not directory.exists():
            directory.mkdir(mode=0o700)
            for file in (preview, dds):
                shutil.copyfile(file, directory / file.name)
            (directory / "pair.json").write_text(
                json.dumps([row["descriptor"], row["dds"]])
            )
    return compare(row, dds, preview)


def run(args):
    oiio.attribute("threads", 1)
    start = monotonic()
    env = dict(
        os.environ,
        GDATB_TEXTURE_SAMPLE=str(args.output.resolve()),
        GDATB_TEXTURE_ORACLE="1",
    )
    totals = defaultdict(Counter)
    ids = set()
    first = None
    with subprocess.Popen(
        [
            str(args.test_binary.resolve()),
            "--exact",
            TEST,
            "--ignored",
            "--nocapture",
            "--test-threads=1",
        ],
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=env,
    ) as child:
        try:
            for line in child.stdout:
                if not line.startswith("GDA_TEXTURE "):
                    continue
                row = dots.loads(line.removeprefix("GDA_TEXTURE "))
                identity = row["asset"]["id"]
                check(identity not in ids, "duplicate texture")
                ids.add(identity)
                diff = process(args.output, row, args.samples)
                if first is None:
                    first = monotonic() - start
                stats = totals[row["format"]]
                stats["files"] += 1
                stats["texels"] += row["width"] * row["height"]
                for key in ("preview_bytes", "dds_bytes", "preview_us", "dds_us"):
                    stats[key] += row.get(key, 0)
                for key in ("compared", "different", "above_one"):
                    stats[key] += diff.get(key, 0)
                stats["max_delta"] = max(
                    stats["max_delta"], diff.get("max_component_delta", 0)
                )
                stats["files_different"] += int(bool(diff.get("different")))
                print(identity, file=child.stdin, flush=True)
                if len(ids) % 25 == 0:
                    print(
                        f"{len(ids)} validated in {monotonic() - start:.1f}s",
                        flush=True,
                    )
        finally:
            child.stdin.close()
        check(child.wait() == 0, "Rust census failed")
    inventory = dots.loads((args.output / "inventory.json").read_bytes())
    check(
        len(inventory) == 674
        and ids == {row["asset"]["id"] for row in inventory if "hold" not in row},
        "incomplete census",
    )
    check(len(ids) in (661, 669), "unexpected texture count")
    report = {
        "oiio": oiio.VERSION_STRING,
        "first_s": first,
        "elapsed_s": monotonic() - start,
        "rust_peak_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        "oracle_peak_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "files": len(ids),
        "held": 674 - len(ids),
        "formats": totals,
    }
    (args.output / "qa.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    for fmt in (17, 24, 25):
        check(
            totals[fmt]["compared"] == totals[fmt]["texels"]
            and not totals[fmt]["different"],
            f"bit mismatch in format {fmt}",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test_binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--samples",
        action="store_true",
        help="keep one small pair per format/color space",
    )
    run(parser.parse_args())
