"""Re-read the first 179-worker reference and check all neutral-only assets.

Private QA only: native packets and the marked library must both be freshly
verified. Pillow is used solely for independent sampling, never for export.
"""
from array import array
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from adapters.blender import proof_static as proof
from adapters.blender.material_sampling import expected
from game_direct_api import dots, library_gate as gate

TOLERANCE = 1.e-5


def classify(source, witness):
    """Fail closed on missing data. A true colored input is never neutral."""
    try:
        glow = witness["emission"]
        if (not witness["tint"] or witness["uv_centroids"] != source["uv_centroids"]
                or not 0 < source["uv_centroids"] <= 16384
                or not glow or not TOLERANCE < glow["control_peak"] < math.inf):
            return "INSUFFICIENT_EVIDENCE"
        if (source["chromatic"] or source["nonzero_emission"] or witness["chromatic"]
                or witness["tint"] != source["tint"] or witness["backface_culled"] is not True
                or glow["nonzero_centroids"] or not 0 <= witness["max_linear_rgb_error"] < TOLERANCE
                or not 0 <= glow["max_linear_rgb_error"] < TOLERANCE):
            return "CONVERSION_ERROR"
    except (KeyError, TypeError, ValueError):
        return "INSUFFICIENT_EVIDENCE"
    return "SOURCE_NEUTRAL"


def centers(path):
    uv, points = [], []
    for line in path.read_text().splitlines():
        fields = line.split()
        if fields[:1] == ["vt"]:
            u, v = map(float, fields[1:])
            dots.require(math.isfinite(u) and math.isfinite(v), "UV0")
            uv.append((u, v))
        if fields[:1] == ["f"]:
            dots.require(len(fields) == 4, "triangle")
            face = []
            for corner in fields[1:]:
                a, b, c = map(int, corner.split("/"))
                dots.require(a == b == c and 1 <= a <= len(uv), "indexed UV")
                face.append(uv[b-1])
            points.append(tuple(array("f", (sum(p[i] for p in face)/3 for i in (0, 1)))))
    dots.require(points, "empty mesh")
    return points


class _Pixels:
    """Lazy, normalized source taps. PNG file storage is top-to-bottom."""

    def __init__(self, path):
        from PIL import Image
        with Image.open(path) as im:
            dots.require(im.format == "PNG" and 0 < im.width * im.height <= 16_777_216, "8-bit PNG")
            self.image = im.convert("RGBA")
        self.w, self.h = self.image.size

    def __len__(self):
        return self.w * self.h * 4

    def __getitem__(self, key):
        dots.require(key.start % 4 == 0 and key.stop - key.start == 3, "RGB taps only")
        row, col = divmod(key.start // 4, self.w)
        return tuple(v / 255 for v in self.image.getpixel((col, self.h - 1 - row))[:3])


def reference(directory):
    checked = proof.check_packet(directory)
    m = checked["manifest"]
    dots.require(m["schema"] == proof.CORE_SCHEMA and m["build"] == proof.PREFAB_BUILD, "Core reference")
    slot, = checked["authored"]["slots"]
    colors = {row["property"]: row["rgba"] for row in slot["colors"]}
    pixels = [_Pixels(directory / name) for name in ("texture.png", "emission.png")]
    strength = proof.emission_strength(slot)
    tint = colors["_StandaloneColor"][:3]
    multiplier = [v*strength for v in colors["_EmisColor"][:3]]
    points = centers(directory / "mesh.obj")
    dots.require(len(points) == m["mesh"]["triangles"], "indexed triangle count")
    # The graph gate has already fixed UV0 identity ST, repeat and sRGB for
    # these opaque maps; non-identity roles are not part of this v1 cohort.
    channels = [[expected(im, im.w, im.h, True, uv, factor)[0] for uv in points]
                for im, factor in zip(pixels, [tint, multiplier], strict=True)]
    base, glow = channels
    return dict(material_id=slot["material_id"], shader_id=slot["shader_id"],
                texture_id=m["texture_id"], emission_texture_id=m["emission_texture_id"],
                uv0_sha256=sha256(dots_bytes(points)).hexdigest(), uv_centroids=len(points), tint=tint,
                pixel_sha256=[m["files"][name] for name in ("texture.png", "emission.png")],
                emitted_multiplier=multiplier, chromatic=sum(max(x)-min(x) > TOLERANCE for x in base),
                minimum=min(map(min, base)), maximum=max(map(max, base)),
                max_chroma=max(max(x)-min(x) for x in base),
                nonzero_emission=sum(max(x) > TOLERANCE for x in glow))


def dots_bytes(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _inputs(library, variant):
    row = gate.document(library, "Reports/Receipts/" + gate.hex_id(variant) + ".json")
    dots.require(row["variant_id"] == variant and row["status"] == "PREVIEW"
                 and row["asset_path"] == f"Preview/Props/{variant}.blend"
                 and row["runtime_verified"] is False, "wrong reference or state")
    asset = gate.confined(library, row["asset_path"])
    inputs = row["inputs"]
    dots.require(gate.file_hash(asset) == inputs["browser"]["sha256"] == row["sha256"]
                 and inputs["static"]["sha256"] == inputs["rgb"]["blend_sha256"]
                 and inputs["rgb"]["chromatic"] == 0, "changed reference")
    return row, asset


def _blender(library, directory, variants):
    import bpy
    sys.path.insert(0, str(ROOT / "adapters/blender"))
    import verify_swatches as sw
    flags = set(sys.argv[:sys.argv.index("--")])
    dots.require(bpy.app.background and {"--factory-startup", "--disable-autoexec"} <= flags
                 and not ({"-y", "--enable-autoexec"} & flags)
                 and not bpy.context.preferences.filepaths.use_scripts_auto_execute, "scripts-off")
    for index, vid in enumerate(variants):
        row, asset = _inputs(library, vid)
        packet_dir = directory / f"{index:06}"
        dots.require("FINISHED" in bpy.ops.wm.open_mainfile(
            filepath=str(asset), load_ui=False, use_scripts=False), "open marked asset")
        obj, = bpy.context.scene.objects
        dots.require(obj["gdatb_variant_id"] == vid, "wrong marked source")
        packet = sw.check_packet(packet_dir)
        m = packet["manifest"]
        geometry = sw.parse_obj(packet_dir / "mesh.obj", m["files"]["mesh.obj"])
        sw.validate(packet, packet_dir, sw.digest(packet_dir / "manifest.json"), geometry)
        points = [tuple(sum(geometry[1][v][i] for v in face)/3 for i in (0, 1)) for face in geometry[3]]
        color = sw._sample_slot(packet, m, 0, obj, points, packet_dir, include_alpha=True)
        dots.require(sw.digest(asset) == row["sha256"], "saved asset changed")
        print("NEUTRAL_WITNESS", dots_bytes(dict(variant_id=vid, blender=bpy.app.version_string,
                                                 color=color)).decode(), flush=True)


def review(source, binary, blender, library, output):
    source, library, output = map(Path.resolve, (source, library, output))
    dots.require(not output.is_relative_to(source) and not output.is_relative_to(library)
                 and not output.exists() and output.parent.is_dir(), "separate new report")
    batch = gate.document(library, "Reports/batch.json")
    variants = gate.document(library, "Reports/color.json")["neutral_only"]
    dots.require(batch["profile"] == "all" and batch["unique_variants"] == 179
                 and batch["statuses"] == {"PREVIEW": 179} and batch["verified_sources"] == 77
                 and len(variants) == 12 and variants == sorted(set(variants)), "complete original cohort")
    source_count = len(gate.verify_source(source))
    dots.require(source_count == 77, "source corpus")
    rows = [_inputs(library, vid)[0] for vid in variants]
    requests = b"".join(dots_bytes({key: row[key] for key in ("owner_id", "renderer_id")}) + b"\n"
                        for row in rows)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        directory = Path(temp)
        native = subprocess.run([binary, "static-worker", source, directory], input=requests,
                                stdout=subprocess.PIPE, check=True, timeout=1800)
        hello, *results = map(dots.loads, native.stdout.splitlines())
        dots.require(hello["status"] == "INDEX_READY" and hello["build"] == proof.PREFAB_BUILD
                     and hello["verified_sources"] == source_count and len(results) == 12, "verified index")
        report = []
        for index, (row, result) in enumerate(zip(rows, results, strict=True)):
            packet = directory / f"{index:06}"
            doc = row["inputs"]["static"]
            dots.require(result["status"] == "STATIC_INPUT" and result["seq"] == index
                         and result["manifest_sha256"] == gate.file_hash(packet / "manifest.json")
                         == doc["manifest_sha256"] and all(result[k] == doc[k] for k in (
                             "owner_id", "renderer_id", "mesh_id", "texture_id", "emission_texture_id")),
                         "source packet or identity mismatch")
            report.append(dict(variant_id=row["variant_id"], blend_sha256=row["sha256"],
                               manifest_sha256=doc["manifest_sha256"], source=reference(packet)))
        run = subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", "--threads", "1",
                              "--python-exit-code", "91", "--python", Path(__file__).resolve(),
                              "--", library, directory, *variants], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=1800)
        if run.returncode:
            raise ValueError("Blender neutral audit: " + run.stdout[-1200:].decode("utf8", "replace"))
        witnesses = [dots.loads(line.partition(b" ")[2]) for line in run.stdout.splitlines()
                     if line.startswith(b"NEUTRAL_WITNESS ")]
        for row, entry, witness in zip(rows, report, witnesses, strict=True):
            dots.require(row["variant_id"] == witness["variant_id"] and witness["blender"] == "5.3.1",
                         "unexpected Blender source")
            statuses = [classify(entry["source"], rgb) for rgb in (row["inputs"]["rgb"], witness["color"])]
            entry.update(witness=witness["color"], status=next((s for s in statuses if s != "SOURCE_NEUTRAL"),
                                                               "SOURCE_NEUTRAL"))
    counts = Counter(row["status"] for row in report)
    summary = dict(build=proof.PREFAB_BUILD, before=source_count, after=len(gate.verify_source(source)),
                   counts={k: counts[k] for k in ("SOURCE_NEUTRAL", "CONVERSION_ERROR", "INSUFFICIENT_EVIDENCE")},
                   centroids=sum(row["source"]["uv_centroids"] for row in report), runtime_verified=False)
    dots.require(summary["before"] == summary["after"], "source changed")
    with output.open("xb") as stream:
        stream.write(dots_bytes(dict(summary=summary, rows=report)) + b"\n")
    print(dots_bytes(summary).decode())
    dots.require(counts["SOURCE_NEUTRAL"] == 12, "review incomplete")


if __name__ == "__main__":
    if "--" in sys.argv:
        root, packets, *ids = sys.argv[sys.argv.index("--") + 1:]
        _blender(Path(root), Path(packets), ids)
    else:
        review(*map(Path, sys.argv[1:]))
