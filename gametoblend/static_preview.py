"""A separate editable draft for a blocked root. Never change its source disposition."""

from .common import Hold, data_hash


def draft_id(source_id):
    return data_hash(["static-preview-v1", source_id])[:24]


class StaticDraft:
    def __init__(self, source_id):
        self.source_id = source_id
        self.omissions = []
        self.inputs = {}

    def omit_component(self, ref, owner):
        self.omissions.append({"component": ref["id"], "owner": owner,
                               "reason": f"Omitted {ref['class']} PathID {ref['path_id']} on {owner!r}"})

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
