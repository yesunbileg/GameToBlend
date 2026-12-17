"""One selected local renderer → scripts-off verified static Blender PREVIEW.

Only the final asset.blend and receipt.json are published. This orchestrator
does not decode Unity files itself and does not turn a preview into READY.
"""
import argparse
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from .swatch_precision import verify_raster_witness
    from .proof_static import (
        AO_SHADER, CORE_SCHEMA, CORE_SHADER, EMISSION_PROPERTY, NOFOG_SHADER, SLOT_PROFILE, TINT_ID,
        TINT_COLOR, check_packet, emission_strength,
    )
else:
    from swatch_precision import verify_raster_witness
    from proof_static import (
        AO_SHADER, CORE_SCHEMA, CORE_SHADER, EMISSION_PROPERTY, NOFOG_SHADER, SLOT_PROFILE, TINT_ID,
        TINT_COLOR, check_packet, emission_strength,
    )


def require(condition, label):
    if not condition:
        raise ValueError(label)


def digest(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size > 0,
            f"missing regular file: {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(fresh, destination):
    # os.rename may silently replace an existing empty directory on Linux.
    # Keep both files private until the atomic no-replace operation succeeds.
    if os.name == "nt":
        os.rename(fresh, destination)
        return
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None or not sys.platform.startswith("linux"):
        raise OSError("no atomic no-replace directory publication on this platform")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    at_fdcwd, noreplace = -100, 1
    if rename(at_fdcwd, os.fsencode(fresh), at_fdcwd, os.fsencode(destination), noreplace):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(destination))


def check_shader_proof(packet, material):
    # check_packet pinned the actual serialized Shader digest and source links.
    # Bind the *receipt* to that shader, texture, and exact renderer tint too.
    m = packet["manifest"]
    if m.get("profile") == SLOT_PROFILE:
        require(material.get("mapping") == SLOT_PROFILE and isinstance(material.get("slots"), list),
                "missing indexed shader proof")
        for i, (slot, doc, result) in enumerate(zip(packet["authored"]["slots"], m["slots"],
                                                    material["slots"], strict=True)):
            require(type(result.get("slot")) is int and result["slot"] == i, "wrong slot proof")
            _check_one(slot, doc, result, doc["shader_sha256"])
            for role in ("texture", "emission", "ao"):
                if role not in doc:
                    continue
                record = result if role == "texture" else result[role]
                require(all(record.get(k) == doc[role][k] for k in
                            ("sampler", "scale", "offset", "orientation")), "wrong sampler proof")
        return
    slot = packet["authored"]["slots"][0]
    shader = next(n for n in packet["selection"]["linked"] if n["id"] == slot["shader_id"])
    _check_one(slot, m, material, shader["sha256"])


def _check_one(slot, doc, material, shader_sha):
    tint = next(c["rgba"] for c in slot["colors"] if c["property"] == "_StandaloneColor")
    core = doc["schema"] == CORE_SCHEMA
    expected = {
        "material_id": slot["material_id"], "texture_id": doc["texture_id"],
        "shader_sha256": shader_sha, "property": "_MainTex",
        "packed_sha256": doc["files"][doc.get("texture_file", "texture.png")],
        "color_space": "sRGB" if doc["texture"]["color_space"] else "Non-Color",
        "width": doc["texture"]["width"], "height": doc["texture"]["height"],
        "mapping": ("wzcorewar-ao-v1" if shader_sha == AO_SHADER else
                    "wzcorewar-nofog-v1" if shader_sha == NOFOG_SHADER else
                    "wzcorewar-forward-v1" if core else "wzdiffuse-v1"),
        "tint_property": "_StandaloneColor", "tint": tint[:3] + [1.0], "cull": "Back",
    }
    require(("emission" in material) == core, "unexpected emission proof")
    if core:
        expected["emission"] = dict(
            texture_id=doc["emission_texture_id"],
            packed_sha256=doc["files"][doc.get("emission_file", "emission.png")],
            property=EMISSION_PROPERTY, color_space="sRGB", strength=emission_strength(slot))
        if slot["material_id"] == TINT_ID:
            expected["mapping"] = "wzcorewar-tint-v2"
            expected["emission"].update(tint=TINT_COLOR, tint_property="_EmisColor")
        if "slot" in doc:
            expected["emission"].update({k: doc["emission"][k] for k in
                                         ("sampler", "orientation", "scale", "offset")})
    require(("ao" in material) == ("ao" in doc), "unexpected AO proof")
    if "ao" in doc:
        expected["ao"] = dict(texture_id=doc["ao_texture_id"], packed_sha256=doc["files"][doc["ao_file"]],
                              property="_AO", color_space="sRGB", channel="R", uv_set=1,
                              power=doc["ao_intensity"], uv_sha256=doc["uv1_sha256"])
        expected["ao"].update({k: doc["ao"][k] for k in ("sampler", "orientation", "scale", "offset")})
    require(all(material.get(k) == v for k, v in expected.items()),
            "inconsistent shader proof")


def check_color_proof(packet, report, sha256):
    """Bind the typed CPU swatches to this exact preview and each ordered slot."""
    m = packet["manifest"]
    rows = report["slots"]
    require(m["profile"] == SLOT_PROFILE and report["blend_sha256"] == sha256
            and report["backface_culled"] is True and isinstance(rows, list)
            and len(rows) == len(m["material_ids"]) and len(rows) > 0, "missing slot color proof")

    def error(v):
        return type(v) in (int, float) and 0 <= v < 1e-5

    for i, row in enumerate(rows):
        count = row["uv_centroids"]
        require(type(row["slot"]) is int and row["slot"] == i and row["material_id"] == m["material_ids"][i]
                and row["backface_culled"] is True and error(row["max_linear_rgb_error"])
                and type(count) is int and count > 0 and type(row["chromatic"]) is int
                and 0 <= row["chromatic"] <= count, "wrong color proof")
        core = m["slots"][i].get("shader_sha256") == CORE_SHADER
        verify_raster_witness(row, count, core and "ao" not in row and "native_uv" not in row)
        require(("native_uv" in row) == (m.get("source_scope") == "prefab"), "prefab proof scope")
        if "native_uv" in row:
            if __package__:
                from .material_ready import verify_prefab_color
            else:
                from material_ready import verify_prefab_color
            verify_prefab_color(row, m["mesh"]["triangles"])
        require(("ao" in row) == ("ao" in m["slots"][i]), "missing or extra AO proof")
        if "ao" in row:
            branch = row["ao"]
            require(type(branch["uv1_centroids"]) is int and branch["samples_per_pixel"] == 16
                    and branch["uv1_centroids"] == count and branch["power"] == m["slots"][i]["ao_intensity"]
                    and branch["uv_sha256"] == m["slots"][i]["uv1_sha256"]
                    and 0 <= branch["minimum"] <= branch["maximum"] <= 1.0, "wrong AO control")
        require(("emission" in row) == ("emission" in m["slots"][i]), "missing or extra emission proof")
        if "emission" in row:
            branch = row["emission"]
            verify_raster_witness(branch, count, core and "ao" not in row and "native_uv" not in row)
            require(("tint" in branch) == (row["material_id"] == TINT_ID), "emission tint presence")
            if row["material_id"] == TINT_ID:
                require(branch["tint"] == TINT_COLOR, "wrong sampled emission tint")
            peak = branch["control_peak"]
            require(error(branch["max_linear_rgb_error"]) and type(peak) in (int, float)
                    and math.isfinite(peak) and peak > 1e-5 and type(branch["nonzero_centroids"]) is int
                    and 0 <= branch["nonzero_centroids"] <= count, "wrong emission control")
    require(report["uv_centroids"] == m["mesh"]["triangles"] == sum(r["uv_centroids"] for r in rows)
            and report["chromatic"] == sum(r["chromatic"] for r in rows)
            and report["max_linear_rgb_error"] == max(r["max_linear_rgb_error"] for r in rows),
            "inconsistent swatch totals")


def export_static(binary, blender, source, owner, renderer, output, *, slots=False):
    source = Path(source).resolve(strict=True)
    output = Path(output)
    require(source.is_dir() and output.name not in ("", ".", ".."), "invalid paths")
    output = output.parent.resolve(strict=True) / output.name
    require(not output.is_relative_to(source), "output inside source")
    if os.path.lexists(output):
        raise FileExistsError(output)
    require(all(re.fullmatch("[0-9a-f]{64}", key) for key in (owner, renderer)), "invalid ID")

    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".gdatb-static-") as temporary:
        packet = Path(temporary) / "packet"
        result = subprocess.run(
            [binary, "static-slots" if slots else "static-packet", source, owner, renderer, packet],
            stdout=subprocess.PIPE, check=True, timeout=1800,
        )
        native = json.loads(result.stdout)
        return export_packet(blender, packet, native, owner, renderer, output,
                             Path(temporary) / "result", slots=slots)


def export_packet(blender, packet, native, owner, renderer, output, final, *, slots=False,
                  sample_legacy=False, expected_ids=None):
    """Build and independently verify a native packet before no-replace publication."""
    final.mkdir()
    asset, receipt = final / "asset.blend", final / "receipt.json"
    manifest = packet / "manifest.json"
    expected = digest(manifest)
    require(native["status"] == "STATIC_INPUT" and native["runtime_verified"] is False
            and native["manifest_sha256"] == expected, "unconfirmed native packet")
    checked = check_packet(packet)
    doc = checked["manifest"]
    for key, value in (expected_ids or {}).items():
        require(doc.get(key) == value, f"unexpected planned {key}")
    require((doc.get("profile") == SLOT_PROFILE) == slots, "unexpected packet profile")
    ids = ("owner_id", "renderer_id", "mesh_id")
    ids += ("material_ids", "texture_ids") if slots else ("texture_id",)
    if doc["schema"] == CORE_SCHEMA:
        ids += ("emission_texture_id",)
    require(doc["owner_id"] == owner
            and doc["renderer_id"] == renderer
            and all(native[k] == doc[k] for k in ids), "native identity mismatch")

    adapter = Path(__file__).resolve().with_name("preview_static.py")
    cmd = [blender, "--background", "--factory-startup", "--disable-autoexec",
           "--threads", "1", "--python-exit-code", "91", "--python", adapter, "--"]
    for args in (["export", packet, asset], ["verify", packet, asset, receipt]):
        subprocess.run(cmd + args, stdout=sys.stderr, check=True, timeout=1800)
    require(not final.is_symlink() and set(final.iterdir()) == {asset, receipt}
            and receipt.is_file() and not receipt.is_symlink(), "expected only blend and receipt")
    proof = json.loads(receipt.read_bytes())
    require(proof["schema"] == "gdatb.static.receipt.v1"
            and proof["status"] == "STATIC_PREVIEW" and proof["ready"] is False
            and proof["runtime_verified"] is False and proof["material_views"] > 0
            and proof["checks"] == ["scripts_off_reopen", "fresh_object_append"]
            and all(proof[k] == doc[k] for k in (*ids, "game", "build"))
            and proof["manifest_sha256"] == expected == digest(manifest)
            and proof["sha256"] == digest(asset), "inconsistent Blender verification")
    check_shader_proof(checked, proof["material"])
    if slots or sample_legacy:
        sampler = adapter.with_name("verify_swatches.py")
        result = subprocess.run(cmd[:-2] + [sampler, "--", packet, asset],
                                stdout=subprocess.PIPE, check=True, timeout=1800)
        evidence = [line.partition(b" ")[2] for line in result.stdout.splitlines()
                    if line.startswith(b"CPU_SWATCH_PASS ")]
        require(len(evidence) == 1 and proof["sha256"] == digest(asset)
                and digest(manifest) == expected, "missing samples or changed preview")
        proof["swatch"] = json.loads(evidence[0])
        if slots:
            check_color_proof(checked, proof["swatch"], proof["sha256"])
        else:
            swatch = proof["swatch"]
            allowed = doc["schema"] == CORE_SCHEMA
            verify_raster_witness(swatch, doc["mesh"]["triangles"], allowed)
            if "emission" in swatch:
                verify_raster_witness(swatch["emission"], doc["mesh"]["triangles"], allowed)
            require(swatch["blend_sha256"] == proof["sha256"]
                    and swatch["uv_centroids"] == doc["mesh"]["triangles"] > 0
                    and 0 <= swatch["max_linear_rgb_error"] < 1e-5, "legacy color proof")
        receipt.write_text(json.dumps(proof, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    json.dumps(proof, allow_nan=False)
    publish(final, output)
    return proof


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", required=True, help="native game-direct-api executable")
    cli.add_argument("--blender", required=True, help="Blender executable")
    cli.add_argument("--slots", action="store_true", help="typed ordered slot packet with source samplers")
    cli.add_argument("source", metavar="SOURCE_ROOT")
    cli.add_argument("owner", metavar="OWNER_ID")
    cli.add_argument("renderer", metavar="RENDERER_ID")
    cli.add_argument("output", metavar="NEW_OUTPUT_DIR")
    args = cli.parse_args()
    try:
        print(json.dumps(export_static(**vars(args)), allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
