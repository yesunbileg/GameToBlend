"""A separate editable draft for a blocked root. Never change its source disposition."""

import re

from .common import Hold, data_hash


def draft_id(source_id):
    return data_hash(["static-preview-v1", source_id])[:24]


def shadow_leaf(name, components, *, static):
    """Only structural eligibility. The renderer still has to prove an AO-only pass."""
    kinds = [comp.type.name for comp in components if not (static and comp.type.name == "MonoBehaviour")]
    if sorted(kinds) != ["MeshFilter", "MeshRenderer", "Transform"]:
        return False
    if static:
        return re.fullmatch(r"ShadowPlane(?: \([0-9]+\))?", name.rstrip()) is not None
    return name == "ShadowPlane"


class StaticDraft:
    def __init__(self, source_id):
        self.source_id = source_id
        self.omissions = []
        self.inputs = {}

    def omit_component(self, ref, owner):
        self.omissions.append({"component": ref["id"], "owner": owner,
                               "reason": f"Omitted {ref['class']} PathID {ref['path_id']} on {owner!r}"})

    def separate_faces(self, mesh, renderers):
        """Blender removes polygons that reuse the same three vertex IDs, even in reverse order."""
        if not mesh["normals"]:
            raise Hold(f"Repeated triangles on {mesh['name']!r} need source normals")
        faces = list(mesh["faces"])
        source = list(range(len(mesh["vertices"])))
        repeated = mesh["repeated_triangles"]
        for index in repeated:
            faces[index] = list(range(len(source), len(source) + 3))
            source.extend(mesh["faces"][index])

        def expand(rows):
            return [rows[i] for i in source] if rows else rows

        def expand_frame(frame):
            values = {row[0]: row[1:] for row in frame["deltas"]}
            extra = [[i, *values[old]] for i, old in enumerate(source)
                     if i >= len(mesh["vertices"]) and old in values]
            return frame | {"deltas": frame["deltas"] + extra}

        for renderer in renderers:
            if renderer["mesh"] == mesh["id"] and (skin := renderer["skin"]):
                renderer["skin"] = skin | {"weights": expand(skin["weights"])}

        self.omissions.append({
            "mesh": mesh["id"], "separated_triangles": repeated,
            "reason": f"Mesh {mesh['name']!r} uses separate vertices for {len(repeated)} repeated triangle(s). "
                      "Original indices are stored in UnitySourceVertex",
        })
        # Decoded arrays may also serve an original or a different draft.
        return mesh | {
            "faces": faces, "source_vertices": source,
            "repeated_source_faces": [mesh["faces"][index] for index in repeated],
            "uvs": {key: expand(rows) for key, rows in mesh["uvs"].items()},
            "blend_shapes": [channel | {"frames": [expand_frame(f) for f in channel["frames"]]}
                             for channel in mesh["blend_shapes"]],
            **{key: expand(mesh[key]) for key in ("vertices", "normals", "colors", "tangents")},
        }

    def check_inputs(self, material, mesh):
        """Allow a base-only draft for a known auxiliary pass without inventing UVs or colors."""
        plan = material.get("approximation") or {}
        layer = material.get("layer")
        missing = []
        if layer and layer["uv_map"] not in mesh["uvs"]:
            if not plan.get("reviewed_forward_pass"):
                raise Hold("Missing UV for an unverified secondary input")
            missing.append("layer")
        if material.get("vertex_color") and not mesh.get("colors"):
            if plan.get("reviewed_forward_pass") != "unlit-vertex-v1":
                raise Hold("Required source vertex colors are missing")
            missing.append("vertex_color")
        uid = material["id"]
        # The same material can serve several renderers. Never remove a valid
        # layer from one in order to make a different renderer pass.
        if self.inputs.setdefault(uid, missing) != missing:
            raise Hold(f"Material {material['name']!r} has inconsistent inputs across renderers")

    def finish(self, materials):
        for uid, missing in self.inputs.items():
            for key in missing:
                material = materials[uid]
                plan = material["approximation"]
                if key == "layer":
                    layer = material.pop("layer")
                    slot = layer["texture_slot"]
                    material["retained_textures"][slot] = layer["texture"]
                    plan["unmapped_texture_slots"] = sorted({*plan["unmapped_texture_slots"], slot})
                    plan["retained_texture_slots"] = sorted(material["retained_textures"])
                    reason = f"{slot} is packed but disconnected because the mesh lacks {layer['uv_map']}"
                else:
                    material.pop("vertex_color")
                    reason = "Vertex color multiplication omitted because the mesh has no color attribute"
                plan.setdefault("omitted_inputs", {})[key] = plan.pop(key)
                plan["reasons"].append(reason)
                self.omissions.append({"material": uid, "reason": reason})
        return {"source_id": self.source_id, "omissions": self.omissions}
