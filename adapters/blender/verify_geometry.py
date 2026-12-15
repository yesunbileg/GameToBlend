"""Compare reopened Blender geometry to a selected native OBJ, not to its name."""
import math
import re


NORMAL_TOLERANCE = 2e-4


def require(ok, field):
    if not ok:
        raise ValueError(f"missing or mismatched {field}")


def identity(row):
    """Common to geometric and material previews. Path IDs are signed, not doubles."""
    for key in ("source", "container"):
        value = row.get(key)
        require(isinstance(value, str) and value and "\0" not in value, key)
    pid = row.get("path_id")
    require(isinstance(pid, (int, str)) and re.fullmatch(r"-?[1-9][0-9]{0,18}", str(pid))
            and -(1 << 63) <= int(pid) < (1 << 63), "path_id")
    source_sha = row.get("source_sha256")
    obj_sha = row["result"].get("sha256")
    for key, sha in (("source_sha256", source_sha), ("obj_sha256", obj_sha)):
        require(isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{64}", sha), key)
    return {"gda_source": row["source"], "gda_container": row["container"],
            "gda_path_id": str(pid), "gda_source_sha256": source_sha,
            "gda_obj_sha256": obj_sha}


def verify_input(row, parsed_obj):
    verts, uv, normals, faces, groups = parsed_obj
    result = row["result"]
    for key, actual in (("vertices", len(verts)), ("triangles", len(faces))):
        require(actual > 0 and type(result.get(key)) is int and actual == result[key], key)
    for key, channel in (("uv0", uv), ("normals", normals)):
        require(not channel or len(channel) == len(verts), key)
        if key in result:
            require(result[key] is bool(channel), key)
    require(len(faces) == len(groups), "submesh membership")
    if "submeshes" in result:
        count = result["submeshes"]
        require(type(count) is int and 0 <= min(groups) <= max(groups) < count, "submeshes")


def _close(actual, expected, field):
    require(len(actual) == len(expected), field)
    for axis, (a, b) in enumerate(zip(actual, expected)):
        require(math.isfinite(a) and math.isfinite(b) and
                math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6), f"{field}[{axis}]")


def verify_geometry(obj, row, parsed_obj):
    """Check original data and the evaluated mesh in object-local coordinates."""
    import bpy

    verify_input(row, parsed_obj)
    require(obj.type == "MESH" and obj.data is not None, "mesh")
    for key, value in identity(row).items():
        require(obj.get(key) == value, key)

    # An evaluated vertex can move even when the underlying topology is unchanged.
    # Compare both, and require the archived normals rather than regenerated ones.
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    for label, mesh in (("stored", obj.data), ("evaluated", evaluated.data)):
        _verify_mesh(mesh, parsed_obj, label)


def _verify_mesh(mesh, parsed_obj, label):
    verts, uv, normals, faces, groups = parsed_obj
    require(len(mesh.vertices) == len(verts), f"{label} vertex count")
    require(len(mesh.polygons) == len(faces), f"{label} face count")
    require(len(mesh.loops) == 3 * len(faces), f"{label} loop count")
    sub = mesh.attributes.get("unity_submesh")
    require(sub is not None and sub.data_type == "INT" and sub.domain == "FACE"
            and len(sub.data) == len(groups), f"{label} unity_submesh")
    for i, vertex in enumerate(mesh.vertices):
        _close(vertex.co, verts[i], f"{label} vertex[{i}]")
    for i, poly in enumerate(mesh.polygons):
        require(tuple(poly.vertices) == faces[i], f"{label} winding[{i}]")
        require(sub.data[i].value == groups[i], f"{label} unity_submesh[{i}]")
    if uv:
        layer = mesh.uv_layers.get("UV0")
        require(layer is not None and len(layer.data) == len(mesh.loops), f"{label} UV0")
        for i, loop in enumerate(mesh.loops):
            _close(layer.data[i].uv, uv[loop.vertex_index], f"{label} UV0[{i}]")
    if normals:
        require(mesh.has_custom_normals, f"{label} custom normals")
        corners = mesh.corner_normals
        require(len(corners) == len(mesh.loops), f"{label} normal count")
        for i, loop in enumerate(mesh.loops):
            source = normals[loop.vertex_index]
            magnitude = math.hypot(*source)
            require(math.isfinite(magnitude) and magnitude > 0, f"source normal[{i}]")
            unit = tuple(v / magnitude for v in source)
            # Blender quantizes custom split normals. Compare directions, not encoded bytes.
            require(math.dist(corners[i].vector, unit) <= NORMAL_TOLERANCE, f"{label} normal[{i}]")
