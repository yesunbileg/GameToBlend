"""Check a trusted native packet for internal consistency *before* Blender.

This does not authenticate arbitrary downloaded packets. The GDATB Rust backend
opens and hashes the original sources and resolves external PPtrs. Here we check
the emitted identities, typed graph, slot data and exact sidecar bytes again.
Successful validation does not imply shader, placement or runtime parity.
"""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import struct

# Serialized identities of the two-map material independently checked in
# examples/scene_pilot. Other shaders and material variants stay out of scope.
CORE_SHADER = "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a"
CORE_MATERIAL = "f963d05d9a240204b6af50234fffb15111f291fa88dd3a9ec327008169658473"
# A strictly opt-in Core profile with a separate, non-unit emissive tint.
TINT_MATERIAL = "6c644215e4393f3e1196d274b1770e49ddd6ab1ec949675922a9a089c9c86390"
TINT_ID = "500ec7dbfdada8f10420d4fb018b8d3a56f66c3a9692490352dae94b30dc5b17"
TINT_MAIN = "878d9b7c31f2130357cae9c4232e1f611dead23aebec9050270d0ff6ac970653"
TINT_COLOR = [1., 0.7556890249252319, 0.20392155647277832, 1.]
TINT_STRENGTH = 1.2000000476837158

# Exact root, renderer and dependency closure in the pinned non-scene build.
# See examples/material_pilot/prefab_keywords.py for the compiled evidence.
PREFAB_BUILD = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
PREFAB_IDS = {
    "owner_id": "3d291e28bde3ba6db449e989603d5aba37a35b5bbcfdfa0f0673e4399898cd3e",
    "renderer_id": "ffae5b568446843f52744b9f3bb3e400136ec1040a056a8ca64e0f5b7413ce24",
    "mesh_id": "7bc29967fad3c4b1251509471bdca2da3c4fe45076dbc4e101c7f399b62bcfaa",
    "material_id": "fb4dd766b7702a9fe25f27cd1568d29aae763ccf1fc16cd49a21d031741ee868",
    "shader_id": "2934d1a6e711463f73e0f41c124525c927da0ddbfe23cd72e527f4a825981a1d",
    "texture_id": "4e3d698b26ae23b0c4b7b25cf0f2eb3994f89de573d939a8990e00fe435d4ce5"
}
PREFAB_MATERIAL = "df7035d8e5049f27007f374b7ff495a736aba4b7cc818a6c710b2aa72a152855"
PREFAB_TEXTURE = "b314435a9b2a270421934c1de848d92e77192b8d95972a630a6553a752cd5275"
PREFAB_MESH = "9bfb215df95ee9c89171e4291e4356b57a756a6159647aabec69b08989abf805"
PREFAB_PAYLOAD = "b212133712d3389d668a894afd9572de2adf72012d2f0f6314f56921bc505b6d"
PREFAB_PNG = "b404d07b0054c7f1f1ed9eacec956d7510ec0996c2422c17a07ed77b33264c6b"
CORE_SCHEMA = "gdatb.static.emission.v1"
SLOT_PROFILE = "gdatb.static.slots.v1"
NOFOG_SHADER = "5abfbecfcbb3071f1418e77bca5133a4283a3cbc8b1863be1eddf278e59d0482"
NOFOG_MATERIAL = "c22d10c4aaecff8ae66cad8837d8568cb6298bc1c49c30679c247975630e69f1"
AO_SHADER = "6d92cac9f8b3fa9f858957353e10d3b364b9b6db166c49a9e3bb1d927bdcac89"
AO_BASE = "8768005333b66c73a654b1e9d02b3dc663c6bf4557e04bb674cb9634ea325830"
AO_GLOW = "680b67cadb10d7378b680f98a3bf2962536fe1b74e1320e644183bccf28e6bf2"
# Serialized material digest -> reviewed AO exponent and exact texture ID.
AO_RECIPES = {
    "b788008bb8bd2d759be005bc773fcdaf0763453976a5bf6418389f9f9cfec6bb": [
        1.0,
        "dd360377204070eae0fdca3a3a84bb44976dc8869d1dff41f0d645d874a72a02"
    ],
    "2f2eeb5271b950f144e27af6b0104bbd2eef27813cd969d099c6bb4235b91267": [
        1.0,
        "b4214c6e5651ba30c6f452566057029a1afc240ede14acd2a9a674debe48db4d"
    ],
    "7cdfddb44e96b72243f0fb2e0af23098476f143b4c1b33c35f7ee14b187250bc": [
        1.149999976158142,
        "eece45c96db52a1351b50354eed495b3ac7dd920b396121d1631dc307250d49e"
    ],
    "83bf372a27b1deeadcf78eb61c7d91ec30775c38dd477eb09c2ca3e7f0e49e06": [
        1.149999976158142,
        "e78f12208be5a53a0bc8ef727454f99c2b6afc1b77285dfa325a4c280ecf8b47"
    ],
    "ceeac95e8941ec070184af5028a47176d9b3354dc0af8b7d278e3f63805f515a": [
        1.0,
        "9165092ebacb0a06ea24435ad9f397ed811fc59c3720e33b6c60e7664cb770d7"
    ]
}
_NOFOG_KEYWORDS = ("_DISSOLVEINVERT_OFF _DISSOLVE_OFF _EMISSION _FOG_OFF _RIM_OFF "
                   "_SPECULAR_OFF _TRIPLANARFROMTOP_OFF _VIEWPORTRIM_OFF")
EMISSION_PROPERTY = "_EmissivieTexture"
_CORE_KEYWORDS = ("_DISSOLVEINVERT_OFF _DISSOLVE_OFF _EMISSION _FOG _RIM_OFF "
                  "_SPECULAR_OFF _TRIPLANARFROMTOP_OFF _VIEWPORT_RIM")
_WZ_DIFFUSE = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"
_FILES = {"selection.json", "authored.json", "mesh.obj", "texture.png"}


def _require(ok, what):
    if not ok:
        raise ValueError("static packet: " + what)


def _digest(s):
    _require(isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s), "invalid digest")
    return s


def _integer(n):
    return type(n) is int and n > 0


def _number(n):
    return type(n) in (int, float) and math.isfinite(n)


def _path_id(s):
    _require(isinstance(s, str) and re.fullmatch(r"-?[1-9][0-9]{0,18}", s)
             and -(1 << 63) <= int(s) < (1 << 63), "expected a signed path ID")
    return int(s)


def _unique(pairs):
    d = dict(pairs)
    _require(len(d) == len(pairs), "duplicate JSON key")
    return d


def parse_json(data):
    """Decode native metadata without discarding duplicate fields."""
    return json.loads(data.decode("utf8"), object_pairs_hook=_unique)


def _read(root, name, digest=None):
    path = root / name
    cap = (8 if name.endswith(".json") else 256) << 20
    _require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= cap,
             f"missing or invalid {name}")
    with path.open("rb") as stream:
        data = stream.read(cap + 1)
    _require(0 < len(data) <= cap, f"file size changed for {name}")
    if digest is not None:
        _require(hashlib.sha256(data).hexdigest() == digest, f"{name} digest mismatch")
    if name.endswith(".json"):
        return parse_json(data)
    return data


def _stable_id(m, n):
    # Exact gda_cli::backend::asset_id(&AssetKey, None). Never hash a
    # floating-point ID, display name, or an index into this run's file table.
    member = n["member"]
    _require(isinstance(member, str) and member and "\0" not in member, "serialized member")
    key = dict(game_id=m["game"], build_id=m["build"], source_sha256=_digest(n["source_sha256"]),
               serialized_file=member, path_id=_path_id(n["path_id"]))
    raw = json.dumps([key, None], ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _pointer(p, origin, target):
    file_id = p["file_id"]
    _require(type(file_id) is int and 0 <= file_id < 2**31, "file ID")
    if target is None:
        _require(file_id == 0 and p["path_id"] == "0", "expected null pointer")
    else:
        _require(p["path_id"] == target["path_id"], "reference target")
        if not file_id:
            _require(all(origin[k] == target[k] for k in ("source_sha256", "member")),
                     "local reference crosses a member")


def _table(entries, value):
    return _unique([(row["property"], row[value]) for row in entries])


def _properties(mat, slot):
    for name, field in (("colors", "rgba"), ("floats", "value")):
        expected = mat[name]
        actual = _table(slot[name], field)
        _require(isinstance(expected, dict) and expected == actual, f"material {name}")
        for table in (actual, expected):
            for value in table.values():
                if name == "colors":
                    _require(len(value) == 4 and all(map(_number, value)), "color components")
                else:
                    _require(_number(value), "float property")


def _graph(m, s, *, allow_emission=False, typed=False):
    """Only checks information present in the serialized scene selection."""
    _require(m["game"] == "wz2" and _digest(m["build"]), "scope")
    prefab = m.get("source_scope") == "prefab"
    _require(prefab or "source_scope" not in m, "unknown source scope")
    _require(s["evidence"] == "SERIALIZED_REFERENCES" and s["truncated"] is False
             and s["unresolved"] == [] and s["root"]["type"] == ("prefab" if prefab else "instance"),
             "incomplete selection")
    nodes = _unique([(n["id"], n) for n in s["objects"]])
    for i, n in nodes.items():
        _require(i == _stable_id(m, n) and _integer(n["class_id"]), "node identity")
    assets = _unique([(v["id"], v) for v in [s["root"], *s["linked"]]])
    for i, v in assets.items():
        _require(i in nodes and i == _stable_id(m, v) and _digest(v["sha256"])
                 and _integer(v["size"]) and v["media_id"] is None, "asset identity")

    def one(cls):
        matches = [n for n in nodes.values() if n["class_id"] == cls]
        _require(len(matches) == 1, f"expected one class {cls}")
        return matches[0]

    owner, transform, filt, renderer, mesh, material, shader = map(one, (1, 4, 33, 23, 43, 21, 48))
    _require(s["root"]["id"] == owner["id"], "owner identity")
    _require(assets[mesh["id"]]["type"] == "mesh" and assets[material["id"]]["type"] == "material"
             and assets[shader["id"]]["type"] == "shader", "typed assets")
    shader_sha = assets[shader["id"]]["sha256"]
    material_sha = assets[material["id"]]["sha256"]
    nofog = typed and shader_sha == NOFOG_SHADER and material_sha == NOFOG_MATERIAL
    ao = typed and shader_sha == AO_SHADER and material_sha in AO_RECIPES
    tinted = (typed and shader_sha == CORE_SHADER and material_sha == TINT_MATERIAL
              and material["id"] == TINT_ID)
    core = allow_emission and (ao or nofog or tinted or (
        shader_sha == CORE_SHADER and material_sha == CORE_MATERIAL))
    if prefab or material_sha == PREFAB_MATERIAL:
        if __package__:
            from . import prefab_root
        else:
            import prefab_root
        prefab_root.source(s)
        _require(prefab and not core and m["build"] == PREFAB_BUILD and shader_sha == _WZ_DIFFUSE
                 and material_sha == PREFAB_MATERIAL and assets[mesh["id"]]["sha256"] == PREFAB_MESH
                 and transform["initial_hierarchy"]["parents"] == []
                 and len(nodes) == 8 and len(owner["metadata"]["refs"]) == 3,
                 "unreviewed prefab source or hierarchy")
    if core:
        textures = [n for n in nodes.values() if n["class_id"] == 28]
        _require(len(textures) == (3 if ao else 2), "expected distinct texture assets")
    else:
        textures = [one(28)]
    _require(set(assets) == {v["id"] for v in (owner, mesh, *textures, material, shader)},
             "unexpected linked asset")
    _require(all(n["class_id"] in (1, 4, 21, 23, 28, 33, 43, 48, 64, 65)
                 for n in nodes.values()), "unsupported component")
    _require(owner["metadata"]["active_self"] is True and
             transform["initial_hierarchy"]["active_in_hierarchy"] is True, "inactive placement")

    # Compare the complete typed edge multiset. Do not infer associations
    # from an unrelated object with a similar name, path ID or material.
    expected = Counter()

    def edge(src, rel, dst, ptr):
        _pointer(ptr, src, dst)
        expected[src["id"], rel, dst["id"]] += 1

    components = [n for n in nodes.values() if n["class_id"] in (4, 33, 23, 64, 65)]
    refs = owner["metadata"]["refs"]
    _require(len(refs) == len(components), "component count")
    for comp in components:
        ptrs = [p for p in refs if p["relation"] == "m_Component" and p["path_id"] == comp["path_id"]]
        _require(len(ptrs) == 1 and ptrs[0]["file_id"] == 0, "component owner")
        edge(owner, "m_Component", comp, ptrs[0])
    edge(transform, "game_object", owner, transform["metadata"]["game_object"])
    refs = _table_by_relation(filt["metadata"]["refs"])
    _pointer(refs["m_GameObject"], filt, owner)
    edge(filt, "m_Mesh", mesh, refs["m_Mesh"])
    r = renderer["metadata"]
    _pointer(r["game_object"], renderer, owner)
    _require(r["flags"][0] == 1 and r["static_batch_fields"] == [0, 0], "disabled or batched")
    for k in ("static_batch_root", "additional_vertex_streams"):
        _pointer(r[k], renderer, None)
    _require(len(r["materials"]) == 1, "material slot count")
    edge(renderer, "materials[0]", material, r["materials"][0])

    mat = material["metadata"]
    edge(material, "shader", shader, mat["shader"])
    names = _table(mat["textures"], "texture")
    _require((core or shader_sha == _WZ_DIFFUSE)
             and mat["keywords"] == (_NOFOG_KEYWORDS if nofog else _CORE_KEYWORDS if prefab or core and not ao else "")
             and mat["render_queue"] == -1 and mat["disabled_passes"] == []
             and "_StandaloneColor" in mat["colors"], "unsupported shader variant or missing tint")
    tint = mat["colors"]["_StandaloneColor"]
    _require(isinstance(tint, list) and len(tint) == 4
             and all(_number(c) and 0 <= c <= 1 for c in tint), "invalid _StandaloneColor")
    roles = {"_MainTex"}
    if core:
        roles.add(EMISSION_PROPERTY)
        strength = TINT_STRENGTH if tinted else 1.0 if ao else 6.0 if nofog else 1.7999999523162842
        _require(mat["colors"]["_EmisColor"] == (TINT_COLOR if tinted else [1, 1, 1, 1])
                 and mat["floats"]["_EmissiveIntensity"] == strength,
                 "unreviewed emission parameters")
    coords = {"_texcoord"}
    if ao:
        roles.add("_AO")
        coords.add("_texcoord2")
        _require(mat["floats"]["_AOIntensity"] == AO_RECIPES[material_sha][0], "AO exponent")
    _require((roles | coords) <= names.keys()
             and all(assets[t["id"]]["type"] == "texture" for t in textures), "texture slots")
    bound = {}
    for index, prop in enumerate(mat["textures"]):
        name = prop["property"]
        if name in roles or name in coords:
            _require((typed and name in roles or (prop["scale"] == [1, 1] and prop["offset"] == [0, 0]))
                     and all(isinstance(prop[k], list) and len(prop[k]) == 2 and all(map(_number, prop[k]))
                             for k in ("scale", "offset")),
                     "unsupported texture transform")
        if name not in roles:
            _pointer(prop["texture"], material, None)
            continue
        ptr = prop["texture"]
        targets = [t for t in textures if t["path_id"] == ptr["path_id"]]
        _require(len(targets) == 1 and (not core or ptr["file_id"] == 0 or ao and name != "_AO"), "texture pointer")
        edge(material, f"textures[{index}].texture", targets[0], ptr)
        bound[name] = targets[0]["id"]
    _require(len(set(bound.values())) == len(roles), "aliased texture slots")
    if tinted:
        _require(bound == {"_MainTex": TINT_MAIN, EMISSION_PROPERTY: AO_GLOW}, "Core tinted map identity")
    if prefab:
        pins = dict(owner_id=owner["id"], renderer_id=renderer["id"], mesh_id=mesh["id"],
                    material_id=material["id"], shader_id=shader["id"], texture_id=bound["_MainTex"])
        _require(pins == PREFAB_IDS and assets[pins["texture_id"]]["sha256"] == PREFAB_TEXTURE
                 and names["_MainTex"]["file_id"] == 0 and mat["floats"]["_EmissiveIntensity"] == 0.
                 and tint == [0.6274510025978088] * 3 + [1.], "wrong prefab dependency or inputs")
    if ao:
        _require(bound == {"_MainTex": AO_BASE, EMISSION_PROPERTY: AO_GLOW,
                           "_AO": AO_RECIPES[material_sha][1]}, "AO texture identity")
    actual = Counter((e["from"], e["relation"], e["to"]) for e in s["links"])
    _require(actual == expected, "serialized reference graph")
    ids = dict(owner_id=owner["id"], renderer_id=renderer["id"],
               mesh_id=mesh["id"], texture_id=bound["_MainTex"])
    if core:
        ids["emission_texture_id"] = bound[EMISSION_PROPERTY]
    if ao:
        ids["ao_texture_id"] = bound["_AO"]
    return ids, assets[mesh["id"]], material, shader


def candidate_ids(status, selection):
    """Pre-filter only: geometry, pixel payloads and Blender remain unverified."""
    return _graph(status, selection, allow_emission=True)[0]


def emission_strength(slot):
    return next(f["value"] for f in slot["floats"] if f["property"] == "_EmissiveIntensity")


def validate_bindings(m, s, a, *, typed=False):
    core = m["schema"] == CORE_SCHEMA
    _require((core or m["schema"] == "gdatb.static.v1") and m["main_property"] == "_MainTex", "scope")
    ids, mesh, material, shader = _graph(m, s, allow_emission=core, typed=typed)
    _require(("emission_texture_id" in ids) == core and ("emission_texture_id" in m) == core
             and ("emission" in m) == core, "emission schema mismatch")
    _require(all(m[k] == v for k, v in ids.items()), "manifest identity")
    _require(all(a[k] == m[k] for k in ("game", "build", "renderer_id"))
             and len(a["slots"]) == 1, "authored scope")
    slot = a["slots"][0]
    _require(type(slot["slot"]) is int and slot["slot"] == 0
             and slot["material_id"] == material["id"] and slot["shader_id"] == shader["id"],
             "authored material or shader")
    mat = material["metadata"]
    _properties(mat, slot)
    expected = {row["property"]: "unbound" for row in mat["textures"]}
    expected["_MainTex"] = m["texture_id"]
    if core:
        expected[EMISSION_PROPERTY] = m["emission_texture_id"]
    if "ao_texture_id" in ids:
        expected["_AO"] = ids["ao_texture_id"]
    _require(_table(slot["textures"], "texture_id") == expected, "authored texture bindings")
    return mesh


def _table_by_relation(entries):
    return _unique([(v["relation"], v) for v in entries])


def _packet(directory):
    root = Path(directory)
    _require(not root.is_symlink() and root.is_dir(), "packet directory")
    m = _read(root, "manifest.json")
    if m["schema"] == "gdatb.manifest.v1":
        if __package__:
            from .slot_packet import check_slots
        else:
            from slot_packet import check_slots
        return check_slots(root, m)
    files = m["files"]
    core = m["schema"] == CORE_SCHEMA
    _require(set(files) == (_FILES | {"emission.png"} if core else _FILES), "manifest file set")
    for digest in files.values():
        _digest(digest)
    s = _read(root, "selection.json", files["selection.json"])
    a = _read(root, "authored.json", files["authored.json"])
    mesh = validate_bindings(m, s, a)
    images = {"texture.png": m["texture"]}
    if m.get("source_scope") == "prefab":
        _require(files["texture.png"] == PREFAB_PNG and m["texture"]["payload_sha256"] == PREFAB_PAYLOAD,
                 "wrong prefab source pixels")
    if core:
        images["emission.png"] = m["emission"]
        _require(m["emission"]["payload_sha256"] != m["texture"]["payload_sha256"]
                 and files["emission.png"] != files["texture.png"], "duplicate emission payload")
    for block in (m["mesh"], *images.values()):
        _digest(block["payload_sha256"])
        source = block["source"]
        _require(source.startswith("mognol/") and not set(source.split("/")) & {"", ".", ".."}
                 and not any(c in source for c in "\0:\\"), "source path")
    g = m["mesh"]
    _require(_integer(g["vertices"]) and _integer(g["triangles"]) and _integer(g["submeshes"])
             and g["submeshes"] == 1 and g["uv0"] is True and g["normals"] is True, "geometry")
    _read(root, "mesh.obj", files["mesh.obj"])
    for filename, t in images.items():
        if core:
            _require(t["format"] == 25 and t["color_space"] == 1, "expected sRGB BC7")
        _require(type(t["format"]) is int and t["format"] in (3, 4, 10, 12, 25)
                 and type(t["color_space"]) is int and t["color_space"] in (0, 1), "unsupported RGB texture")
        header = _read(root, filename, files[filename])[:24]
        _require(_integer(t["width"]) and _integer(t["height"])
                 and header[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
                 and header[16:] == struct.pack(">II", t["width"], t["height"]), "texture dimensions")
    row = dict(name=mesh["name"], source=g["source"], source_sha256=mesh["source_sha256"],
               container=mesh["member"], path_id=mesh["path_id"],
               result=dict(g, file="mesh.obj", sha256=files["mesh.obj"]))
    return dict(manifest=m, geometry=row, authored=a, selection=s)


def check_packet(directory):
    """Return validated metadata for the downstream geometry and color checks."""
    try:
        return _packet(directory)
    except (KeyError, IndexError, TypeError, AttributeError, OSError, OverflowError,
            RecursionError, StopIteration, struct.error) as cause:
        raise ValueError("incomplete or malformed static packet") from cause
