"""Offline texture census and per-use handoff. Images are not READY objects."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import dots, dots_v2
from .dots import require
from .library_gate import BUILD, GAME, ROOT, confined, encode, file_hash, hex_id, verify_source

RECIPE = "native-base-v2"
LEDGER = dots.loads((ROOT / "docs/texture-crunch-v1.json").read_bytes())
CHANNELS = {1: "A", 3: "RGB", 4: "RGBA", 10: "RGBA", 12: "RGBA", 17: "RGBA",
            24: "RGB", 25: "RGBA", 26: "R", 27: "RG", 28: "RGBA", 29: "RGBA"}
SPACES = ("Non-Color", "sRGB")
ROLES = {"_MainTex": "texture", "_EmissivieTexture": "emission", "_AO": "ao"}

# Pin source-qualified outputs independently of the writable cache.
PNG_INDEX = "988e1c47417c73a4da66e921e6a0bca896661ed2e5d757d713071d435d8a9653"
CENSUS_HASH = "4b796fdb14f0d4ab1a07206318b62e9b04c04f1c8f09143676d1a448f3c85302"
NO_CRUNCH_HASH = "303f9d44bb0576cbb954ba5621276d8a0a3cae17b75177246d664db25358743c"


def role_descriptor(d, role, slot, color_space=None):
    """Return a fresh image use. Share encoded file bytes, never image state."""
    _transport(d)
    require(role in ROLES and type(slot) is int and slot >= 0 and
            (color_space is None or color_space in SPACES), "invalid texture role")
    required_channels = "R" if role == "_AO" else "RGB"
    require(required_channels in d["source_channels"], "texture lacks the role's source channels")
    require(d.get("recipe_version", RECIPE) == RECIPE, "stale texture recipe")
    use = dict(d, role=role, slot=slot, source_color_space=d["color_space"],
               color_space=color_space or d["color_space"], recipe_version=RECIPE)
    return dict(use, cache_key=dots_v2.digest(use))


def _transport(d):
    dots.validate(d, d["build_id"])
    fmt = d["source_format"]
    require(d["schema"] == "gdatb.texture.v1" and d["game_id"] == GAME
            and dots_v2.source_id(d["source"], GAME, d["build_id"]) == d["texture_id"],
            "wrong texture scope")
    require(type(fmt) is int and fmt in CHANNELS and d["source_channels"] == CHANNELS[fmt]
            and d["encoding"] == ("EXR" if fmt in (17, 24) else "PNG")
            and d["alpha"] == "STRAIGHT" and d["orientation"] == "identity"
            and d["color_space"] in SPACES and type(d["file_mip_count"]) is int
            and d["file_mip_count"] == 1 and d["mip_count"] <= max(d["width"], d["height"]).bit_length(),
            "unverified transport")


def packet_roles(packet, directory, rows):
    """Bind a graph-checked static packet to validated census rows by source ID."""
    manifest = packet["manifest"]
    slots = manifest.get("slots", [manifest])
    authored = packet["authored"]["slots"]
    require(len(slots) == len(authored) > 0, "missing slot proof")
    roles = []
    for index, (slot, owner) in enumerate(zip(slots, authored, strict=True)):
        for prop, role in ROLES.items():
            if role not in slot:
                continue
            tid = slot["texture_id" if role == "texture" else role + "_texture_id"]
            row = rows.get(tid)
            require(row and row["texture_id"] == tid and row["status"] == "DECODED",
                    "missing texture evidence")
            d = row["descriptor"]
            name = slot.get(role + "_file", role + ".png")
            t = slot[role]
            require(d["texture_id"] == tid and d["source"] == row["source"]
                    and d["build_id"] == manifest["build"] and d["game_id"] == manifest["game"]
                    and d["encoding"] == "PNG" and d["payload_sha256"] == t["payload_sha256"]
                    and d["sha256"] == manifest["files"][name] == file_hash(confined(Path(directory), name))
                    and (d["width"], d["height"], d["source_format"], d["color_space"])
                    == (t["width"], t["height"], t["format"], SPACES[t["color_space"]]),
                    "packet / census mismatch")
            if "mip_count" in t:
                require(d["mip_count"] == t["mip_count"] and d["source"] == t["source"]
                        and d["orientation"] == t["orientation"] and d["alpha"] == t["alpha"],
                        "typed texture mismatch")
            require([x["texture_id"] for x in owner["textures"] if x["property"] == prop] == [tid],
                    "role is not an authored property")
            require(any(link["from"] == owner["material_id"] and link["to"] == tid
                        for link in row.get("material_links", ())), "unbound material")
            roles.append(role_descriptor(dict(d, file=name), prop, index))
    require(roles, "missing texture roles")
    return roles


def _layout(width, height, levels, fmt):
    """Independent byte layout, including sub-4x4 BC mips and expanded Crunch."""
    require(0 < width <= 16384 and 0 < height <= 16384
            and 0 < levels <= max(width, height).bit_length(), "invalid mip chain")
    sizes = []
    for n in range(levels):
        w, h = max(1, width >> n), max(1, height >> n)
        if fmt in (1, 3, 4, 17):
            sizes.append(w * h * {1: 1, 3: 3, 4: 4, 17: 8}[fmt])
        else:
            sizes.append(((w + 3) // 4) * ((h + 3) // 4) * (8 if fmt in (10, 26, 28) else 16))
    return sizes


def valid_blocks(root):
    """Names and level zero alone are insufficient evidence of complete chains."""
    try:
        for sha, proof in LEDGER.items():
            p = confined(root, sha + ".blocks")
            sizes = _layout(proof["width"], proof["height"], proof["mip_count"], proof["format"])
            if p.stat().st_size != sum(sizes) or file_hash(p) != proof["blocks_sha256"]:
                return False
        return bool(LEDGER)
    except (OSError, ValueError):
        return False


def verify_png_cache(folder):
    path = confined(folder, "png-index.json")
    require(path.stat().st_size < 1 << 20, "oversized PNG index")
    index = dots.loads(path.read_bytes())
    require(dots_v2.digest(index) == PNG_INDEX, "untrusted PNG index")
    for tid, (_, expected) in index.items():
        p = confined(folder, f"png/{hex_id(tid)}.png")
        require(p.stat().st_size <= 1 << 20 and file_hash(p) == expected, "corrupt PNG cache")
    return index



def _verify_row(row, available):
    tid, source, d = row["texture_id"], row["source"], row["descriptor"]
    fmt, space = row["format"], row["color_space"]
    payload = hex_id(row["payload_sha256"])
    require(tid == dots_v2.source_id(source, GAME, BUILD) and fmt in CHANNELS and space in (0, 1)
            and hex_id(row["object_sha256"]), "wrong source texture")
    for link in row["material_links"]:
        require(link["to"] == tid and hex_id(link["from"])
                and link["relation"].startswith("textures["), "invalid material link")
    size = row["declared_bytes"]
    inline, stream = row["inline_bytes"], row["stream_bytes"]
    path, offset = row["stream_path"], row["stream_offset"]
    require(size == inline + stream and min(inline, stream, offset) >= 0, "invalid payload size")
    if row["storage"] == "empty":
        require(not path and offset == size == row["width"] == row["height"] == 0
                and len(row["material_links"]) == 1 and d is None
                and row["status"] == "HOLD" and row["reason"], "not an empty source")
        return
    if row["storage"] == "stream":
        require(stream == size > 0 and path and not path.startswith(("/", "\\"))
                and ".." not in path.split("/") and "\\" not in path, "invalid stream")
    else:
        require(row["storage"] == "inline" and size == inline > 0 and row["inline_offset"] >= 0
                and not path and not offset, "invalid inline texture")
    sizes = _layout(row["width"], row["height"], row["mip_count"], fmt)
    if fmt in (28, 29):
        proof = LEDGER[payload]
        require(proof["filename"] == tid + ".crn"
                and all(proof[k] == row[k] for k in ("format", "mip_count", "width", "height")),
                "Crunch identity mismatch")
        if not available:
            require(d is None and row["status"] == "HOLD" and row["reason"], "unverified Crunch")
            return
        require(d["blocks_sha256"] == proof["blocks_sha256"], "Crunch chain mismatch")
    else:
        require(sizes == row["mip_bytes"] and size == sum(sizes), "invalid mip chain")
    require(row["status"] == "DECODED" and d["source"] == source and d["texture_id"] == tid
            and d["source_format"] == fmt and d["payload_sha256"] == payload
            and d["color_space"] == SPACES[space] and d["recipe_version"] == RECIPE
            and d["file"] == tid + "." + d["encoding"].lower()
            and all(d[k] == row[k] for k in ("width", "height", "mip_count")),
            "descriptor / source mismatch")
    _transport(d)


def validate_census(data, *, complete=False):
    require(data["schema"] == "gdatb.texture-census.v2" and data["build_id"] == BUILD
            and data["game_id"] == GAME and data["recipe_version"] == RECIPE
            and data["verified_sources"] == 77 and data["runtime_verified"] is False,
            "invalid texture census scope")
    rows = data["rows"]
    require(len(rows) == len({row["texture_id"] for row in rows}) == 674, "incomplete texture census")
    available = bool(data["crunch"]["textures"])
    require(not complete or available, "complete library requires all eight verified Crunch textures")
    ranges = {}
    for row in rows:
        _verify_row(row, available)
        if row["storage"] == "stream":
            path = row["stream_path"]
            owner = row["source"]["source_sha256"] if path.startswith("archive:/") else ""
            begin = row["stream_offset"]
            ranges.setdefault((owner, path), []).append((begin, begin + row["stream_bytes"]))
    for members in ranges.values():
        members.sort()
        require(all(a[1] <= b[0] for a, b in zip(members, members[1:])), "overlapping ranges")
    decoded = [row for row in rows if row["status"] == "DECODED"]
    crunch = [row for row in decoded if row["format"] in (28, 29)]
    require([sum(row["storage"] == k for row in rows) for k in ("inline", "stream", "empty")]
            == [219, 450, 5] and len(ranges) == 15, "storage census")
    require(len(decoded) == data["decoded"] == (669 if available else 661)
            and data["held"] == len(rows) - len(decoded)
            and data["mips"] == sum(r["mip_count"] for r in decoded) == (1913 if available else 1891)
            and data["crunch"] == dict(textures=len(crunch), mips=sum(r["mip_count"] for r in crunch))
            and len(crunch) == (8 if available else 0), "texture totals")
    require(dots_v2.digest(data) == (CENSUS_HASH if available else NO_CRUNCH_HASH),
            "unqualified texture evidence")
    return data


def _blocks(work):
    dst = work / "blocks"
    prebuilt = os.environ.get("GDATB_TEXTURE_BLOCKS")
    if prebuilt:
        src = Path(prebuilt)
        require(valid_blocks(src), "invalid configured Crunch blocks")
        dst.mkdir(mode=0o700)
        for sha in LEDGER:
            shutil.copyfile(src / (sha + ".blocks"), dst / (sha + ".blocks"))
    else:
        python = os.environ.get("GDATB_CODEC_PYTHON")
        if not python:
            python = sys.executable
            probe = subprocess.run([python, "-I", "-B", "-c",
                                    "from importlib.util import find_spec; "
                                    "raise SystemExit(3 if not find_spec('texture2ddecoder') else 0)"])
            if probe.returncode == 3:
                return False
            probe.check_returncode()
        helper = ROOT / "examples/texture_engine/prepare_crunch.py"
        subprocess.run([python, "-I", "-B", helper, work / "Crunch", dst],
                       check=True, stdout=subprocess.PIPE)
    require(valid_blocks(dst), "invalid verified block cache")
    return True


def _read_result(work, cached):
    path = confined(work, "census.json")
    require(path.stat().st_size < 8 << 20, "oversized texture census")
    data = validate_census(dots.loads(path.read_bytes()), complete=cached)
    index = verify_png_cache(work)
    expected = {r["texture_id"]: [r["payload_sha256"], r["descriptor"]["sha256"]]
                for r in data["rows"] if r["material_links"] and r["status"] == "DECODED"
                and r["format"] in (3, 4, 10, 12, 25) and r["encoded_bytes"] <= 1 << 20}
    require(expected == index, "census / PNG index mismatch")
    for sha, proof in LEDGER.items():
        raw = confined(work, "Crunch/" + proof["filename"])
        require(raw.stat().st_size < 1 << 20 and file_hash(raw) == sha, "corrupt Crunch source")
    if os.environ.get("GDATB_TEXTURE_KEEP_PAYLOADS") == "1":
        for r in data["rows"]:
            if r["format"] in (10, 12, 24, 25, 26, 27, 28, 29) and r["declared_bytes"]:
                p = confined(work, "payloads/" + r["texture_id"] + ".bin")
                require(p.stat().st_size == r["declared_bytes"] and file_hash(p) == r["payload_sha256"],
                        "archive hash mismatch")
    if data["crunch"]["textures"]:
        require(valid_blocks(work / "blocks"), "missing cached blocks")
    return data


def _generate(binary, source, work):
    env = dict(os.environ, GDATB_TEXTURE_PIPE="1")
    with subprocess.Popen([binary, "texture-census", source, work], env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            require(child.stdout.readline(128) == b"CRUNCH_INPUTS_VERIFIED\n",
                    "native texture worker failed before Crunch handoff")
            available = _blocks(work)
            out, _ = child.communicate(b"blocks\n" if available else b"unavailable\n")
            require(child.returncode == 0, f"native texture worker exit {child.returncode}")
            require(dots.loads(out)["decoded"] == (669 if available else 661), "unexpected image count")
        except BaseException:
            child.kill()
            raise
        finally:
            child.stdin.close()
    return _read_result(work, False)


def prepare(binary, source, cache, report, *, complete=False):
    """Verify all source files on both paths; publish only validated evidence.

    The library coordinator owns cache exclusivity. Leave modified entries
    intact; recompute in a new private directory instead of trusting them.
    """
    require(not Path(source).is_symlink(), "source root is a symlink")
    source = Path(source).resolve(strict=True)
    cache, report = Path(cache), Path(report)
    for path in (cache, report):
        require(not path.is_symlink() and not path.resolve().is_relative_to(source)
                and not source.is_relative_to(path.resolve())
                and not path.resolve().is_relative_to(ROOT), "unsafe texture output")
    require(not report.exists() and not report.resolve().is_relative_to(cache.resolve()),
            "expected new texture report outside cache")
    verify_source(source)
    cache.mkdir(mode=0o700, exist_ok=True)
    require(cache.is_dir() and cache.stat().st_uid == os.getuid()
            and not cache.stat().st_mode & 0o077, "private cache required")
    archive = os.environ.get("GDATB_TEXTURE_KEEP_PAYLOADS") == "1"
    current = cache / "textures-v2"
    if archive and current.exists() and not (current / "payloads").is_dir():
        current = cache / "textures-v2-with-payloads"
    data = None
    if current.is_dir() and not current.is_symlink():
        try:
            data = _read_result(current, True)
        except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
            pass
    if data is None:
        with tempfile.TemporaryDirectory(dir=cache, prefix=".texture-") as tmp:
            work = Path(tmp) / "work"
            data = _generate(binary, source, work)
            if complete:
                validate_census(data, complete=True)
            if not current.exists() and not current.is_symlink() and (archive or data["crunch"]["textures"]):
                work.rename(current)
            elif archive:
                raise ValueError("archive cache is inconsistent; use a new private cache")
    verify_source(source)
    with report.open("xb") as handle:
        handle.write(encode(data))
    return data
