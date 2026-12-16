"""The v1 ordered-slot adapter.

Rows are checked against the *same* typed graph proof as single-map previews.
No name matching; no broadcasting, skipping, merging or guessing slots. Slot
projections are temporary views only. Their union must equal the entire graph.
"""
from pathlib import Path
import hashlib
import struct
import sys

if __package__:
    from . import proof_static as proof
else:
    import proof_static as proof
    # Blender -P adds this script's directory, not the repository package root.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from game_direct_api import dots

require = proof._require


def _project(graph, slots):
    """Project the ordered PPtr graph into exact one-slot closures.

    A renderer can refer to one material repeatedly. Consume each indexed edge
    once, and every shared dependency edge once globally. Nothing else may be
    hidden by the projection.
    """
    require(isinstance(slots, list) and 0 < len(slots) <= 32, "material slot budget")
    nodes = proof._unique([(n["id"], n) for n in graph["objects"]])
    linked = proof._unique([(n["id"], n) for n in graph["linked"]])
    common = {i for i, n in nodes.items() if n["class_id"] in (1, 4, 23, 33, 43, 64, 65)}
    renderer, = [n for n in nodes.values() if n["class_id"] == 23]
    pointers = renderer["metadata"]["materials"]
    require(len(pointers) == len(slots), "renderer slot count")
    edges = graph["links"]
    require(len(edges) <= 4096, "edge budget")
    used_nodes, used_edges = set(), set()
    for index, slot in enumerate(slots):
        require(type(slot["slot"]) is int and slot["slot"] == index, "out-of-order material")
        material = slot["material_id"]
        require(nodes[material]["class_id"] == 21, "material asset class")
        closure = common | {material} | {e["to"] for e in edges if e["from"] == material}
        view = []
        for k, link in enumerate(edges):
            if link["from"] == renderer["id"]:
                if link["relation"] != f"materials[{index}]":
                    continue
                require(link["to"] == material, "indexed material edge")
                link = dict(link, relation="materials[0]")
            elif link["from"] not in closure:
                continue
            require(link["to"] in closure, "dangling slot edge")
            used_edges.add(k)
            view.append(link)
        used_nodes.update(closure)
        one = dict(renderer, metadata=dict(renderer["metadata"], materials=[pointers[index]]))
        yield dict(graph, objects=[one if n is renderer else n for i, n in nodes.items() if i in closure],
                   links=view, linked=[a for i, a in linked.items() if i in closure])
    require(used_nodes == set(nodes) and set(linked) <= used_nodes and len(used_edges) == len(edges),
            "unclaimed graph dependency")


def _source(record):
    proof._digest(record["payload_sha256"])
    path = record["source"]
    require(path.startswith("mognol/") and not set(path.split("/")) & {"", ".", ".."}
            and not any(c in path for c in "\0:\\"), "source path")


def _descriptor(root, row, files):
    proof._digest(row["payload_sha256"])
    source = row["source"]
    require(source["game_id"] == row["game_id"] and source["build_id"] == row["build_id"]
            and dots.asset_id(source) == row["texture_id"], "wrong texture source key")
    require(row["file_mip_count"] == 1 and type(row["file_mip_count"]) is int
            and row["source_channels"] == ("RGB" if row["source_format"] == 3 else "RGBA"),
            "unverified file levels or color channels")
    require(row["schema"] == "gdatb.texture.v1" and row["sha256"] == files[row["file"]],
            "unbound texture file")
    # The opaque RGB admission path is intentionally narrower than the texture
    # archive. DDS/EXR can be preserved without certifying Blender decoding.
    require(row["encoding"] == "PNG" and row["orientation"] == "identity"
            and row["alpha"] == "STRAIGHT" and row["color_space"] in ("sRGB", "Non-Color"),
            "unverified encoding, orientation, alpha or color space")
    require(type(row["source_format"]) is int and row["source_format"] in (3, 4, 10, 12, 25),
            "expected native RGB texture")
    require(all(type(row[k]) is int for k in ("filter_mode", "wrap_u", "wrap_v"))
            and row["filter_mode"] in (1, 2) and row["wrap_u"] == row["wrap_v"] in (0, 1),
            "unsupported texture sampler")
    require(row.get("sampler", "clamp" if row["wrap_u"] else "repeat") ==
            ("clamp" if row["wrap_u"] else "repeat"), "conflicting sampler")
    require(0 < row["width"] * row["height"] <= 16_777_216, "texture pixel budget")
    data = proof._read(root, row["file"], row["sha256"])
    require(data[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and data[16:24] ==
            struct.pack(">II", row["width"], row["height"]) and data[24:26] == b"\x08\x06",
            "expected 8-bit RGBA PNG")
    return dict(row, format=row["source_format"], color_space=int(row["color_space"] == "sRGB"),
                sampler="clamp" if row["wrap_u"] else "repeat")


def _role(binding, prop, index, slot, m, graph, textures):
    expected = next(t["texture_id"] for t in slot["textures"] if t["property"] == prop)
    material = next(n for n in graph["objects"] if n["id"] == slot["material_id"])
    shader = next(n for n in graph["linked"] if n["id"] == slot["shader_id"])
    uv = next(t for t in material["metadata"]["textures"] if t["property"] == prop)
    texture = textures[expected]
    ao = prop == "_AO"
    target = "Ambient Occlusion" if ao else "Base Color" if prop == "_MainTex" else "Emission Color"
    require(binding["schema"] == "gdatb.material.v1" and binding["material_id"] == material["id"]
            and binding["renderer_id"] == m["renderer_id"] and binding["slot"] == index
            and binding["shader_sha256"] == shader["sha256"] and binding["property"] == prop
            and binding["texture_id"] == expected and binding["channel"] == ("R" if ao else "RGB")
            and binding["node"] == target
            and type(binding["uv_set"]) is int and binding["uv_set"] == int(ao) and binding["scale"] == uv["scale"] and binding["offset"] == uv["offset"]
            and binding["sampler"] == texture["sampler"], "source texture binding")
    return dict(texture, scale=uv["scale"], offset=uv["offset"])


def check_uv1(row, summary, mesh, manifest):
    """The secondary UV stream is indexed per source vertex, never inferred from UV0."""
    require(set(row) == {"schema", "game_id", "build_id", "member", "source_sha256", "mesh_id",
                         "payload_sha256", "layer", "vertices", "uv", "uv_sha256"}
            and row["schema"] == "gdatb.uv.v1"
            and row["game_id"] == manifest["game"] and row["build_id"] == manifest["build"]
            and row["source_sha256"] == mesh["source_sha256"] and row["member"] == mesh["member"]
            and row["mesh_id"] == mesh["id"] and row["payload_sha256"] == summary["payload_sha256"]
            and type(row["layer"]) is int and row["layer"] == 1
            and type(row["vertices"]) is int and row["vertices"] == summary["vertices"]
            and isinstance(row["uv"], list) and 0 < len(row["uv"]) == row["vertices"] <= 100_000,
            "UV1 metadata")
    coords = row["uv"]
    require(all(isinstance(uv, list) and len(uv) == 2
                and all(proof._number(c) and abs(c) <= 1.e6 for c in uv) for uv in coords), "UV1 values")
    digest = hashlib.sha256(b"".join(struct.pack("<ff", *uv) for uv in coords)).hexdigest()
    require(digest == row["uv_sha256"], "UV1 stream hash")
    return coords


def check_slots(root, raw):
    require(raw["profile"] == proof.SLOT_PROFILE and raw["runtime_verified"] is False
            and raw["game_id"] == "wz2" and 1 <= len(raw["textures"]) <= 64
            and 1 <= len(raw["materials"]) <= 64 and len(raw["files"]) <= 67,
            "static profile, offline scope or manifest budget")
    build = proof._digest(raw["build_id"])
    dots.validate(raw, build)
    files = {f["file"]: f["sha256"] for f in raw["files"]}
    require(len(files) == 3 + len(raw["textures"]) and set(files) ==
            {"mesh.obj", "selection.json", "authored.json", *(r["file"] for r in raw["textures"])},
            "texture alias or unexpected payload")
    require(sum((root / name).lstat().st_size for name in files) <= 256 << 20, "slot packet budget")
    require(dots.read_manifest(root, build) == raw, "manifest changed")
    for row in (*raw["materials"], *raw["textures"]):
        dots.validate(row, build)
        require(row["game_id"] == raw["game_id"], "cross-game slot")
    textures = proof._unique([(r["texture_id"], _descriptor(root, r, files)) for r in raw["textures"]])
    graph = proof._read(root, "selection.json", files["selection.json"])
    authored = proof._read(root, "authored.json", files["authored.json"])
    g = raw["mesh"]
    _source(g)
    require(all(proof._integer(g[k]) for k in ("vertices", "triangles", "submeshes"))
            and g["submeshes"] == len(authored["slots"]) and g["uv0"] is True and g["normals"] is True,
            "geometry or slot count")
    scope = dict(game=raw["game_id"], build=build, renderer_id=raw["renderer_id"],
                 owner_id=raw["owner_id"], mesh_id=raw["mesh_id"], files=files)
    if "source_scope" in raw:
        require(raw["source_scope"] == "prefab" and g["submeshes"] == 1, "unsupported prefab packet")
        scope["source_scope"] = "prefab"
    slots, seen = [], {}
    rows = iter(raw["materials"])
    for index, view in enumerate(_project(graph, authored["slots"])):
        slot = authored["slots"][index]
        shader = next(n for n in view["linked"] if n["id"] == slot["shader_id"])
        core = shader["sha256"] in (proof.CORE_SHADER, proof.NOFOG_SHADER, proof.AO_SHADER)
        m = dict(scope, schema=proof.CORE_SCHEMA if core else "gdatb.static.v1",
                 main_property="_MainTex", slot=index, shader_sha256=shader["sha256"])
        roles = [("texture", "_MainTex")]
        if core:
            roles.append(("emission", proof.EMISSION_PROPERTY))
        if shader["sha256"] == proof.AO_SHADER:
            roles.append(("ao", "_AO"))
            m["ao_intensity"] = next(f["value"] for f in slot["floats"] if f["property"] == "_AOIntensity")
        for role, prop in roles:
            info = _role(next(rows), prop, index, slot, m, view, textures)
            m[role] = info
            m[role + "_file"] = info["file"]
            m["texture_id" if role == "texture" else role + "_texture_id"] = info["texture_id"]
            seen[info["texture_id"]] = True
            if core:
                require(info["format"] == 25 and info["color_space"] == 1, "reviewed sRGB BC7")
        if core:
            for field in ("payload_sha256", "sha256"):
                require(m["texture"][field] != m["emission"][field], "duplicated emission")
        mesh = proof.validate_bindings(m, view, dict(authored, slots=[dict(slot, slot=0)]), typed=True)
        slots.append(m)
    require(next(rows, None) is None and list(seen) == list(textures), "unused or unordered texture")
    require(("uv1" in g) == any("ao" in slot for slot in slots), "UV1 scope")
    if "uv1" in g:
        check_uv1(g["uv1"], g, mesh, scope)
        for slot in slots:
            if "ao" in slot:
                slot["uv1_sha256"] = g["uv1"]["uv_sha256"]
    row = dict(name=mesh["name"], source=g["source"], source_sha256=mesh["source_sha256"],
               container=mesh["member"], path_id=mesh["path_id"],
               result=dict(g, file="mesh.obj", sha256=files["mesh.obj"]))
    normalized = dict(scope, schema=raw["schema"], profile=proof.SLOT_PROFILE, slots=slots, mesh=g,
                      material_ids=[s["material_id"] for s in authored["slots"]], texture_ids=list(seen))
    return dict(manifest=normalized, geometry=row, authored=authored, selection=graph)



def read_color_pair(directory):
    """Validate a renderer diagnostic pair, not a production sampler binding.

    A file SHA alone cannot prove that two encodings decode alike. They must
    agree in actual CPU sampling as well. Support the reviewed PNG and level-0
    DX10 BC1/3/7 SDR pair format only; HDR follows different tolerances.
    """
    root = Path(directory)
    require(root.is_dir() and not root.is_symlink(), "invalid pair directory")
    pair = proof._read(root, "pair.json")
    require(isinstance(pair, list) and len(pair) == 2, "expected PNG and DDS")
    png, dds = pair
    for row, encoding, orientation in ((png, "PNG", "identity"), (dds, "DDS", "flip_v")):
        dots.validate(row, png["build_id"])
        require(row["schema"] == "gdatb.texture.v1" and row["encoding"] == encoding
                and row["orientation"] == orientation and row["alpha"] == "STRAIGHT"
                and row["color_space"] in ("sRGB", "Non-Color") and row["source_channels"] == "RGBA"
                and row["file"] == row["texture_id"] + "." + encoding.lower()
                and row["width"] * row["height"] <= 16_777_216
                and type(row["file_mip_count"]) is int and row["file_mip_count"] == 1
                and type(row["source_format"]) is int and row["source_format"] in (10, 12, 25),
                "unreviewed SDR texture pair")
        require(dots.asset_id(row["source"]) == row["texture_id"]
                and row["game_id"] == row["source"]["game_id"]
                and row["build_id"] == row["source"]["build_id"], "wrong source key")
        proof._digest(row["payload_sha256"])
    for field in ("game_id", "build_id", "texture_id", "payload_sha256", "source", "width",
                  "height", "source_format", "color_space", "mip_count"):
        require(png[field] == dds[field], "different source: " + field)
    data = proof._read(root, png["file"], png["sha256"])
    w, h = png["width"], png["height"]
    require(data[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and data[16:24] == struct.pack(">II", w, h)
            and data[24:26] == b"\x08\x06", "expected 8-bit RGBA PNG")
    data = proof._read(root, dds["file"], dds["sha256"])
    fmt = {10: 71, 12: 77, 25: 98}[dds["source_format"]]
    blocks = ((w + 3)//4) * ((h + 3)//4)
    require(len(data) == 148 + blocks * (8 if fmt == 71 else 16)
            and data[:8] == b"DDS |\0\0\0" and data[12:20] == struct.pack("<II", h, w)
            and data[28:32] == b"\1\0\0\0" and data[76:80] == b" \0\0\0"
            and data[84:88] == b"DX10"
            and data[128:148] == struct.pack("<IIIII", fmt, 3, 0, 1, 0),
            "expected one 2D DDS level")
    return pair
