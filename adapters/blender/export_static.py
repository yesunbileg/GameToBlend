"""One selected local renderer → scripts-off verified static Blender PREVIEW.

Only the final asset.blend and receipt.json are published. This orchestrator
does not decode Unity files itself and does not turn a preview into READY.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from .proof_static import CORE_SCHEMA, EMISSION_PROPERTY, check_packet, emission_strength
else:
    from proof_static import CORE_SCHEMA, EMISSION_PROPERTY, check_packet, emission_strength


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
    slot = packet["authored"]["slots"][0]
    shader = next(n for n in packet["selection"]["linked"] if n["id"] == slot["shader_id"])
    tint = next(c["rgba"] for c in slot["colors"] if c["property"] == "_StandaloneColor")
    doc = packet["manifest"]
    core = doc["schema"] == CORE_SCHEMA
    expected = {
        "material_id": slot["material_id"], "texture_id": doc["texture_id"],
        "shader_sha256": shader["sha256"], "property": "_MainTex",
        "mapping": "wzcorewar-forward-v1" if core else "wzdiffuse-v1",
        "tint_property": "_StandaloneColor", "tint": tint[:3] + [1.0], "cull": "Back",
    }
    require(("emission" in material) == core, "unexpected emission proof")
    if core:
        expected["emission"] = dict(
            texture_id=doc["emission_texture_id"], packed_sha256=doc["files"]["emission.png"],
            property=EMISSION_PROPERTY, color_space="sRGB", strength=emission_strength(slot))
    require(all(material.get(k) == v for k, v in expected.items()),
            "inconsistent shader proof")


def export_static(binary, blender, source, owner, renderer, output):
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
        final = Path(temporary) / "result"
        final.mkdir()
        asset, receipt = final / "asset.blend", final / "receipt.json"
        result = subprocess.run(
            [binary, "static-packet", source, owner, renderer, packet],
            stdout=subprocess.PIPE, check=True, timeout=1800,
        )
        native = json.loads(result.stdout)
        manifest = packet / "manifest.json"
        expected = digest(manifest)
        require(native["status"] == "STATIC_INPUT" and native["runtime_verified"] is False
                and native["manifest_sha256"] == expected, "unconfirmed native packet")
        checked = check_packet(packet)
        doc = checked["manifest"]
        ids = ("owner_id", "renderer_id", "mesh_id", "texture_id")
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
                and proof["material"]["packed_sha256"] == doc["files"]["texture.png"]
                and proof["sha256"] == digest(asset), "inconsistent Blender verification")
        check_shader_proof(checked, proof["material"])
        json.dumps(proof, allow_nan=False)
        publish(final, output)
        return proof


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", required=True, help="native game-direct-api executable")
    cli.add_argument("--blender", required=True, help="Blender executable")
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
