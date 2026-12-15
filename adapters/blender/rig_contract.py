"""Validation and scalar math for the native, single-pass Rig adapter (no bpy)."""

import hashlib
import math
import struct
from pathlib import Path

from game_direct_api import dots
from game_direct_api.dots import require

BUILD = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
PROFILES = {
    "ruby-springfield": "d438a2a04cc220cc01d145c44f81a844b9c2b1b732d800d7644ac7caecddb479",
    "genericman-a": "74085c4eb9744be73d62af8d8a3b7f47a7cd517973b30878f5c143389ef2f66a",
    "rusty": "450d43faac7da441585dd5685a2b5b07554a4407b6ba795e66be08e0eb40a01c",
    "worm": "c15fc8f45d987f3d859816bdb33223bc6688f70829849ef98361add60870c475",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def hierarchy(nodes):
    result = {}
    for node in nodes:
        key = node["id"]
        require(key and key not in result, "duplicate node")
        parent = node["parent_id"]
        require(parent in result if result else parent is None, "broken hierarchy")
        result[key] = node
    return result


def validate_skin(skin, joints, vertices):
    binds, pairs = skin["inverse_binds"], skin["vertex_records"]
    require(len(binds) == joints and len(pairs) == vertices, "skin dimensions")
    raw = b"".join(struct.pack("<4f", *r) for b in binds for r in b)
    require(
        len(raw) == 64 * joints and digest(raw) == skin["inverse_binds_sha256"],
        "inverse bind order",
    )
    added = hashlib.sha256()
    for weights, indices in pairs:
        require(
            len(weights) == len(indices) == 4
            and abs(sum(weights) - 1.0) < 1e-5
            and all(0 <= w <= 1 for w in weights)
            and all(type(i) is int and 0 <= i < joints for i in indices),
            "skin weight or index",
        )
        added.update(struct.pack("<4f4I", *weights, *indices))
    require(added.hexdigest() == skin["vertex_records_sha256"], "vertex influence order")


def palette_bins(uv, faces):
    require(uv and all(0 <= u < 1 and 0 <= v < 1 for u, v in uv), "palette UV domain")
    cells = [4 * math.floor(4 * u) + math.floor(4 * v) for u, v in uv]
    for face in faces:
        require(len({cells[i] for i in face}) == 1, "palette boundary crosses face")
    return cells


def curve_points(keys, fps, sign):
    """Power basis in seconds -> exact Bezier controls in Blender frame units."""
    require(keys and keys[0][0] == 0 and fps > 0, "nonzero first key")
    for i, (t, a, b, c, v) in enumerate(keys):
        point = (1 + t * fps, sign * v)
        left = right = point
        if i:
            prev, pa, pb, pc, pv = keys[i - 1]
            dt = t - prev
            end = ((pa * dt + pb) * dt + pc) * dt + pv
            require(dt > 0 and abs(end - v) < 1e-6, "discontinuous or reversed key")
            slope = (3 * pa * dt + 2 * pb) * dt + pc
            left = (point[0] - dt * fps / 3, sign * (v - dt * slope / 3))
        if i + 1 < len(keys):
            dt = keys[i + 1][0] - t
            right = (point[0] + dt * fps / 3, sign * (v + dt * c / 3))
        yield point, left, right


def tracks(clip):
    """A fully partitioned stream; constant lanes use a single source value."""
    require(clip["dense"]["curves"] == 0, "dense Blender interpolation not certified")
    channels = list(clip["streamed"])
    channels.extend({"keys": [[0.0, 0.0, 0.0, 0.0, x]]} for x in clip["constants"])
    n = len(channels) - clip["opaque_count"]
    cursor, seen = 0, set()
    for b in clip["bindings"]:
        k = b["attribute"]
        field, target, sign = {
            1: ("location", (0, 2, 1), (1, 1, 1)),
            2: ("rotation_quaternion", (1, 3, 2, 0), (-1, -1, -1, 1)),
            3: ("scale", (0, 2, 1), (1, 1, 1)),
        }[k]
        require(
            b["offset"] == cursor
            and len(target) == b["width"]
            and (b["node"], k) not in seen
            and cursor + len(target) <= n,
            "binding coverage",
        )
        seen.add((b["node"], k))
        for i, s in zip(target, sign, strict=True):
            yield b["node"], field, i, s, channels[cursor]["keys"]
            cursor += 1
    require(cursor == n, "unbound channel")


def check(row):
    dots.validate(row, BUILD)
    require(
        row["schema"] == "gdatb.rig.v1"
        and row["game_id"] == "wz2"
        and row["ready"] is False
        and row["runtime_verified"] is False
        and row["root_motion_replayed"] is False,
        "wrong scope",
    )
    clip = row["clip"]
    require(
        PROFILES.get(row["profile"]) == row["renderer_id"] == row["renderer"]["id"],
        "not a reviewed renderer",
    )
    nodes = hierarchy(row["nodes"])
    joints = row["joint_ids"]
    require(
        len(set(joints)) == len(joints)
        and set(joints) <= nodes.keys()
        and nodes[row["transform_id"]]["owner_id"] == row["owner_id"],
        "joint or owner mismatch",
    )
    require(
        clip["sample_rate"] == 30
        and clip["start"] == 0
        and clip["stop"] > 0
        and clip["loop_replayed"] is False
        and clip["opaque_count"] == (7 if row["profile"] == "worm" else 0),
        "unsupported clip",
    )
    positions = [i for i, k in enumerate(row["clip_ids"]) if k == clip["source"]["id"]]
    require(positions and positions == clip["controller_positions"], "clip not on controller")
    require(all(b["node"] in nodes for b in clip["bindings"]), "unknown transform")
    require(
        sum(s["skinned"] for s in row["surfaces"]) == 1
        and row["surfaces"][0]["renderer"] == row["renderer"]
        and row["surfaces"][0]["mesh"] == row["mesh"],
        "wrong skin",
    )
    validate_skin(row["skin"], len(joints), len(row["surfaces"][0]["positions"]))
    refs = [row[k] for k in ("root", "renderer", "mesh", "animator", "avatar")]
    refs.extend([row["controller"]["source"], clip["source"]])
    if row["controller"]["override"]:
        refs.append(row["controller"]["override"])
    for part in row["surfaces"]:
        refs.extend([part["renderer"], part["mesh"]])
        require(nodes[part["transform_id"]]["owner_id"] == part["owner_id"], "orphan part")
        require(part["material_id"] in row["materials"], "absent material")
    for mid, mat in row["materials"].items():
        require(mat["source"]["id"] == mid, "wrong material")
        refs.extend([mat["source"], mat["shader"]])
        if mat["palette"]:
            refs.extend([mat["palette"]["setter"], mat["palette"]["script"]])
    for tid, image in row["images"].items():
        require(
            tid == image["source"]["id"]
            and image["encoding"] == "png"
            and image["orientation"] == "identity"
            and digest(bytes.fromhex(image["png_hex"])) == image["output_sha256"],
            "wrong packed image",
        )
        refs.append(image["source"])
    for ref in refs:
        require(
            dots.asset_id(dict(ref, game_id="wz2", build_id=BUILD)) == ref["id"],
            "invalid serialized source identity",
        )
    return row


def read_packet(path, sha):
    path = Path(path)
    require(
        not path.is_symlink() and path.is_file() and path.stat().st_size <= 128 << 20,
        "expected bounded packet",
    )
    data = path.read_bytes()
    require(digest(data) == sha, "packet checksum mismatch")
    doc = dots.loads(data)
    rows = doc if isinstance(doc, list) else [doc]
    require(
        0 < len(rows) <= len(PROFILES) and len({r["profile"] for r in rows}) == len(rows),
        "duplicate or absent profile",
    )
    return [check(row) for row in rows]


def check_delta(fmt, maxima):
    """Strict independent byte bounds for the four reviewed color/mask maps."""
    require(fmt in (10, 25) and len(maxima) == 4, "unsupported image proof")
    # DXT1 RGB565 endpoint expansion/interpolation can round by one code.
    # A nonzero alpha difference is always a failure, including on data maps.
    require(max(maxima[:3]) <= int(fmt == 10) and maxima[3] == 0, "source pixel mismatch")


def check_packed_path(key, image, packed, append_source):
    """Blender's Append may expand the live path, never the packed basename."""
    portable = "//" + key + ".png"
    allowed = {portable}
    if append_source is not None:
        absolute = append_source.with_name(key + ".png")
        require(not absolute.exists() and not absolute.is_symlink(), "external texture present")
        allowed.add(str(absolute))
    require(image in allowed and packed == portable, "unexpected packed path")


def shader_edges(kind):
    """Reviewed proof graph: destination socket -> exact source node and output."""
    require(kind in {"wrapped", "awake", "worm", "core"}, "unknown rig shader")
    edges = {
        ("_MainTex", "Vector"): ("_MainTex UV", 0),
        ("Tint", 0): ("_MainTex", 0),
        ("Face culling", 0): ("Geometry", "Backfacing"),
        ("Face culling", 1): ("Prepared inputs", 0),
        ("Face culling", 2): ("Back faces", 0),
        ("Material", "Surface"): ("Face culling", 0),
    }
    if kind in {"worm", "core"}:
        edges["_EmissivieTexture", "Vector"] = ("_EmissivieTexture UV", 0)
        edges["Emission", 0] = ("_EmissivieTexture", 0)
        edges["Prepared inputs", "Emission Color"] = ("Emission", 0)
    if kind == "core":
        edges["Prepared inputs", "Base Color"] = ("Tint", 0)
        return edges
    signal = "Tint"
    if kind == "awake":
        edges["Local palette", 0] = ("Tint", 0)
        edges["Local palette", 1] = ("Palette (source UV2)", 0)
        signal = "Local palette"
    elif kind == "worm":
        edges["_BloodTexture", "Vector"] = ("_BloodTexture UV", 0)
        edges["Mask tint", 0] = ("_BloodTexture", 0)
        edges["Mask alpha", 0] = ("_BloodTexture", 1)
        edges["RGB coverage only", 0] = ("Mask alpha", 0)
        edges["RGB coverage only", 1] = ("Tint", 0)
        edges["RGB coverage only", 2] = ("Mask tint", 0)
        edges["Deferred source term", 0] = ("RGB coverage only", 0)
        edges["Deferred source term", 1] = ("Emission", 0)
        signal = "Deferred source term"
    for name in ("Wrap", "Offset", "Minimum", "Maximum"):
        edges[name, 0] = (signal, 0)
        signal = name
    edges["Prepared inputs", "Base Color"] = (signal, 0)
    return edges
