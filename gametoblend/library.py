"""Source evidence for selecting a model. A shared mesh never transfers a binding."""
import math
import re
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from .materials import SHADERS

_TEXTURE_CLASSES = {"Texture2D", "Cubemap"}


def _renderer_slots(entry, paths):
    """Keep repeated slots and their order, including edges from a failed renderer."""
    refs = entry.get("dependencies", {})
    edges = entry.get("edges", [])
    owners = {e["to"]: e["from"] for e in edges if e["link"] in {"renderer", "effect_renderer"}}
    mesh_owners = {e["from"]: e["to"] for e in edges if e["link"] == "mesh_filter"}
    meshes = {e["from"]: e["to"] for e in edges if e["link"] == "mesh"}
    for edge in edges:
        match = re.fullmatch(r"(?:effect_)?material\[([0-9]+)\]", edge["link"])
        if not match:
            continue
        renderer, material = edge["from"], edge["to"]
        if refs.get(material, {}).get("class") != "Material":
            continue
        owner = owners.get(renderer)
        yield {
            "renderer_id": renderer, "renderer_path": paths.get(owner), "owner_id": owner,
            "mesh_id": meshes.get(mesh_owners.get(renderer, renderer)),
            "slot_index": int(match[1]), "material_id": material,
        }
    # An editor package only has proven slots after importing the FBX.
    for path, binding in sorted(entry.get("material_bindings", {}).items()):
        for index, uid in enumerate(binding["slots"]):
            yield {"renderer_path": path, "slot_index": index, "material_id": uid}


def _mapped_bindings(material, plan):
    base = plan.get("base_texture_slot") or SHADERS.get(material["shader"], (None,))[0]
    if binding := material.get("base"):
        targets = ["Emission" if material.get("unlit") else "Base Color"]
        if (material.get("opacity") or {}).get("texture_alpha"):
            targets.append("Alpha")
        if (material.get("smoothness_map") or {}).get("source") == "base":
            targets.append("Roughness")
        yield base, (binding, targets)
    for key, target in (("normal", "Normal"), ("emission", "Emission Color"), ("metallic", "Metallic")):
        binding = material.get("metallic_map") if key == "metallic" else (material.get(key) or {}).get("texture")
        if binding and (slot := plan.get(key, {}).get("texture_slot")):
            targets = [target]
            if key == "metallic" and (material.get("smoothness_map") or {}).get("source") == "metallic":
                targets.append("Roughness")
            yield slot, (binding, targets)
    if layer := material.get("layer"):
        yield layer["texture_slot"], (layer["texture"], ["Base Color"])


def _texture_slots(spec):
    refs = spec["dependencies"]
    links = {(e["from"], e["link"]): e["to"] for e in spec["edges"]
             if refs.get(e["to"], {}).get("class") in _TEXTURE_CLASSES}
    for uid, material in sorted((spec.get("held_materials", {}) | spec["materials"]).items()):
        plan = material.get("approximation") or {}
        mapped = dict(_mapped_bindings(material, plan))
        original = material["original"]
        for slot, source in sorted(original["texture_slots"].items()):
            pointer = source["reference"]
            if not pointer:
                continue
            texture_id = links.get((uid, slot))
            record = {
                "material_id": uid, "material": material["name"], "shader": material["shader"],
                "shader_id": material["shader_id"], "keywords": original["keywords"],
                "render_queue": original["render_queue"], "slot": slot,
                "pointer": {"file_id": pointer[0], "path_id": pointer[1]},
                "texture_id": texture_id, "texture": refs.get(texture_id, {}).get("name"),
            }
            if sampler := refs.get(texture_id, {}).get("source_sampler"):
                record["source_sampler"] = sampler
            for key in ("scale", "offset"):
                # Even a rejected material must leave a JSON-safe diagnostic.
                if all(math.isfinite(v) for v in source[key]):
                    record["source_" + key] = source[key]
            binding = material.get("retained_textures", {}).get(slot)
            if slot in mapped:
                binding, targets = mapped[slot]
                record.update(result="mapped", targets=targets, uv_map=material.get("uv_map", "UV0"))
                if (layer := material.get("layer")) and layer["texture_slot"] == slot:
                    record.update(uv_map=layer["uv_map"], channel=layer["channel"])
            elif slot in plan.get("cubemap_slots", {}):
                record.update(result="unsupported", texture_class="Cubemap")
            elif slot in plan.get("ignored_obsolete_slots", []) or (
                not material.get("error") and slot == "_MainTex"
                and material["shader"] in {"Universal Render Pipeline/Lit", "Unlit/Color"}
            ):
                record.update(result="ignored_obsolete")
            elif binding:
                record.update(result="retained_only")
            elif error := plan.get("unretained_texture_slots", {}).get(slot):
                record.update(result="unresolved", error=error)
            else:
                record.update(result="unsupported" if texture_id else "unresolved",
                              material_error=material.get("error"))
            if binding:
                image = spec["images"][binding["image"]]
                record.update(image_id=binding["image"], scale=binding["scale"], offset=binding["offset"])
                record.update({key: image[key] for key in ("color_space", "alpha_mode", "sha256") if key in image})
            yield record


def native_evidence(spec):
    """Detach the source plan from build-only files and in-memory mesh buffers."""
    paths, owners = {}, {}
    for node in spec["nodes"]:  # parent before children, as visited by Package
        prefix = paths.get(node["parent"], [])
        paths[node["id"]] = [*prefix, node["name"]]
        owners[node["game_object"]] = "/".join(paths[node["id"]])
    renderers = list(_renderer_slots(spec, owners))
    triangle_counts = {}
    for renderer in renderers:
        mesh_id, index = renderer.get("mesh_id"), renderer["slot_index"]
        mesh = spec["meshes"].get(mesh_id)
        if not mesh or index >= mesh["submeshes"]:
            continue
        if mesh_id not in triangle_counts:
            triangle_counts[mesh_id] = Counter(mesh["slots"])
        renderer.update(submesh_index=index, triangle_count=triangle_counts[mesh_id][index],
                        source_uv_layers=sorted(mesh["uvs"]), source_vertex_colors=mesh["colors"] is not None)
    textures = list(_texture_slots(spec))
    result = {"renderer_slots": renderers, "texture_slots": textures}
    if spec.get("slot_errors"):
        paths_by_renderer = {e["to"]: owners.get(e["from"]) for e in spec["edges"] if e["link"] == "renderer"}
        result["renderer_slot_errors"] = [
            error | {"renderer_path": paths_by_renderer.get(error["renderer_id"])} for error in spec["slot_errors"]
        ]
        # A material plan alone cannot prove that a particular mesh supplies
        # its UV layer. Preserve valid uses of the same material on other meshes.
        for slot in textures:
            if slot["result"] != "mapped":
                continue
            uses = [r for r in renderers if r["material_id"] == slot["material_id"] and r["mesh_id"] in spec["meshes"]]
            missing = [r["renderer_id"] for r in uses if slot["uv_map"] not in spec["meshes"][r["mesh_id"]]["uvs"]]
            if missing:
                slot["missing_uv_renderers"] = sorted(set(missing))
                slot["error"] = f"Missing source {slot['uv_map']} on {len(missing)} of {len(uses)} renderer slots"
                if len(missing) == len(uses):
                    slot["result"] = "unresolved"
    for slot in textures:
        # Do not present a retained-only image or a missing-UV plan as sampled.
        if slot["result"] == "mapped":
            if sampler := spec["images"][slot["image_id"]].get("planned_sampler"):
                slot["planned_sampler"] = sampler
    return result


def variant(entry):
    """Summarize distinct source objects, never counting packed copies twice."""
    source = entry.get("source", {}).get("class")
    if source not in {"GameObject", "FBX"}:
        return None
    kinds = {PurePosixPath(path).suffix.casefold() for path in entry.get("container", [])}
    kind = "Prefab" if kinds == {".prefab"} else "FBX" if kinds == {".fbx"} else source
    if entry.get("static_preview"):
        kind = "Static"
    ids = defaultdict(list)
    for uid, ref in entry.get("dependencies", {}).items():
        ids[ref["class"]].append(uid)
    images = sorted(ids["Texture2D"])
    mapped = None
    if "texture_slots" in entry:
        mapped = len({slot["texture_id"] for slot in entry["texture_slots"]
                      if slot["result"] == "mapped" and slot["texture_id"]})
    elif entry.get("features", {}).get("images") and not any(
        m.get("unmapped_texture_slots") or m.get("ignored_obsolete_slots")
        for m in entry.get("material_approximations", [])
    ):
        mapped = len(images)
    return {
        "kind": kind, "mesh_ids": sorted(ids["Mesh"]), "material_ids": sorted(ids["Material"]),
        "texture_ids": images, "image_count": len(images), "mapped_image_count": mapped,
        "review": bool(entry.get("material_approximations") or entry.get("preview_reasons")),
    }


def _choice(entry):
    return {"id": entry["id"], "name": entry["name"], "status": entry["status"], "container": entry.get("container", []),
            "renderer_slots": entry["renderer_slots"], **entry["variant"]}


def annotate_variants(entries):
    """Pair alternatives only by a complete nonempty mesh set within this inventory."""
    geometry, textured, held = defaultdict(list), defaultdict(list), defaultdict(list)
    for entry in entries:
        summary = variant(entry)
        if not summary:
            continue
        entry["variant"] = summary
        if "renderer_slots" not in entry:
            entry["renderer_slots"] = list(_renderer_slots(entry, {}))
        entry["related_variants"] = []
        entry.pop("held_variants", None)
        meshes = tuple(summary["mesh_ids"])
        if not meshes or entry["source"]["class"] != "GameObject":
            continue
        if entry["status"] == "HOLD":
            # An incomplete hierarchy can share a subset. Keep held materials
            # distinct and require a resolved mesh for every renderer.
            if summary["kind"] == "Prefab" and entry.get("texture_slots"):
                renderers = {e["to"] for e in entry["edges"] if e["link"] == "renderer"}
                bound = {s["renderer_id"] for s in entry["renderer_slots"] if s["mesh_id"]}
                if renderers and renderers <= bound:
                    held[meshes].append(entry)
        elif summary["kind"] == "FBX" and not summary["image_count"] and not entry.get("features", {}).get("images"):
            geometry[meshes].append(entry)
        elif summary["kind"] == "Prefab" and summary["image_count"]:
            textured[meshes].append(entry)
    for meshes, models in geometry.items():
        def choices(rows):
            return [_choice(item) for item in sorted(rows, key=lambda e: e["id"])]
        for model in models:
            model["related_variants"] = choices(textured[meshes])
            if held[meshes]:
                model["held_variants"] = choices(held[meshes])
        for prefab in textured[meshes]:
            prefab["related_variants"] = choices(models)


def find_owners(entries, query):
    """Search bound objects by exact ID or case-insensitive name fragment."""
    term = query.strip().casefold()
    if not term:
        raise ValueError("--owners requires a material or texture name or ID")
    labels = {e["id"]: e["name"] for e in entries
              if e.get("source", {}).get("class") in _TEXTURE_CLASSES | {"Material"}}
    for entry in entries:
        for uid, ref in entry.get("dependencies", {}).items():
            if ref["class"] in _TEXTURE_CLASSES | {"Material"}:
                labels.setdefault(uid, ref.get("name") or "")
    exact = {uid for uid in labels if uid.casefold() == term}
    matches = exact or {uid for uid, label in labels.items() if term in label.casefold()}
    roots = []
    for entry in entries:
        if entry.get("source", {}).get("class") not in {"GameObject", "FBX"}:
            continue
        refs = entry.get("dependencies", {})
        targets = defaultdict(list)
        for edge in entry.get("edges", []):
            uid = edge["to"]
            if uid in matches and refs[uid]["class"] in _TEXTURE_CLASSES:
                targets[edge["from"]].append((uid, edge["link"]))
        owners = []
        for binding in entry.get("renderer_slots", _renderer_slots(entry, {})):
            mid = binding["material_id"]
            if mid in matches:
                owners.append(binding | {"class": "Material", "id": mid, "name": labels[mid]})
            for uid, slot in sorted(set(targets[mid])):
                owners.append(binding | {"class": refs[uid]["class"], "id": uid,
                                         "name": labels[uid], "texture_slot": slot})
        if owners:
            roots.append(entry | {"owner_matches": owners})
    return sorted(roots, key=lambda e: (e["name"].casefold(), e["id"]))


def find_models(entries, query):
    """Search roots by name, explicit path or ID and expose evidenced alternatives."""
    term = query.strip().casefold()
    roots = {entry["id"]: entry for entry in entries if entry.get("variant")}
    matched = {uid for uid, entry in roots.items()
               if term in uid or term in entry["name"].casefold()
               or any(term in path.casefold() for path in entry.get("container", []))}
    choices = {row["id"] for uid in matched for key in ("related_variants", "held_variants")
               for row in roots[uid].get(key, [])}
    return sorted(
        (roots[uid] for uid in (matched | choices) & roots.keys()),
        key=lambda entry: (entry["status"] == "HOLD", not entry["variant"]["mapped_image_count"],
                           entry["name"].casefold(), entry["id"]),
    )
