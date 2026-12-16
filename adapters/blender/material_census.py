"""Inspect every material against exact native selections. No Blender or runtime.

Run: python3 -B -m adapters.blender.material_census PORT NEW_DIR [--placements FILE.jsonl.gz]
PORT is the local GDATB backend on 127.0.0.1. No external requests or fallback.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path

from game_direct_api import dots
from .proof_static import (
    AO_BASE, AO_GLOW, AO_RECIPES, AO_SHADER, CORE_MATERIAL, CORE_SHADER, EMISSION_PROPERTY, _CORE_KEYWORDS, _WZ_DIFFUSE,
    NOFOG_MATERIAL, NOFOG_SHADER, _NOFOG_KEYWORDS,
    TINT_MATERIAL, TINT_MAIN, TINT_COLOR, TINT_STRENGTH,
    _digest, _number, _pointer, _require, _stable_id, _unique,
)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def inspect_rule(shader_sha, material_sha, metadata, textures):
    """The same opaque, source-bound profiles as the single-object packet gate.

    This examines metadata, NOT the geometry, texture payloads or a rendered
    result. No selection by shader name, filenames or presence of stored colors.
    """
    tinted = shader_sha == CORE_SHADER and material_sha == TINT_MATERIAL
    nofog = shader_sha == NOFOG_SHADER
    ao = shader_sha == AO_SHADER
    if ao:
        if material_sha not in AO_RECIPES:
            return None, "unreviewed_ao_material"
        core = True
    elif nofog:
        if material_sha != NOFOG_MATERIAL:
            return None, "unreviewed_nofog_material"
        core = True
    elif shader_sha == CORE_SHADER:
        if material_sha != CORE_MATERIAL and not tinted:
            return None, "unreviewed_core_material"
        core = True
    elif shader_sha == _WZ_DIFFUSE:
        core = False
    else:
        return None, "unreviewed_shader_hash"
    if metadata["keywords"] != (_NOFOG_KEYWORDS if nofog else _CORE_KEYWORDS if core and not ao else ""):
        return None, "shader_keywords"
    if metadata["disabled_passes"] or metadata["render_queue"] != -1:
        return None, "pass_or_render_queue"
    tint = metadata["colors"].get("_StandaloneColor")
    if not isinstance(tint, list) or len(tint) != 4 or not all(_number(v) and 0 <= v <= 1 for v in tint):
        return None, "missing_or_invalid_standalone_tint"
    keys = {"_MainTex"}
    if core:
        keys.add(EMISSION_PROPERTY)
        strength = TINT_STRENGTH if tinted else 1.0 if ao else 6.0 if nofog else 1.7999999523162842
        if (metadata["colors"].get("_EmisColor") != (TINT_COLOR if tinted else [1, 1, 1, 1])
                or metadata["floats"].get("_EmissiveIntensity") != strength):
            return None, "unreviewed_emission"
    bound = {t["property"]: t["texture_id"] for t in textures if t["texture_id"] is not None}
    coords = {"_texcoord"}
    if ao:
        keys.add("_AO")
        coords.add("_texcoord2")
        power, texture = AO_RECIPES[material_sha]
        if (metadata["floats"].get("_AOIntensity") != power or
                bound != {"_MainTex": AO_BASE, EMISSION_PROPERTY: AO_GLOW, "_AO": texture}):
            return None, "unreviewed_ao_parameters"
    if set(bound) != keys or len(set(bound.values())) != len(keys):
        return None, "missing_extra_or_aliased_texture"
    lookup = {t["property"]: t for t in textures}
    if not coords <= lookup.keys() or any(
        lookup[k]["scale"] != [1, 1] or lookup[k]["offset"] != [0, 0] for k in keys | coords
    ):
        return None, "unreviewed_uv"
    if any(lookup[k]["type"] != "texture" or (core and (not ao or k == "_AO") and lookup[k]["file_id"] != 0) for k in keys):
        return None, "unreviewed_texture_source"
    if ao:
        return "wzcorewar-ao-v1", "metadata_only"
    if tinted:
        if bound != {"_MainTex": TINT_MAIN, EMISSION_PROPERTY: AO_GLOW}:
            return None, "unsupported_tinted_map"
        return "wzcorewar-tint-v2", "metadata_only"
    if nofog:
        return "wzcorewar-nofog-v1", "metadata_only"
    return ("wzcorewar-forward-v1" if core else "wzdiffuse-v1"), "metadata_only"


def classify(status, selection):
    """Validate a native material selection; keep every property, even unbound."""
    root = selection["root"]
    _require(root["type"] == "material" and selection["evidence"] == "SERIALIZED_REFERENCES"
             and selection["truncated"] is False and not selection["unresolved"], "material graph")
    nodes = _unique([(n["id"], n) for n in selection["objects"]])
    assets = _unique([(a["id"], a) for a in [root, *selection["linked"]]])
    _require(nodes.keys() == assets.keys() and nodes[root["id"]]["class_id"] == 21,
             "material graph membership")
    for ident, a in assets.items():
        _require(a["media_id"] is None and _stable_id(status, a) == ident == _stable_id(status, nodes[ident])
                 and _digest(a["sha256"]), "material graph identity")
    edges = _unique([(e["relation"], e["to"]) for e in selection["links"]])
    _require(all(e["from"] == root["id"] for e in selection["links"])
             and set(edges.values()) == set(nodes) - {root["id"]}, "material dependency set")
    origin = nodes[root["id"]]
    metadata = origin["metadata"]

    def resolve(relation, ptr, classes):
        target = edges.pop(relation, None)
        _require(target is None or nodes[target]["class_id"] in classes, "material link class")
        _pointer(ptr, origin, nodes.get(target))
        return assets.get(target)

    shader = resolve("shader", metadata["shader"], {48})
    _require(shader and shader["type"] in ("shader", "builtin_shader"), "missing shader")
    textures = []
    for index, t in enumerate(metadata["textures"]):
        ptr = t["texture"]
        ref = resolve(f"textures[{index}].texture", ptr, {28, 89})
        _require(all(isinstance(t[k], list) and len(t[k]) == 2 and all(map(_number, t[k]))
                     for k in ("scale", "offset")), "material UV transform")
        textures.append(dict(index=index, property=t["property"], scale=t["scale"], offset=t["offset"],
                             file_id=ptr["file_id"], path_id=ptr["path_id"],
                             type=ref["type"] if ref else None,
                             texture_id=ref["id"] if ref else None, sha256=ref["sha256"] if ref else None))
    _require(not edges and len({t["property"] for t in textures}) == len(textures),
             "unexpected edge or duplicate texture property")
    recipe, reason = inspect_rule(shader["sha256"], root["sha256"], metadata, textures)
    variant = {k: metadata[k] for k in ("keywords", "disabled_passes", "render_queue", "tags",
                                        "lightmap_flags", "instancing", "double_sided_gi", "colors", "floats")}
    variant.update(shader_sha256=shader["sha256"], textures=textures)
    return dict(schema="gdatb.material.census.v1", game_id=status["game"], build_id=status["build"],
                material_id=root["id"], material_sha256=root["sha256"], shader_id=shader["id"],
                shader_label=shader["name"], shader_kind=shader["type"], **variant,
                variant_sha256=hashlib.sha256(encode(variant)).hexdigest(),
                status="CANDIDATE" if recipe else "HOLD", reason=reason, recipe=recipe,
                runtime_verified=False)


def slot_index(status, placements, known):
    """Count ordered renderer references, including repeated material IDs."""
    counts, seen = defaultdict(Counter), set()
    refs = unresolved = 0
    for item in placements:
        _require(item["schema"] == "gdatb.scene.v1" and item["game_id"] == status["game"]
                 and item["build_id"] == status["build"], "scene scope")
        owner, renderer = _digest(item["owner_id"]), _digest(item["renderer_id"])
        _require((owner, renderer) not in seen, "duplicate renderer")
        seen.add((owner, renderer))
        _require(isinstance(item["material_ids"], list), "ordered materials")
        for slot, identity in enumerate(item["material_ids"]):
            refs += 1
            if identity is None:
                unresolved += 1
            else:
                _require(identity in known, "material absent from source catalog")
                counts[identity][slot] += 1
    return counts, dict(renderers=len(seen), references=refs, unresolved=unresolved,
                        distinct_materials=len(counts))


def collect(status, selections, placements=None):
    rows = _unique([(s["root"]["id"], classify(status, s)) for s in selections])
    _require(len(rows) == status["counts"]["material"], "material census incomplete")
    summary = dict(schema="gdatb.material.summary.v1", game_id=status["game"], build_id=status["build"],
                   materials=len(rows), shader_assets=status["counts"]["shader"],
                   shader_hashes_referenced=len({r["shader_sha256"] for r in rows.values()}),
                   variants=len({r["variant_sha256"] for r in rows.values()}),
                   recipes=Counter(r["recipe"] for r in rows.values() if r["recipe"]),
                   reasons=Counter(r["reason"] for r in rows.values()), runtime_verified=False,
                   slots=None, ready=0)
    if placements is not None:
        counts, summary["slots"] = slot_index(status, placements, rows.keys())
        _require(summary["slots"]["renderers"] == status["instances"], "placement census incomplete")
        for ident, row in rows.items():
            row["slot_counts"] = dict(sorted(counts[ident].items()))
    return summary, [rows[k] for k in sorted(rows)]


def _pages(get, status, kind):
    total = status["counts"][kind]
    for offset in range(0, total, 200):
        page = get(f"/v1/assets?type={kind}&limit=200&offset={offset}")
        _require(page["offset"] == offset and page["total"] == total
                 and len(page["items"]) == min(200, total - offset), "catalog page")
        yield from page["items"]


def read_catalog(get, status):
    for material in _pages(get, status, "material"):
        s = get("/v1/assets/" + _digest(material["id"]))
        _require(s["root"] == material, "changed material")
        yield s


def read_shaders(get, status):
    seen = set()
    for shader in _pages(get, status, "shader"):
        identity = _stable_id(status, shader)
        _require(shader["type"] == "shader" and shader["id"] == identity and identity not in seen,
                 "duplicate or mismatched shader")
        _digest(shader["sha256"])
        seen.add(identity)
        yield shader


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--placements", type=Path)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("invalid loopback port")

    def get(path):
        client = HTTPConnection("127.0.0.1", args.port, timeout=30)
        try:
            client.request("GET", path)
            response = client.getresponse()
            _require(response.status == 200, "native catalog read failed")
            raw = response.read((16 << 20) + 1)
            _require(len(raw) <= 16 << 20, "oversized catalog response")
            return dots.loads(raw)
        finally:
            client.close()

    status = get("/v1/status")
    if args.placements:
        with gzip.open(args.placements, "rb") as stream:
            summary, rows = collect(status, read_catalog(get, status), (dots.loads(s) for s in stream))
    else:
        summary, rows = collect(status, read_catalog(get, status))
    shaders = sorted(read_shaders(get, status), key=lambda r: r["id"])
    _require(get("/v1/status") == status, "catalog changed during run")
    args.output.mkdir(exist_ok=False)
    shader_data = b"".join(encode(row) + b"\n" for row in shaders)
    summary["shader_sha256"] = hashlib.sha256(shader_data).hexdigest()
    with (args.output / "shaders.jsonl").open("xb") as out:
        out.write(shader_data)
    with (args.output / "materials.jsonl").open("xb") as out:
        for row in rows:
            out.write(encode(row) + b"\n")
    with (args.output / "materials.jsonl").open("rb") as fd:
        summary["materials_sha256"] = hashlib.file_digest(fd, "sha256").hexdigest()
    with (args.output / "summary.json").open("xb") as out:
        out.write(encode(summary) + b"\n")
    print(encode(summary).decode())


if __name__ == "__main__":
    main()
