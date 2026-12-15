"""Rusty source-pinned rendered base-color contract (not Unity runtime)."""
import hashlib
import math
from pathlib import Path

PFX = "mognol/StreamingAssets/Standalone/Bundles/"
CITY = "CAB-6c8ca290717211f4e29460929bba8cb9"
BASE = "CAB-402b8a2afe05cda8cb99607455efc87b"
ENGINE = "CAB-7045c99615e466a3a6cd2ede34fcf05f"
ROOT_ID = "d08f3d31d1c9c0c7612bfcee"
SHADER_ID = "59dbd77f654aed5c8c222ac6"
SHADER_PID = "1389796213117933194"
SHADER_SHA = "4f36bb1446bfe49c86dbde5e8768ca7c6474dfba26353302ab93616cb89721ac"
SHADER = "Custom/Standalone/DiffuseShadowClamping"
MATERIALS = {
    "b8dc5b1f726626001d6e0318": dict(
        pid="8885349752935848732",
        raw="1f58e1c02791212bb5a0f8b6031fbceddde7979b1e9fb34858c8022b474d573d",
        tex="62413e2c8cb16d8b130e2da3", tex_pid="-2047153420212936802", format=25,
        texture_raw="cdacfab87f0f245423687b8f6cb04fe89a0791afe71dba18fface04432001195",
        source_payload="0d9719d1b7e1e41776e3494a688bd5cc1764d8af939e4114273686eba465ff39",
        decoded_png="a4e368757d00c848bada4a39d684c45878561f8a2d696572253a2fe808c1fac6",
        size=2048, scale=1.100000023841858, tint=[0.7843137383460999] * 3 + [0.0]),
    "9cc6b21458749a303a94693f": dict(
        pid="6713345880020016182",
        raw="5d5408606130e0bf0cf918ff9fd320b61551f347b3b13fae18f454233f6bd901",
        tex="086708ba0a8e750242b85f5c", tex_pid="3796775997050207575", format=10,
        texture_raw="a2260645a7a2a0f008c1452c38edc5eba61491d6490a8fd56362cf4680e5a5ec",
        source_payload="22f9e5aa9bb3300c458a35648862f30b256fb071e62c610fd6af55c6136e20cb",
        decoded_png="a8e86afa11b9a169385e1e6df70feea28aad31fd2a281ed33a8914fd919b5fcb",
        size=1024, scale=0.8999999761581421, tint=[0.8509804010391235] * 3 + [0.0]),
}
BODY, MASK_MAT = MATERIALS
# Original renderer ID (serialized path, mesh ID, sole source slot, visibility).
RENDERERS = {
    "34d8f2f436c7f02f56d76117": ("4288727846603495043", "a4597d17381994afcad9f63e", BODY, True),
    "d8a84a99921932525c64baf1": ("2444247883335449041", "c48821567f50fb35bc501c6f", BODY, False),
    "aaf57583b63913cef84d0166": ("8052934426957541951", "43aa680c302d912561da8145", MASK_MAT, True),
}


def require(ok, label):
    if not ok:
        raise ValueError("Rusty material proof: " + label)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _ref(row, file, member, pid, kind):
    return (row.get("file") == PFX + file and row.get("container_chain") == [member]
            and row.get("path_id") == str(pid) and row.get("class") == kind)


def _material_plan(material, evidence, images, dependencies, stage):
    e = evidence
    image_id = e["tex"] + "-packed"
    base = material["base"]
    require(material["shader"] == SHADER and material["shader_id"] == SHADER_ID
            and material["approximation"]["reviewed_forward_pass"] == "clamped-diffuse-v1"
            and material["approximation"]["base_texture_alpha"] == "not_sampled"
            and material["cull"] == "Back" and material.get("uv_map", "UV0") == "UV0",
            "reviewed DiffuseShadowClamping pass")
    require(base == {"image": image_id, "scale": [1, 1], "offset": [0, 0]}, "base-map identity")
    require(material["tint"] == e["tint"] and material["original"]["colors"]["_TintColorHack"] == e["tint"],
            "authored tint")
    require(material["diffuse_clamp"] == {"scale": e["scale"], "min": 0.1, "max": 3.0}
            and material["original"]["floats"]["_LambertWrapHack"] == e["scale"], "source clamp")
    require(not any(material.get(k) for k in ("opacity", "vertex_color", "layer", "emission",
                                              "normal", "metallic_map", "retained_textures")),
            "unreviewed extra channels")
    tex_deps = dependencies[e["tex"]]
    require(_ref(tex_deps, "base", BASE, e["tex_pid"], "Texture2D") and
            _ref(dependencies[SHADER_ID], "aldaengine", ENGINE, SHADER_PID, "Shader"),
            "typed source texture/shader")
    image = images[image_id]
    sampler = tex_deps["source_sampler"]
    require((image["size"], image["wrap"], image["filter"], image["color_space"], image["alpha_mode"])
            == ([e["size"], e["size"]], 0, 1, 1, "CHANNEL_PACKED")
            and sampler["mip_count"] == 1 and sampler["filter_mode"] == 1
            and sampler["wrap_u"] == sampler["wrap_v"] == 0, "atlas settings")
    require(image["stream_info"]["sha256"] == tex_deps["stream_info"]["sha256"]
            == e["source_payload"], "source compressed atlas digest")
    require(image["path"] == f"images/{e['tex']}.png", "exact atlas path")
    path = Path(stage) / image["path"]
    require(not path.parent.is_symlink() and not path.is_symlink() and path.is_file()
            and digest(path) == image["sha256"] == e["decoded_png"], "source-decoded PNG bytes")
    return {"id": image_id, "path": str(path), "packed_sha256": e["decoded_png"]}


def verify_plan(spec, geometry, stage):
    """Cross-check writer plans against independently decoded source face/UV rows."""
    require(spec["asset"]["id"] == ROOT_ID
            and _ref(spec["asset"]["source"], "basecityofsun", CITY, 1947668777166322497, "GameObject"),
            "exact root")
    require(geometry["schema"] == "gdatb.rusty.geometry-source.v1"
            and geometry["root"]["path_id"] == "1947668777166322497"
            and geometry["root"]["container"] == CITY
            and geometry["lod_group"]["path_id"] == "2078986898519338950",
            "source geometry lineage")
    rows = [r for n in spec["nodes"] for r in n["renderers"]]
    index = {r["id"]: r for r in rows}
    require("34d8f2f436c7f02f56d76117" in index, "missing exact LOD0")
    require(len(rows) == len(index) and set(index) <= set(RENDERERS), "unexpected renderer")
    require("aaf57583b63913cef84d0166" in index, "missing exact mask")
    source = {r["renderer"]["path_id"]: r for r in geometry["rows"]}
    result = {}
    for uid, r in index.items():
        pid, mesh_id, mat_id, visible = RENDERERS[uid]
        src = source[pid]
        require(r["mesh"] == mesh_id and r["materials"] == [mat_id], "ordered renderer material slot")
        require(r["enabled"] is visible and src["visible_lod0"] is visible, "LOD visibility")
        material = src["materials"]
        e = MATERIALS[mat_id]
        require(len(material) == 1 and material[0]["container"] == BASE
                and material[0]["path_id"] == e["pid"] and material[0]["payload_sha256"] == e["raw"]
                and _ref(spec["dependencies"][mat_id], "base", BASE, e["pid"], "Material"),
                "source Material PPtr")
        authored = src["g"]
        mesh = spec["meshes"][mesh_id]
        require(mesh["slots"] == authored["slots"] and all(s == 0 for s in mesh["slots"])
                and mesh["faces"] == authored["faces"], "source face-slot assignment")
        require(mesh["uvs"] == authored["uvs"] and len(mesh["uvs"]["UV0"]) == len(authored["vertices"]),
                "all authored UV sets")
        result[uid] = {"material": mat_id, "visible": visible, "source": src}
    require(set(spec["materials"]) == set(MATERIALS) and len(spec["images"]) == len(MATERIALS),
            "exact texture and material counts")
    material_rows = {mid: _material_plan(spec["materials"][mid], e, spec["images"],
                                          spec["dependencies"], stage)
                     for mid, e in MATERIALS.items()}
    return {"renderers": result, "materials": material_rows,
            "visible_faces": sum(len(r["source"]["g"]["faces"]) for r in result.values() if r["visible"])}


def color_of(srgb, evidence):
    """Encode the reviewed base RGB expression, not Unity lighting."""
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055)**2.4 for v in srgb]
    wrap, tint = evidence["scale"], evidence["tint"]
    require(all(map(math.isfinite, c)), "finite swatch RGB")
    return tuple(min(3., max(.1, x * t * wrap + (1 - wrap))) for x, t in zip(c, tint[:3], strict=True))
