"""Independent float64, hierarchy and LBS oracle. Requires NumPy (Blender)."""

import math

import numpy as np

from adapters.blender.rig_contract import morph_defaults
from game_direct_api.dots import require


# Unity xyzw quaternion -> normalized 3x3 matrix, without using bpy poses.
def local(position, rotation, scale):
    x, y, z, w = rotation
    denom = sum(c * c for c in rotation)
    require(denom > 0.0 and math.isfinite(denom), "invalid source quaternion")
    v = np.array([x, y, z], float)
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    rot = ((w * w - v @ v) * np.eye(3) + 2.0 * np.outer(v, v) + 2.0 * w * skew) / denom
    matrix = np.eye(4)
    matrix[:3, :3] = rot @ np.diag(scale)
    matrix[:3, 3] = position
    return matrix


def error(actual, expected, label, tolerance=1e-6):
    a, b = np.asarray(actual), np.asarray(expected)
    require(a.shape == b.shape, f"{label}: different dimensions {a.shape} vs {b.shape}")
    d = float(np.max(np.abs(a - b), initial=0.0))
    require(d <= tolerance, f"{label}: {d:.10g} > {tolerance}")
    return d


def world_pose(row, sample):
    values = {n["id"]: [n["position"], n["rotation"], n["scale"]] for n in row["nodes"]}
    for b in row["clip"]["bindings"]:
        start = b["offset"]
        values[b["node"]][b["attribute"] - 1] = sample[start : start + b["width"]]
    world = {}
    for n in row["nodes"]:
        t = local(*values[n["id"]])
        world[n["id"]] = world[n["parent_id"]] @ t if n["parent_id"] else t
    return values, world


class Vertices:
    def __init__(self, row, part):
        self.transform = part["transform_id"]
        self.joints = row["joint_ids"] if part["skinned"] else []
        self.base = np.column_stack((part["positions"], np.ones(len(part["positions"]))))
        self.default = self.base
        self.morph_defaults = morph_defaults(row) if self.joints else ()
        if any(self.morph_defaults):
            self.default = self.base.copy()
            shapes = row["morphs"]
            for ch, factor in zip(shapes["channels"], self.morph_defaults, strict=True):
                frame = shapes["frames"][ch["frame"]]
                start, count = frame["first"], frame["count"]
                for i, delta, _, _ in shapes["deltas"][start : start + count]:
                    self.default[i, :3] += np.asarray(delta) * factor
        if self.joints:
            self.binds = np.asarray(row["skin"]["inverse_binds"], float)
            weights, ids = zip(*row["skin"]["vertex_records"], strict=True)
            self.weights = np.asarray(weights, float)
            self.ids = np.asarray(ids, int)

    def predict(self, world, points=None):
        if points is None:
            points = self.default
        carrier = world[self.transform]
        if not self.joints:
            result = points @ carrier.T
        else:
            # Multiply every original weight (including zeros) without
            # Blender's implicit normalization or pruning.
            bones = np.asarray([world[j] for j in self.joints]) @ self.binds
            result = np.einsum("vj,vjik,vk->vi", self.weights, bones[self.ids], points)
        local = result @ np.linalg.inv(carrier).T
        return local[:, [0, 2, 1]], result[:, [0, 2, 1]]


def verify_pose(values, world, nodes, rig, dg, *, origin=None):
    channel_error = pose_error = 0.0
    matrix = np.eye(4)[[0, 2, 1, 3]]
    for k, (p, q, s) in values.items():
        obj = nodes[k].evaluated_get(dg)
        x, y, z, w = q
        # The quaternion signs can be normalized by Blender's NLA stack.
        want = np.array([w, -x, -z, -y])
        if np.asarray(obj.rotation_quaternion) @ want < 0:
            want = -want
        channel_error = max(
            channel_error,
            error(obj.location, np.asarray(p)[[0, 2, 1]], "location", 2e-5),
            error(obj.scale, np.asarray(s)[[0, 2, 1]], "scale", 2e-5),
            error(obj.rotation_quaternion, want, "rotation", 1.5e-4),
        )
    solved = rig.evaluated_get(dg)
    for bone in solved.pose.bones:
        got = np.asarray(solved.matrix_world) @ np.asarray(bone.matrix)
        if origin is not None:
            got[:3, 3] += origin
        want = matrix @ world[bone.bone["source_id"]] @ matrix
        pose_error = max(pose_error, error(got, want, "pose bone", 1.5e-4))
    return channel_error, pose_error


def verify_vertices(obj, native, world, dg, points=None, *, origin=None):
    expected_local, expected_world = native.predict(world, points)
    solved = obj.evaluated_get(dg)
    raw = np.empty(len(solved.data.vertices) * 3, np.float32)
    solved.data.vertices.foreach_get("co", raw)
    vertices = raw.reshape(-1, 3).astype(float)
    m = np.asarray(solved.matrix_world)
    transformed = vertices @ m[:3, :3].T + m[:3, 3]
    if origin is not None:
        # Reconstruct the source world reference frame in float64. Do not
        # change native prediction, omit any weights, or widen tolerances.
        transformed += origin
    return (
        error(vertices, expected_local, obj.name + " local LBS", 1.5e-4),
        error(transformed, expected_world, obj.name + " world LBS", 2e-5),
    )


def verify_morph(row, body, native, world, dg, *, origin=None):
    channels = row["morphs"]["channels"]
    if not channels:
        require(not body.data.shape_keys, "invented shape keys")
        return 0.0, 0.0
    provenance = "renderer" if row["shape_weights"] else "neutral_no_serialized_weights"
    require(body.get("weight_source") == provenance, "missing morph weight provenance")
    keys = body.data.shape_keys.key_blocks
    require(len(keys) == 1 + len(channels) and keys[0].name == "Basis", "shape count")
    maximum = [0.0, 0.0]
    require(
        body.data.shape_keys.use_relative and body.data.shape_keys.animation_data is None,
        "unexpected shape mode or animation",
    )
    for channel, key, default in zip(channels, list(keys)[1:], native.morph_defaults, strict=True):
        require(
            key.name == channel["name"] and not key.mute and key.relative_key == keys[0],
            "morph identity",
        )
        error(key.value, default, "original morph default", 3e-8)
        frame = row["morphs"]["frames"][channel["frame"]]
        start = frame["first"]
        expected = native.base.copy()
        for i, delta, _, _ in row["morphs"]["deltas"][start : start + frame["count"]]:
            expected[i, :3] += delta
        raw = np.empty(len(key.data) * 3, np.float32)
        key.data.foreach_get("co", raw)
        error(raw.reshape(-1, 3), expected[:, [0, 2, 1]], "shape coordinates")
        # Test the authored full shape while other shapes retain default
        # values. For a non-neutral default, test neutral as well.
        for probe in (0.0, 1.0) if default else (1.0,):
            active = native.default + (expected - native.base) * (probe - default)
            key.value = probe
            dg.update()
            result = verify_vertices(body, native, world, dg, active, origin=origin)
            maximum = list(map(max, maximum, result))
        key.value = default
        dg.update()
    return tuple(maximum)
