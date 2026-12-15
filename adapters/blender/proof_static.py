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
CORE_SCHEMA = "gdatb.static.emission.v1"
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


def _graph(m, s, *, allow_emission=False):
    """Only checks information present in the serialized scene selection."""
    _require(m["game"] == "wz2" and _digest(m["build"]), "scope")
    _require(s["evidence"] == "SERIALIZED_REFERENCES" and s["truncated"] is False
             and s["unresolved"] == [] and s["root"]["type"] == "instance", "incomplete selection")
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
    core = allow_emission and shader_sha == CORE_SHADER and assets[material["id"]]["sha256"] == CORE_MATERIAL
    if core:
        textures = [n for n in nodes.values() if n["class_id"] == 28]
        _require(len(textures) == 2, "expected two distinct texture assets")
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
             and mat["keywords"] == (_CORE_KEYWORDS if core else "")
             and mat["render_queue"] == -1 and mat["disabled_passes"] == []
             and "_StandaloneColor" in mat["colors"], "unsupported shader variant or missing tint")
    tint = mat["colors"]["_StandaloneColor"]
    _require(isinstance(tint, list) and len(tint) == 4
             and all(_number(c) and 0 <= c <= 1 for c in tint), "invalid _StandaloneColor")
    roles = {"_MainTex"}
    if core:
        roles.add(EMISSION_PROPERTY)
        # A direct RGB link is exact only for the reviewed unit emission tint.
        _require(mat["colors"]["_EmisColor"] == [1, 1, 1, 1]
                 and mat["floats"]["_EmissiveIntensity"] == 1.7999999523162842,
                 "unreviewed emission parameters")
    _require((roles | {"_texcoord"}) <= names.keys()
             and all(assets[t["id"]]["type"] == "texture" for t in textures), "texture slots")
    bound = {}
    for index, prop in enumerate(mat["textures"]):
        name = prop["property"]
        if name in roles or name == "_texcoord":
            _require(prop["scale"] == [1, 1] and prop["offset"] == [0, 0]
                     and all(map(_number, [*prop["scale"], *prop["offset"]])),
                     "unsupported texture transform")
        if name not in roles:
            _pointer(prop["texture"], material, None)
            continue
        ptr = prop["texture"]
        targets = [t for t in textures if t["path_id"] == ptr["path_id"]]
        _require(len(targets) == 1 and (not core or ptr["file_id"] == 0), "texture pointer")
        edge(material, f"textures[{index}].texture", targets[0], ptr)
        bound[name] = targets[0]["id"]
    _require(len(set(bound.values())) == len(roles), "aliased texture slots")
    actual = Counter((e["from"], e["relation"], e["to"]) for e in s["links"])
    _require(actual == expected, "serialized reference graph")
    ids = dict(owner_id=owner["id"], renderer_id=renderer["id"],
               mesh_id=mesh["id"], texture_id=bound["_MainTex"])
    if core:
        ids["emission_texture_id"] = bound[EMISSION_PROPERTY]
    return ids, assets[mesh["id"]], material, shader


def candidate_ids(status, selection):
    """Pre-filter only: geometry, pixel payloads and Blender remain unverified."""
    return _graph(status, selection, allow_emission=True)[0]


def emission_strength(slot):
    return next(f["value"] for f in slot["floats"] if f["property"] == "_EmissiveIntensity")


def validate_bindings(m, s, a):
    core = m["schema"] == CORE_SCHEMA
    _require((core or m["schema"] == "gdatb.static.v1") and m["main_property"] == "_MainTex", "scope")
    ids, mesh, material, shader = _graph(m, s, allow_emission=core)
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
    _require(_table(slot["textures"], "texture_id") == expected, "authored texture bindings")
    return mesh


def _table_by_relation(entries):
    return _unique([(v["relation"], v) for v in entries])


def _packet(directory):
    root = Path(directory)
    _require(not root.is_symlink() and root.is_dir(), "packet directory")
    m = _read(root, "manifest.json")
    files = m["files"]
    core = m["schema"] == CORE_SCHEMA
    _require(set(files) == (_FILES | {"emission.png"} if core else _FILES), "manifest file set")
    for digest in files.values():
        _digest(digest)
    s = _read(root, "selection.json", files["selection.json"])
    a = _read(root, "authored.json", files["authored.json"])
    mesh = validate_bindings(m, s, a)
    images = {"texture.png": m["texture"]}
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
            RecursionError, struct.error) as cause:
        raise ValueError("incomplete or malformed static packet") from cause
