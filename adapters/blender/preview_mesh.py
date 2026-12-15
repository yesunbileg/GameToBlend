"""Blender boundary for a selected native geometry preview; never marks assets READY."""
import hashlib
import json
import math
from pathlib import Path
import sys

import bpy

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_geometry import NORMAL_TOLERANCE, identity, require, verify_geometry, verify_input


def parse_obj(path, expected_sha256=None):
    """Accept only gda_unity::geometry::obj output, with one shared index per vertex."""
    raw = path.read_bytes()
    if expected_sha256 is not None:
        require(hashlib.sha256(raw).hexdigest() == expected_sha256, "OBJ sha256")
    verts, uv, normals, faces, groups = [], [], [], [], []
    group = -1
    channels = {"v": (verts, 3), "vt": (uv, 2), "vn": (normals, 3)}
    for number, line in enumerate(raw.decode("ascii").splitlines(), 1):
        parts = line.split()
        if not parts or parts[0].startswith("#"):
            continue
        kind, values = parts[0], parts[1:]
        field = f"OBJ line {number}"
        if kind in channels:
            target, width = channels[kind]
            numbers = tuple(map(float, values))
            require(group < 0 and len(numbers) == width and all(map(math.isfinite, numbers)), field)
            target.append(numbers)
        elif kind == "g":
            group += 1
            require(values == [f"submesh_{group}"], field)
        elif kind == "f":
            require(group >= 0 and len(values) == 3, field)
            face = []
            for entry in values:
                i = int(entry.partition("/")[0])
                expected = str(i)
                if uv or normals:
                    expected += "/" + (str(i) if uv else "")
                if normals:
                    expected += "/" + str(i)
                require(1 <= i <= len(verts) and entry == expected, field)
                face.append(i - 1)
            faces.append(tuple(face))
            groups.append(group)
        else:
            raise ValueError(f"unexpected record at {field}")
    return verts, uv, normals, faces, groups


def set_source_normals(mesh, normals):
    """Keep Blender's legacy normals unless quantization breaks source fidelity."""
    directions = []
    for vector in normals:
        magnitude = math.hypot(*vector)
        require(math.isfinite(magnitude) and magnitude > 0, "nonzero source normal")
        directions.append(tuple(c / magnitude for c in vector))
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.normals_split_custom_set_from_vertices(normals)
    corners = [directions[loop.vertex_index] for loop in mesh.loops]

    def preserves_directions():
        return mesh.has_custom_normals and len(mesh.corner_normals) == len(corners) and all(
            math.dist(normal.vector, source) <= NORMAL_TOLERANCE
            for normal, source in zip(mesh.corner_normals, corners, strict=True)
        )

    if preserves_directions():
        return
    legacy = mesh.attributes.get("custom_normal")
    require(bpy.app.version >= (5, 1, 2) and legacy is not None
            and legacy.domain == "CORNER" and legacy.data_type == "INT16_2D",
            "source normal precision requires Blender float corner storage")
    mesh.attributes.remove(legacy)
    exact = mesh.attributes.new(name="custom_normal", type="FLOAT_VECTOR", domain="CORNER")
    exact.data.foreach_set("vector", [component for normal in corners for component in normal])
    mesh.update()
    require(preserves_directions(), "float corner source normal precision")


def build_geometry(row, parsed_obj):
    """Create only the native mesh. The caller owns materials, state and saving."""
    verify_input(row, parsed_obj)
    tags = identity(row)
    verts, uv, normals, faces, groups = parsed_obj
    name = row.get("name") or Path(row["result"].get("file", "mesh.obj")).stem
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if uv:
        layer = mesh.uv_layers.new(name="UV0")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uv[loop.vertex_index]
    if normals:
        set_source_normals(mesh, normals)
    attr = mesh.attributes.new(name="unity_submesh", type="INT", domain="FACE")
    for i, group in enumerate(groups):
        attr.data[i].value = group
    for key, value in tags.items():
        obj[key] = value
    return obj


def main():
    mode, selection, source_dir, output = sys.argv[sys.argv.index("--") + 1:]
    require(mode in ("export", "verify"), "mode")
    rows = json.loads(Path(selection).read_text())
    require(isinstance(rows, list) and rows, "selection")
    root = Path(source_dir).resolve(strict=True)
    output = Path(output).resolve()
    require(not output.is_relative_to(root), "separate output directory")
    if mode == "export":
        output.mkdir(exist_ok=False)
    reports, seen = [], set()
    for row in rows:
        result = row["result"]
        relative = Path(result["file"])
        path = (root / relative).resolve(strict=True)
        require(not relative.is_absolute() and path.is_relative_to(root)
                and path.is_file() and path.suffix == ".obj", "selected OBJ")
        require(result.get("status", "GEOMETRY_PREVIEW") == "GEOMETRY_PREVIEW", "status")
        parsed = parse_obj(path, result["sha256"])
        dst = output / (path.stem + ".blend")
        require(dst not in seen and not dst.is_symlink(), "unique regular output")
        seen.add(dst)
        if mode == "export":
            require(not dst.exists(), "fresh output")
            bpy.ops.wm.read_factory_settings(use_empty=True)
            obj = build_geometry(row, parsed)
            obj["gda_state"] = "GEOMETRY_PREVIEW"
            bpy.context.view_layer.objects.active = obj
            obj.select_set(True)
            require("FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(dst), compress=True)
                    and dst.is_file(), "saved geometry")
        else:
            require(dst.is_file(), "saved file")
            require("FINISHED" in bpy.ops.wm.open_mainfile(
                filepath=str(dst), load_ui=False, use_scripts=False), "reopened file")
            objects = list(bpy.context.scene.objects)
            require(len(objects) == 1, "object count")
            obj = objects[0]
            require(obj.get("gda_state") == "GEOMETRY_PREVIEW", "gda_state")
            verify_geometry(obj, row, parsed)
            reports.append(dict(
                name=row.get("name"), file=dst.name, vertices=len(parsed[0]), faces=len(parsed[3]),
                sha256=hashlib.sha256(dst.read_bytes()).hexdigest(), status="GEOMETRY_REOPEN_PASS",
                limitations="No prefab assembly, materials, skinning, animation or transform conversion",
                **identity(row),
            ))
    if mode == "verify":
        with (output / "verification.json").open("x") as f:
            json.dump(reports, f, indent=2)
        print("VERIFIED", len(reports))


if __name__ == "__main__":
    main()
