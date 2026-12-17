"""Source-only witness for two RoadCityOfSun WzTerrain material variants.

Always retain both packed texture roles, but never infer the blend function,
projection space, or dynamic behavior from the names of the material fields.
This diagnostic is independent of the bulk exporter and claims no Blender file.
"""
from pathlib import Path

from . import dots, library_gate as gate
from .dots import require

TEXTURE_CAB = "CAB-402b8a2afe05cda8cb99607455efc87b"
MAIN = -2047153420212936802
SHADER = ("CAB-7045c99615e466a3a6cd2ede34fcf05f", 556200801783403683,
          "3f4ee8d3fd00dde886696d39411806a87c8000b08e2fdefd78225b9f63798ce2")
MATERIALS = {
    "road": ("CAB-9b483d3e08b92688135cf2a4644eaf1c", -1802424126939251317, 1.0),
    "terrain": ("CAB-6c8ca290717211f4e29460929bba8cb9", -3077836715044112259, 100.0),
}
MATERIAL_OBJECTS = {
    "road": ("basegrindcity", 833015459970176850,
             "e0fa95fe5409608e9d0dc54c906323b8ce833d3124aa294b0ffeaf87fc382aad"),
    "terrain": ("basecityofsun", -7994230964161002286,
                 "f08df3090f4525a7ee8fef890886754445cd5ee7f85e130bfc4ff79cdb19b562"),
}


def roles(material, key, resolve):
    """Check exact authored texture roles and return their original tiling."""
    require(key in MATERIALS, "unsupported terrain material")
    _, second, factor = MATERIALS[key]
    require(resolve(material["m_Shader"]) == SHADER[:2], "wrong terrain shader")
    names = material["m_SavedProperties"]["m_TexEnvs"]
    unique = dict(names)
    require(len(unique) == len(names), "duplicate terrain property")
    refs = {k: resolve(v["m_Texture"]) for k,v in unique.items()}
    require({k:v for k,v in refs.items() if v[1]} ==
            {"_MainTex": (TEXTURE_CAB, MAIN), "_SecondTex": (TEXTURE_CAB, second)},
            "wrong terrain texture role or PPtr")
    result = []
    for name, scale in (("_MainTex", 1.0), ("_SecondTex", factor)):
        row = unique[name]
        tiling = [row["m_Scale"][axis] for axis in ("x", "y")]
        offset = [row["m_Offset"][axis] for axis in ("x", "y")]
        require(all(type(v) in (int, float) for v in (*tiling, *offset))
                and tiling == [scale, scale] and offset == [0., 0.], "changed terrain UV transform")
        result.append(dict(role=name, source=refs[name], scale=tiling, offset=offset))
    return result


def _path(bundle):
    return "mognol/StreamingAssets/Standalone/Bundles/" + bundle


def _asset(source, baseline, bundle, cab, path, cls, raw_sha):
    import UnityPy

    path_file = gate.confined(source, _path(bundle))
    size, digest = baseline[_path(bundle)]
    require(path_file.stat().st_size == size and gate.file_hash(path_file) == digest, "changed pinned bundle")
    env = UnityPy.load(str(path_file))
    files = [f for f in env.assets if f.name == cab]
    require(len(files) == 1, "missing or duplicate terrain CAB")
    f, = files
    reader = f.objects[path]
    require(reader.type.value == cls and gate.digest(reader.get_raw_data()) == raw_sha,
            "terrain raw object or class changed")
    return reader.parse_as_dict(), tuple(x.name for x in f.externals), digest


def _pointer(cab, externals, ptr):
    j, path = ptr["m_FileID"], ptr["m_PathID"]
    require(type(j) is int and 0 <= j <= len(externals) and type(path) is int,
            "invalid terrain pointer")
    return (externals[j-1] if j else cab), path


def inspect(source, sealed_batch):
    """Reinspect the three pinned bundles and the sealed verified texture census."""
    from .texture_v2 import validate_census

    source, batch = Path(source), Path(sealed_batch)
    baseline = gate.baseline()
    summary = gate.document(batch, "summary.json")
    require(summary["build_id"] == gate.BUILD and summary["verified_sources"] == 77
            and summary["runtime_verified"] is False, "foreign texture batch")
    census_sha = summary["recipe"]["texture_census_sha256"]
    census_path = gate.confined(batch, "texture-census.json")
    require(gate.file_hash(census_path) == gate.hex_id(census_sha), "changed terrain texture census")
    census = gate.document(batch, "texture-census.json")
    validate_census(census, complete=True)
    require(gate.file_hash(census_path) == census_sha, "texture census changed during read")
    textures = {q["texture_id"]:q for q in census["rows"]}
    shader, _, sha = _asset(source, baseline, "aldaengine", *SHADER[:2], 48, SHADER[2])
    require(shader["m_ParsedForm"]["m_Name"] == "Custom/Standalone/WzTerrain", "unexpected terrain shader")
    base_sha = baseline[_path("base")][1]
    result = {}
    for key, (bundle, mat_path, mat_sha) in MATERIAL_OBJECTS.items():
        cab = MATERIALS[key][0]
        mat, externals, source_sha = _asset(source, baseline, bundle, cab, mat_path, 21, mat_sha)
        slots = roles(mat, key, lambda ptr: _pointer(cab, externals, ptr))
        for slot in slots:
            texture, path = slot["source"]
            ident = dots.asset_id(dict(game_id=gate.GAME, build_id=gate.BUILD, member=texture,
                                       source_sha256=base_sha, path_id=str(path)))
            row = textures[ident]
            require(row["status"] == "DECODED", "terrain texture not independently decoded")
            slot.update(texture_id=ident, object_sha256=gate.hex_id(row["object_sha256"]),
                        encoded_sha256=gate.hex_id(row["descriptor"]["sha256"]))
        result[key] = dict(material_member=cab, material_path_id=str(mat_path),
                           material_sha256=mat_sha, source_sha256=source_sha,
                           source_keywords=mat["m_ShaderKeywords"], slots=slots,
                           source_colors=mat["m_SavedProperties"]["m_Colors"],
                           source_floats=mat["m_SavedProperties"]["m_Floats"])
    return dict(schema="gdatb.terrain_sources.v1", build_id=gate.BUILD,
                shader_member=SHADER[0], shader_path_id=str(SHADER[1]),
                shader_sha256=SHADER[2], shader_source_sha256=sha,
                texture_census_sha256=census_sha, variants=result,
                status="SOURCE_ONLY", ready=False, runtime_verified=False)
