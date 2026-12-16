"""Run the ignored Rust texture test against OpenImageIO, streaming one pair at a time.

Use the Python bundled with Blender (OpenImageIO + numpy). Input and output
directories are never reused. No game data or machine paths are copied to Git.
"""

import argparse
import hashlib
import json
import os
import resource
import signal
import shutil
import subprocess
import struct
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

# Sealed v1 catalog dependencies, not names or new READY claims.
V1_BOUND = {
    "1472941cd13f56bbf22bbb73699052afe5c8e7948938f096c0447e0887a2a246",
    "27715173148829581a48f375c527d496dbb2a6a5564135342140dbb9bdf6de20",
    "4a657dd184168f499ff89d2546dae544ee72cf78208305ed5c5b0f9922dd2a00",
    "680b67cadb10d7378b680f98a3bf2962536fe1b74e1320e644183bccf28e6bf2",
    "7ade1927df242112ecf4e5f37e8783e46d08c7295d60af9844315cd9b8dfdf60",
    "8294e9943a5aa3d03f964d56eb5af0439651ff56974c3b9ff96a324a7327a148",
    "8768005333b66c73a654b1e9d02b3dc663c6bf4557e04bb674cb9634ea325830",
    "b3e1e02838fcc928086c1b1d6302a7cad68d3c91863e3ffbea7fee4a2d2a58a6",
    "d8dc3da1ff6dd4c1e6ee6d43fce950cd84a0ea066c1c1cfbaf95f6c88800fcfc",
    "ea1afefb7aa3acef97ec394022a46e27bf723b9630940945b7450b9614784610",
    "ecb06d0567863f88671c7ba11f42901b47d656ea5150a7b7d7970ee99bf925f5",
}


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
    check(d["alpha"] == "STRAIGHT" and row["color_space"] in (0, 1)
          and d["color_space"] == ("Non-Color", "sRGB")[row["color_space"]]
          and d["mip_count"] == row["mip_count"]
          and d["file_mip_count"] == (row["mip_count"] if name == "dds" else 1),
          "transport interpretation mismatch")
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
        if fmt in (1, 3, 4):
            reference = np.memmap(dds, dtype=np.uint8, mode="r", shape=(h, w, fmt))
        elif fmt == 17:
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
            if fmt == 1:
                image = image[..., 3:4]
            if fmt == 26:
                check(expected.shape[-1] == 4, "BC4 witness missing alpha")
                image, expected = image[..., :1], expected[..., 3:4]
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


def non_archive(folder, row, preview):
    """Read raw channels, or mount verified blocks for the independent oracle."""
    fmt = row["format"]
    check(fmt in (1, 3, 4, 26, 28, 29), "missing comparison source")
    if fmt in (28, 29):
        src = Path(os.environ["GDATB_TEXTURE_BLOCKS"]) / (row["sha256"] + ".blocks")
        expected = row["descriptor"]["blocks_sha256"]
    else:
        src, expected = folder / "source.bin", row["sha256"]
    check(src.is_file() and not src.is_symlink(), "missing original stream")
    with src.open("rb") as stream:
        check(hashlib.file_digest(stream, "sha256").hexdigest() == expected, "raw hash")
    if fmt in (1, 3, 4):
        return compare(row, src, preview)
    w, h = row["width"], row["height"]
    blocks = ((w + 3) // 4) * ((h + 3) // 4)
    size = blocks * (8 if fmt == 28 else 16)
    header = bytearray(148)
    struct.pack_into("<4s7I", header, 0, b"DDS ", 124, 0x81007, h, w, size, 0, 1)
    struct.pack_into("<2I4s", header, 76, 32, 4, b"DX10")
    struct.pack_into("<I", header, 108, 0x1000)
    struct.pack_into("<5I", header, 128, 71 if fmt == 28 else 77, 3, 0, 1, 0)
    dest = folder / "witness.dds"
    with src.open("rb") as stream:
        data = stream.read(blocks * 8 if fmt == 26 else size)
    if fmt == 26:
        # Same BC alpha plane; unused color never enters the comparison.
        witness = np.zeros((blocks, 16), dtype=np.uint8)
        witness[:, :8] = np.frombuffer(data, dtype=np.uint8).reshape(blocks, 8)
        data = witness.tobytes()
    check(len(data) == size, "short witness")
    with dest.open("xb") as stream:
        stream.write(header)
        stream.write(data)
    try:
        return compare(row, dest, preview)
    finally:
        dest.unlink()


def process(folder, row, samples):
    preview = verify_file(folder, row, "descriptor")
    if "dds" not in row:
        return non_archive(folder, row, preview)
    dds = verify_file(folder, row, "dds")
    tid = row["asset"]["id"]
    small = 64 <= min(row["width"], row["height"]) and max(row["width"], row["height"]) <= 256
    if samples and (small or tid in V1_BOUND):
        name = f"used-{tid}" if tid in V1_BOUND else f"sample-{row['format']}-{row['color_space']}"
        directory = samples / name
        if not directory.exists():
            directory.mkdir(mode=0o700)
            for file in (preview, dds):
                shutil.copyfile(file, directory / file.name)
            with (directory / "pair.json").open("x") as out:
                json.dump([row["descriptor"], row["dds"]], out)
    return compare(row, dds, preview)


def stream(args, folder, env, totals, checked, first, start):
    with subprocess.Popen(
        [str(args.test_binary.resolve()), "--exact", TEST, "--ignored", "--nocapture", "--test-threads=1"],
        text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
    ) as child:
        try:
            for line in child.stdout:
                if not line.startswith("GDA_TEXTURE "):
                    continue
                row = dots.loads(line.removeprefix("GDA_TEXTURE "))
                identity = row["asset"]["id"]
                check(identity not in checked, "duplicate texture")
                diff = process(folder, row, args.output if args.samples else None)
                checked[identity] = (row, diff)
                if first is None:
                    first = monotonic() - start
                stats = totals[row["format"]]
                stats["files"] += 1
                stats["texels"] += row["width"] * row["height"]
                for key in ("preview_bytes", "dds_bytes", "preview_us", "dds_us"):
                    stats[key] += row.get(key, 0)
                for key in ("compared", "different", "above_one"):
                    stats[key] += diff.get(key, 0)
                stats["max_delta"] = max(stats["max_delta"], diff.get("max_component_delta", 0))
                stats["files_different"] += int(bool(diff.get("different")))
                try:
                    print(identity, file=child.stdin, flush=True)
                except BrokenPipeError:
                    break
                if len(checked) % 25 == 0:
                    print(f"{len(checked)} validated in {monotonic() - start:.1f}s", flush=True)
        finally:
            try:
                child.stdin.close()
            except BrokenPipeError:
                pass
        return child.wait(), first


def control_ids(data):
    """Select the same paired diagnostic IDs as the full scan, no name matching."""
    from game_direct_api.texture_v2 import validate_census
    validate_census(data, complete=True)
    selected = {}
    for row in data["rows"]:
        tid = row["texture_id"]
        if row["status"] != "DECODED" or row["format"] not in (10, 12, 17, 24, 25):
            continue
        if tid in V1_BOUND:
            selected["used-" + tid] = row
        elif 64 <= min(row["width"], row["height"]) and max(row["width"], row["height"]) <= 256:
            selected.setdefault(f"sample-{row['format']}-{row['color_space']}", row)
    check(len(selected) == 19 and {"used-" + tid for tid in V1_BOUND} <= selected.keys(),
          "incomplete paired controls")
    return {v["texture_id"]: v for v in selected.values()}


def run(args):
    oiio.attribute("threads", 1)
    start = monotonic()
    env = dict(os.environ, GDATB_TEXTURE_ORACLE="1")
    env.pop("GDATB_TEXTURE_ORACLE_AFTER", None)
    env.pop("GDATB_TEXTURE_ORACLE_ONLY", None)
    selection = None
    if args.controls_census:
        src = args.controls_census
        check(args.samples and not src.is_symlink() and 0 < src.stat().st_size < 8 << 20,
              "controls need a canonical census and --samples")
        selection = control_ids(dots.loads(src.read_bytes()))
        env["GDATB_TEXTURE_ORACLE_ONLY"] = ",".join(sorted(selection))
    totals = defaultdict(Counter)
    checked, first = {}, None
    for attempt in range(3):
        folder = args.output if not attempt else args.output / f"retry-{attempt}"
        env["GDATB_TEXTURE_SAMPLE"] = str(folder.resolve())
        prior = len(checked)
        status, first = stream(args, folder, env, totals, checked, first, start)
        if status == 0:
            break
        check(status == -signal.SIGKILL and len(checked) > prior and attempt < 2,
              f"Rust census failed: exit {status}, {len(checked)} confirmed")
        env["GDATB_TEXTURE_ORACLE_AFTER"] = max(checked)
        print(f"Worker killed; retry after {len(checked)} checked IDs", flush=True)
    inventory = dots.loads((folder / "inventory.json").read_bytes())
    decoded = {row["asset"]["id"] for row in inventory if "hold" not in row}
    check(len(inventory) == 674 and len(decoded) in (661, 669)
          and set(checked) == (decoded if selection is None else set(selection)),
          "incomplete source inventory")
    if selection:
        for tid, certified in selection.items():
            row, _ = checked[tid]
            desc = {k: v for k, v in certified["descriptor"].items() if k != "recipe_version"}
            check(row["descriptor"] == desc, "paired control differs from canonical census")
    if attempt:
        # The resume point and completed evidence live only in the current
        # verifier. On restart recheck every original source/range binding.
        for i, row in enumerate(inventory):
            if row["asset"]["id"] not in checked:
                continue
            before, _ = checked[row["asset"]["id"]]
            check(all(k.endswith("_us") or v == before[k] for k, v in row.items()),
                  "source changed during retry")
            inventory[i] = before
        with (args.output / "inventory.json").open("x") as out:
            json.dump(inventory, out, separators=(",", ":"))
    if args.samples:
        check({p.name[5:] for p in args.output.glob("used-*")} == V1_BOUND,
              "incomplete v1 paired controls")
    for fmt, values in totals.items():
        check(values["compared"] == values["texels"], f"missing comparison in format {fmt}")
        check(values["max_delta"] <= (1 if fmt in (10, 12, 26, 28, 29) else 0),
              f"unexpected delta in format {fmt}")
    for fmt in (17, 24, 25):
        check(totals[fmt]["compared"] == totals[fmt]["texels"] and not totals[fmt]["different"],
              f"bit mismatch in format {fmt}")
    report = dict(
        oiio=oiio.VERSION_STRING, retries=attempt, first_s=first, elapsed_s=monotonic() - start,
        rust_peak_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        oracle_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        files=len(checked), source_decoded=len(decoded), held=674-len(decoded), formats=totals,
        scope="paired-controls" if selection else "all-decoded-textures",
    )
    # Retain path-free per-file errors, not image buffers.
    exact = {tid: dict(diff, payload_sha256=row["sha256"], preview_sha256=row["descriptor"]["sha256"])
             for tid, (row, diff) in checked.items()}
    for name, value in (("images.json", exact), ("qa.json", report)):
        with (args.output / name).open("x") as out:
            json.dump(value, out, indent=2, sort_keys=True)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test_binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--samples", action="store_true",
                        help="keep small transport pairs and the eleven sealed v1 uses")
    parser.add_argument("--controls-census", type=Path,
                        help="limited cohort from a verified 669-image census, never full coverage")
    run(parser.parse_args())
