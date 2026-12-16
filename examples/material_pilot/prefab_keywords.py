"""Optional offline check of the isolated WzDiffuse keyword exception.

This checks the exact compiled table, not the meaning of these tokens in
another shader or a future build. No shader bytes leave memory.
"""
from hashlib import sha256
import json
import struct

SHADER = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"
CORE = "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def inspect(shader, saved_keywords):
    from UnityPy.export.ShaderConverter import ShaderSubProgram
    from UnityPy.helpers import CompressionHelper
    from UnityPy.streams import EndianBinaryReader

    parsed = shader.m_ParsedForm
    saved = saved_keywords.split()
    require(len(saved) == len(set(saved)) == 8 and shader.platforms == [4]
            and len(parsed.m_SubShaders) == 1 and not parsed.m_Dependencies
            and shader.offsets == [[0]], "unknown prefab shader layout")
    raw = CompressionHelper.decompress_lz4(bytes(shader.compressedBlob)[:shader.compressedLengths[0][0]],
                                           shader.decompressedLengths[0][0])
    declared, = struct.unpack_from("<I", raw)
    require(declared == 202, "unknown compiled program count")
    seen, names = set(), set(parsed.m_KeywordNames or [])
    records, variants = [], {}
    for p in parsed.m_SubShaders[0].m_Passes:
        mode = dict(p.m_State.m_Tags.tags)["LIGHTMODE"]
        require(mode not in variants, "duplicate pass")
        lookup = {index: name for name, index in p.m_NameIndices}
        names.update(lookup.values())
        variants[mode] = []
        for stage in ("progVertex", "progFragment", "progGeometry", "progHull", "progDomain", "progRayTracing"):
            subs = getattr(getattr(p, stage, None), "m_SubPrograms", None) or []
            if not subs:
                continue
            require(stage in ("progVertex", "progFragment"), "unexpected program stage")
            variants[mode].append(len(subs))
            for sub in subs:
                index = sub.m_BlobIndex
                require(0 <= index < declared and index not in seen, "missing or duplicate program")
                seen.add(index)
                pos, size, segment = struct.unpack_from("<III", raw, 4 + index * 12)
                require(segment == 0 and 4 + declared * 12 <= pos < pos + size <= len(raw), "invalid program")
                buffer = raw[pos:pos + size]
                data = ShaderSubProgram(EndianBinaryReader(buffer, endian="<"))
                tokens = set(data.m_Keywords or []) | set(data.m_LocalKeywords or [])
                for field in ("m_GlobalKeywordIndices", "m_LocalKeywordIndices", "m_KeywordIndices"):
                    tokens.update(lookup[k] for k in getattr(sub, field, None) or [])
                names.update(tokens)
                records.append([mode, stage, index, sorted(tokens), sha256(buffer).hexdigest()])
    require(len(seen) == declared and len(variants) == 6 and not names.intersection(saved),
            "unreviewed effective keyword or pass")
    digest = sha256(json.dumps(records, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    return dict(platform=4, total=declared, passes=variants, directory_sha256=digest,
                saved_keywords=saved, effective_saved_keywords=[])


def _program(data, section):
    from UnityPy.export.ShaderConverter import ShaderSubProgram
    from UnityPy.streams import EndianBinaryReader

    index = section.m_BlobIndex
    start, size, segment = struct.unpack_from("<III", data, 4 + 12 * index)
    require(segment == 0 and 0 < start < start + size <= len(data), "wrong shader segment")
    body = ShaderSubProgram(EndianBinaryReader(data[start:start + size], endian="<")).m_ProgramCode
    blob = body[body.index(b"DXBC"):]
    length = struct.unpack_from("<I", blob, 24)[0]
    require(32 <= length <= len(blob), "invalid shader program length")
    return sha256(blob[:length]).hexdigest()


def programs(shader, *, core, ao=False):
    """Check the reviewed opaque responses and resource positions."""
    from UnityPy.helpers import CompressionHelper

    at = shader.offsets[0][0]
    count = shader.compressedLengths[0][0]
    raw = CompressionHelper.decompress_lz4(bytes(shader.compressedBlob)[at:at + count],
                                           shader.decompressedLengths[0][0])
    programs = {}
    for p in shader.m_ParsedForm.m_SubShaders[0].m_Passes:
        state = p.m_State
        mode = dict(state.m_Tags.tags).get("LIGHTMODE")
        if mode not in ("FORWARDBASE", "DEFERRED"):
            continue
        require(mode not in programs and state.culling.val == 2 and state.zWrite.val == 1
                and state.alphaToMask.val == 0 and state.rtBlend0.srcBlend.val == 1
                and state.rtBlend0.destBlend.val == 0, "wrong opaque pass state")
        ps = p.progFragment.m_SubPrograms[0]
        vs = p.progVertex.m_SubPrograms[0]
        names = {n: label for label, n in p.m_NameIndices}

        def vectors(section):
            return {names[param.m_NameIndex]: param.m_Index for cb in section.m_ConstantBuffers
                    if names[cb.m_NameIndex] == "$Globals" for param in cb.m_VectorParams}

        tex = {names[t.m_NameIndex]: t.m_Index for t in ps.m_TextureParams}
        fields = vectors(ps)
        require(tex["_MainTex"] == 0 and fields["_StandaloneColor"] == 64
                and fields["_MainTex_ST"] == 80, "base variable layout changed")
        if ao:
            require(tex["_AO"] == 1 and tex["_EmissivieTexture"] == 2
                    and fields["_AO_ST"] == 96 and fields["_AOIntensity"] == 112
                    and fields["_EmissivieTexture_ST"] == 128 and fields["_EmisColor"] == 144
                    and fields["_EmissiveIntensity"] == 160
                    and vectors(vs)["_texcoord_ST"] == 176 and vectors(vs)["_texcoord2_ST"] == 192,
                    "AO resource or UV layout changed")
        elif core:
            require(tex["_EmissivieTexture"] == 1 and fields["_EmissivieTexture_ST"] == 96
                    and fields["_EmisColor"] == 112 and fields["_EmissiveIntensity"] == 128
                    and vectors(vs)["_texcoord_ST"] == 144,
                    "Core emission variable layout changed")
        else:
            require(vectors(vs)["_texcoord_ST"] == 96, "diffuse UV variable layout changed")
        programs[mode] = dict(fragment_sha256=_program(raw, ps), vertex_sha256=_program(raw, vs))
    require(set(programs) == {"FORWARDBASE", "DEFERRED"}, "missing shader program")
    return programs


def audit(source):
    """Reproduce the exact reviewed resources and reject a real variant keyword."""
    import UnityPy
    from adapters.blender import material_ready as gate

    source = source.resolve(strict=True)
    path = source / "mognol/StreamingAssets/Standalone/Bundles/aldaengine"
    require(path == path.resolve(strict=True) and path.is_file(), "untrusted source path")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == "d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2",
            "wrong shader bundle")
    env = UnityPy.load(raw)
    result = {}
    for key, pid in ((SHADER, -2073647712445656134), (CORE, -8123546032519442327),
                     (gate.static.NOFOG_SHADER, 4743593192616584458), (gate.static.AO_SHADER, 2667501761807375052)):
        obj, = [o for o in env.objects if o.class_id == 48 and o.path_id == pid]
        require(sha256(obj.get_raw_data()).hexdigest() == key, "wrong raw shader")
        shader = obj.read()
        record = dict(programs=programs(shader, core=key != SHADER, ao=key == gate.static.AO_SHADER),
                      path_id=str(pid))
        if key == SHADER:
            require(record["programs"] == gate.PROGRAMS, "wrong diffuse programs")
            tokens = gate.static._CORE_KEYWORDS
            record["keywords"] = inspect(shader, tokens)
            require(record["keywords"] == gate.PREFAB_KEYWORDS, "wrong keyword directory")
            try:
                inspect(shader, tokens.replace("_EMISSION", "FOG_LINEAR"))
            except ValueError as exc:
                require("unreviewed effective keyword" in str(exc), "keyword control inconclusive")
            else:
                raise ValueError("accepted a live compiled keyword")
        result[key] = record
    base, nofog = result[CORE]["programs"], result[gate.static.NOFOG_SHADER]["programs"]
    require(base["DEFERRED"] == nofog["DEFERRED"] and base["FORWARDBASE"] != nofog["FORWARDBASE"],
            "unexpected Core/NoFog resource relationship")
    return result


if __name__ == "__main__":
    from pathlib import Path
    import sys

    root, = sys.argv[1:]
    print(json.dumps(audit(Path(root)), sort_keys=True, allow_nan=False))
