"""Pinned, standalone Unity root. A tiny signed rotation is not identity."""
import json
import math

ID = "aced466a88fd5ee6cffa2ac0bbfe6c59d3d239123e505e7e05da403e4121626a"
_SOURCE = dict(position=[-0., 0., 0.], rotation=[2.1855694143368964e-08, 0., -0., 1.],
               scale=[1., 1., 1.], transform_id=ID)


def _require(ok, what):
    if not ok:
        raise ValueError("prefab root: " + what)


def source(selection):
    transform, = [n for n in selection["objects"] if n["class_id"] == 4]
    tr = transform["metadata"]
    state = transform["initial_hierarchy"]
    _require(tr["father"] == {"file_id": 0, "path_id": "0"} and state["parents"] == [] and tr["children"] == []
             and state["active_in_hierarchy"] is True and selection["root"]["type"] == "prefab",
             "isolated root")
    result = dict(position=tr["position"], rotation=tr["rotation"], scale=tr["scale"],
                  transform_id=transform["id"])
    basis(result)
    return result


def basis(src):
    _require(src == _SOURCE and all(type(n) in (float, int) and math.isfinite(n)
                                    for k in ("position", "rotation", "scale") for n in src[k]),
             "unreviewed transform")
    x, y, z = src["position"]
    i, j, k, w = src["rotation"]
    a, b, c = src["scale"]
    # Unity Y-up LH -> Blender Z-up RH, including the reflection on the axial part.
    return (x, z, y), (w, -i, -k, -j), (a, c, b)


def world(src, point):
    """Independent double-precision rotate/scale/translate in original Unity axes."""
    x, y, z = point[0], point[2], point[1]
    a, b, c = src["scale"]
    x, y, z = a*x, b*y, c*z
    i, j, k, w = src["rotation"]
    u, v, t = 2*(j*z - k*y), 2*(k*x - i*z), 2*(i*y - j*x)
    dx, dy, dz = src["position"]
    return (dx + x + w*u + j*t - k*v, dz + z + w*t + i*v - j*u, dy + y + w*v + k*u - i*t)


def apply(obj, src):
    position, q, scale = basis(src)
    obj.rotation_mode = "QUATERNION"
    obj.location, obj.rotation_quaternion, obj.scale = position, q, scale
    obj["gdatb_prefab_root"] = json.dumps(src, sort_keys=True, separators=(",", ":"))


def verify(obj, src, vertices=None):
    """Reject even a near-zero substituted rotation; compare every source corner."""
    position, q, scale = basis(src)
    _require(obj.get("gdatb_prefab_root") == json.dumps(src, sort_keys=True, separators=(",", ":"))
             and obj.get("gdatb_source_scope") == "prefab" and obj.parent is None
             and not obj.modifiers and not obj.constraints and not obj.animation_data
             and obj.rotation_mode == "QUATERNION" and tuple(obj.rotation_quaternion) == q
             and tuple(obj.location) == position and tuple(obj.scale) == scale
             and tuple(obj.delta_location) == (0., 0., 0.) and tuple(obj.delta_scale) == (1., 1., 1.)
             and tuple(obj.delta_rotation_quaternion) == (1., 0., 0., 0.), "stored signed TRS")
    mesh = obj.data
    if vertices is None:
        vertices = [v.co for v in mesh.vertices]
    _require(len(vertices) == len(mesh.vertices) and len(mesh.loops) > 0, "vertex coverage")
    maximum = 0.
    for loop in mesh.loops:
        v = loop.vertex_index
        reference = world(src, vertices[v])
        actual = obj.matrix_world @ mesh.vertices[v].co
        error = math.dist(reference, actual)
        _require(math.isfinite(error) and error < 1.e-5, "source world corner")
        maximum = max(maximum, error)
    return dict(source=src, world_corners=len(mesh.loops), max_world_error=maximum)
