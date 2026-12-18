"""Validation and scalar math for the native, single-pass Rig adapter (no bpy)."""

import hashlib
import math
import struct
from pathlib import Path

from game_direct_api import dots
from game_direct_api.dots import require

BUILD = "938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
AUTHORED_MORPH_RENDERER = "b672991733a1559d577d7fec4f6b2c49c68257dc09d8ef7955dc849f6c5a82e7"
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


def collection_label(row):
    """Display an authored label and stable disambiguator. Never join by label."""
    if row["profile"] in PROFILES:
        return row["profile"] + " | Local Action"
    name = row["nodes"][0]["name"].encode()[:40].decode(errors="ignore").strip()
    return (name or "Actor") + " | " + row["renderer_id"][:12]


def standalone_origin(profile, scene, root):
    """Exact user-reversible split for standalone actors taken from maps.

    Source local TRS remains on the root. A separate negative Delta Location
    cancels its constant map translation only for the new isolated collections.
    Scene builders retain the source parent chain, without a split.
    """
    if not scene or profile in PROFILES:
        return [0.0, 0.0, 0.0]
    x, y, z = root["position"]
    return [x, z, y]


def active_controls(points, index, count):
    """Blender separates coincident outward handle times on update; check all
    values and every operative time at native editable float32 precision."""
    (x, y), (lx, ly), (rx, ry) = points
    values = (x, y, lx if index else x, ly, rx if index + 1 < count else x, ry)
    return struct.unpack("<6f", struct.pack("<6f", *values))


def validate_clock(clip):
    rate, stop = clip["sample_rate"], clip["stop"]
    require(
        type(rate) in (float, int)
        and type(stop) in (float, int)
        and 0 < rate <= 240
        and clip["start"] == 0
        and 0 < stop * rate <= 100_000,
        "unsupported local clock",
    )
    times = [i / (rate * 2) for i in range(math.floor(stop * rate * 2) + 1)]
    if times[-1] != stop:
        times.append(stop)
    require(times == clip["times"], "missing half-frame or source endpoint")


def morph_defaults(row):
    """One authored linear segment from neutral to the sole frame for each shape."""
    channels, frames = (row["morphs"][k] for k in ("channels", "frames"))
    weights = row["shape_weights"]
    require(
        all(type(w) in (float, int) and math.isfinite(w) and w >= 0 for w in weights)
        and (not weights or len(weights) == len(channels) or (not channels and not any(weights))),
        "mismatched source morph defaults",
    )
    defaults = []
    for index, channel in enumerate(channels):
        weight = weights[index] if weights else 0.0
        full = frames[channel["frame"]]["weight"]
        require(
            type(full) in (float, int) and math.isfinite(full) and 0 < full and weight <= full,
            "shape default outside authored single frame",
        )
        defaults.append(weight / full)
    return tuple(defaults)


def source_default_normals(row, part):
    """Saved offline shading uses the source default eye pose, not neutral normals."""
    defaults = morph_defaults(row) if part["skinned"] else ()
    normals = part["normals"]
    if not any(defaults):
        return normals
    output = [list(v) for v in normals]
    affected = set()
    shapes = row["morphs"]
    for channel, value in zip(shapes["channels"], defaults, strict=True):
        if not value:
            continue
        frame = shapes["frames"][channel["frame"]]
        start = frame["first"]
        for vertex, _, delta, _ in shapes["deltas"][start : start + frame["count"]]:
            output[vertex] = [x + y * value for x, y in zip(output[vertex], delta, strict=True)]
            affected.add(vertex)
    for i in affected:
        length = math.hypot(*output[i])
        require(length > 0 and math.isfinite(length), "undefined authored default normal")
        output[i] = [v / length for v in output[i]]
    return output


def take_set(row):
    return [row["clip"], *row.get("additional_clips", [])]


def playback_end_frame(row):
    """Smallest whole Blender frame containing every authored take endpoint.

    Keep the authored per-take range/FPS on each Action and strip. Only the
    standalone scene's integer editing window is widened.
    """
    return math.ceil(max(1 + clip["stop"] * clip["sample_rate"] for clip in take_set(row)))


def sparse_defaults(row, clip):
    """Original TRS where another take animates an otherwise static property.

    Muting an NLA track can leave its last evaluated value on an object.
    Carry the exact serialized rest value separately, never as an invented
    constant curve, key or action. Properties absent from *all* takes stay
    untouched so normal user edits are not lost.
    """

    def channels(c):
        return {(b["node"], b["attribute"]) for b in c["bindings"]}

    union = set().union(*(channels(c) for c in take_set(row)))
    nodes = {d["id"]: d for d in row["nodes"]}
    result = {}
    for key, attr in sorted(union - channels(clip)):
        item = nodes[key]
        if attr == 2:
            x, y, z, w = item["rotation"]
            field, values = "rotation_quaternion", [w, -x, -z, -y]
        else:
            source, field = {1: ("position", "location"), 3: ("scale", "scale")}[attr]
            x, y, z = item[source]
            values = [x, z, y]
        result.setdefault(key, {})[field] = values
    return result


def select_take(objects, source_clip):
    """Switch a collection's NLA tracks only after proving all target slots."""
    objects = list(objects)
    tracks, selected = [], []
    for obj in objects:
        if not obj.animation_data:
            continue
        for track in obj.animation_data.nla_tracks:
            require(len(track.strips) == 1, "unexpected NLA track")
            strip = track.strips[0]
            require(strip.action and strip.action.get("source_clip"), "unknown NLA source")
            active = strip.action["source_clip"] == source_clip
            if active:
                selected.append(strip)
            tracks.append((track, active))
    require(selected, "take not present in this collection")
    action = selected[0].action
    require(
        all(s.action == action for s in selected)
        and len(selected) == len(action.slots)
        and {s.action_slot.handle for s in selected} == {slot.handle for slot in action.slots},
        "incomplete or ambiguous Action slots",
    )
    defaults = dots.loads(action.get("source_unkeyed_trs", "{}"))
    require(isinstance(defaults, dict), "invalid sparse defaults")
    updates = []
    sizes = {"location": 3, "rotation_quaternion": 4, "scale": 3}
    for key, fields in defaults.items():
        targets = [o for o in objects if o.get("source_id") == key]
        require(
            len(targets) == 1 and isinstance(fields, dict) and fields,
            "missing or duplicate source target",
        )
        for field, values in fields.items():
            require(
                field in sizes
                and isinstance(values, list)
                and len(values) == sizes[field]
                and all(type(v) in (float, int) and math.isfinite(v) for v in values),
                "invalid static source property",
            )
            updates.append((targets[0], field, values))
    for track, active in tracks:
        track.mute = not active
    for target, field, values in updates:
        setattr(target, field, values)
    return action


def validate_take_set(row):
    """Every distinct effective clip once, with every original occurrence."""
    seen = set()
    table = row["clip_ids"]
    pairs = [(c["source"]["id"], c["controller_positions"]) for c in take_set(row)]
    for held in row["held_clips"]:
        require(held["reason"], "missing reason")
        pairs.append((held["clip_id"], held["positions"]))
    for key, positions in pairs:
        require(
            key not in seen
            and positions
            and all(type(i) is int for i in positions)
            and positions == [i for i, v in enumerate(table) if v == key],
            "incorrect controller position",
        )
        seen.add(key)
    require(seen == set(table), "missing effective controller entry")


def scalar_samples(clip):
    """Native cubic coefficients in seconds. Last key is held, not extrapolated."""
    n = clip["opaque_count"]
    constants = clip["constants"]
    require(n == 0 or (n == 7 and constants[-7:] == [0] * 6 + [1]), "nonidentity Animator tail")
    constants = constants[: len(constants) - n]
    lanes = [s["keys"] for s in clip["streamed"]]
    cursors = [0] * len(lanes)
    for t in clip["times"]:
        result = []
        for i, lane in enumerate(lanes):
            k = cursors[i]
            while k + 1 < len(lane) and lane[k + 1][0] <= t:
                k += 1
            cursors[i] = k
            start, a, b, c, v = lane[k]
            d = t - start if k + 1 < len(lane) else 0.0
            result.append(((a * d + b) * d + c) * d + v)
        result.extend(constants)
        yield result


def validate_motion(row, nodes, clip):
    import zlib

    validate_clock(clip)
    require(
        clip["sample_rate"] == row["clip"]["sample_rate"]
        and clip["loop_replayed"] is False
        and clip["opaque_count"] in (0, 7)
        and clip["source"]["class_id"] == 74
        and clip["dense"]["curves"] == 0,
        "unsupported local take",
    )
    base = nodes[row["animator_transform_id"]]["path"] + "/"
    relative = {}
    for node in nodes.values():
        if node["path"].startswith(base):
            crc = zlib.crc32(node["path"][len(base) :].encode())
            relative.setdefault(crc, []).append(node["id"])
    require(
        all(b["crc32"] and relative.get(b["crc32"]) == [b["node"]] for b in clip["bindings"])
        and set(row["joint_ids"]) <= {b["node"] for b in clip["bindings"]},
        "unresolved or ambiguous clip binding",
    )
    require(len(list(tracks(clip))) > 0, "missing tracks")
    if clip["samples"]:
        require(len(clip["samples"]) == len(clip["times"]), "missing native sample")
    if clip["opaque_count"]:
        require(clip["constants"][-7:] == [0] * 6 + [1], "nonidentity Animator constants")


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
    legacy = row["profile"] in PROFILES
    require(
        row["renderer_id"] == row["renderer"]["id"]
        and row["renderer"]["class_id"] == 137
        and (
            PROFILES[row["profile"]] == row["renderer_id"]
            if legacy
            else (
                "additional_clips" in row
                and row["renderer_id"] not in PROFILES.values()
                and row["profile"] == "actor-" + row["renderer_id"][:24]
                and row["animator_transform_id"] == row["placement_root"]["id"]
                and row["animator_owner_id"] == row["root"]["id"]
            )
        ),
        "invalid renderer or actor scope",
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
        (clip["sample_rate"] == 30 if legacy else clip["sample_rate"] % 1 == 0)
        and clip["start"] == 0
        and clip["stop"] > 0
        and clip["loop_replayed"] is False
        and (not legacy or clip["opaque_count"] == (7 if row["profile"] == "worm" else 0)),
        "unsupported clip",
    )
    for take in take_set(row):
        validate_motion(row, nodes, take)
    if "additional_clips" in row:
        validate_take_set(row)
        require(
            row["placement_root"]["id"] == row["nodes"][0]["id"]
            and row["root"]["id"] == row["nodes"][0]["owner_id"]
            and row["renderer_owner"]["id"] == row["owner_id"],
            "wrong placement or renderer owner",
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
    defaults = morph_defaults(row)
    require(
        any(defaults) == (row["renderer_id"] == AUTHORED_MORPH_RENDERER),
        "unreviewed or missing non-neutral morph default",
    )
    refs = [row[k] for k in ("root", "renderer", "mesh", "animator", "avatar")]
    refs.extend([row["controller"]["source"], clip["source"]])
    if "additional_clips" in row:
        refs.extend([row["placement_root"], row["renderer_owner"]])
        refs.extend(c["source"] for c in row["additional_clips"])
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
        0 < len(rows) <= 16 and len({r["profile"] for r in rows}) == len(rows),
        "duplicate or absent profile",
    )
    return [check(row) for row in rows]


def check_delta(fmt, maxima):
    """Strict independent byte bounds for the four reviewed color/mask maps."""
    require(
        fmt in (10, 25) and len(maxima) == 4 and all(type(x) is int and x >= 0 for x in maxima),
        "unsupported image proof",
    )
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
