"""Source-bound static material checks for GDATB's offline library gate.

The typed packet must come from a fresh, trusted native pass. An offline seal
catches changes, but never authenticates untrusted input or claims renderer parity.
The Blender probe walks the saved graph independently of its construction code.
"""
from copy import deepcopy
from functools import wraps
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

if __package__:
    from . import proof_static as static
    from . import prefab_root
    from .swatch_precision import verify_raster_witness
    from .material_sampling import MAX_SWATCH_TRIANGLES
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import proof_static as static
    import prefab_root
    from swatch_precision import verify_raster_witness
    from material_sampling import MAX_SWATCH_TRIANGLES

BUILD = static.PREFAB_BUILD
DIFFUSE = static._WZ_DIFFUSE
SHADER_ID = static.PREFAB_IDS["shader_id"]
PROFILE = "gdatb.material.diffuse.v2"
SCOPE = "Object-local WzDiffuse opaque diffuse inputs at mip 0; no lighting or runtime claim."
ROLES = ("mesh_id", "material_id", "shader_id", "texture_id")
TOLERANCE = 1.e-5
# ID and serialized digest are separate identities. A claimed row and a
# matching receipt with the same swapped roles are still invalid.
SUPPLEMENTAL_SHADERS = {
    static.CORE_SHADER: "45a7331c4e5fce321e30b9b0b4bfa20a6ddcde1998ef12b5faf71b440af338bb",
    static.NOFOG_SHADER: "ef19425b348adb05e65bb1d6e749343f1340274b501d071ba08d55639a9ad491",
    static.AO_SHADER: "ac18b55751f19708c37199b2eb6c9271ed6d0242097b9c72ec934bf1eeaf26ea",
}
NOFOG_ID = "ad5ba3cbef4cf84a579b62647e5e230e9c0d4cb885bc710d4886220aac6b60dc"
AO_MATERIALS = {
    "1720123b44d7963209b027458c00c0fbd8e7475c52ac8a7905d6f7b0eab62299":
        "b788008bb8bd2d759be005bc773fcdaf0763453976a5bf6418389f9f9cfec6bb",
    "30ca6612c04071abc1b3ac15defc2947a919e1252edbb537c145444949441b85":
        "ceeac95e8941ec070184af5028a47176d9b3354dc0af8b7d278e3f63805f515a",
    "3d5e401fed9e60a584f7df2903be64102f85607c56d357335e53b8e2be60f3dd":
        "83bf372a27b1deeadcf78eb61c7d91ec30775c38dd477eb09c2ca3e7f0e49e06",
    "5228d3e677cb902dc7c6ca134745b80ca43157238e6013bea67345d4587a0d94":
        "2f2eeb5271b950f144e27af6b0104bbd2eef27813cd969d099c6bb4235b91267",
    "b39771941bbfbdfd173022341d9842e4f3eb3d1dfb1e616d032dbe006c5f65ba":
        "7cdfddb44e96b72243f0fb2e0af23098476f143b4c1b33c35f7ee14b187250bc",
}

# Pinned DXBC and serialized keyword directory re-read by
# examples/material_pilot/prefab_keywords.py. Not inferred from shader names.
PROGRAMS = {'DEFERRED': {'fragment_sha256': '67b8382893bd706f76f9785ba7da735218caf920f12ddf7466eeefd0f8029a1a',
              'vertex_sha256': 'e696f9e39845391bf97eab037e6a2d6ab5d49e93ca2b3a4ab1231ca612252b09'},
 'FORWARDBASE': {'fragment_sha256': 'ebf77407709caac11c5f987e8c5099119a8857f91e9f7bde9f7f6a96c861c1a1',
                 'vertex_sha256': 'd51b9cd3bf3909c7314120b7471af03a17898d802ee051c18f5e9662ce106ac0'}}
PREFAB_KEYWORDS = {'directory_sha256': '9447b52cb0f8d41aaa95eca523c8ad4833c51601360211a3dd1070fd5fee5fda',
 'effective_saved_keywords': [],
 'passes': {'DEFERRED': [8, 8],
            'FORWARDADD': [42, 42],
            'FORWARDBASE': [38, 26],
            'PREPASSBASE': [1, 1],
            'PREPASSFINAL': [16, 16],
            'SHADOWCASTER': [2, 2]},
 'platform': 4,
 'saved_keywords': ['_DISSOLVEINVERT_OFF',
                    '_DISSOLVE_OFF',
                    '_EMISSION',
                    '_FOG',
                    '_RIM_OFF',
                    '_SPECULAR_OFF',
                    '_TRIPLANARFROMTOP_OFF',
                    '_VIEWPORT_RIM'],
 'total': 202}


def _sha(data):
    return hashlib.sha256(json.dumps(data, separators=(",", ":"), sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def _check(test, message):
    if not test:
        raise ValueError("material proof: " + message)


def _hash(path):
    _check(path.is_file() and not path.is_symlink(), "regular file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _guard(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (KeyError, IndexError, TypeError, AttributeError, OverflowError, StopIteration) as exc:
            raise ValueError("malformed material proof: " + str(exc)) from exc
    return checked


def _numeric(seq, expected):
    return isinstance(seq, list) and all(map(static._number, seq)) and seq == expected


def _below(value):
    return static._number(value) and 0 <= value < TOLERANCE


def _index(value, upper):
    return type(value) is int and 0 <= value <= upper


def _base(row, proof, rgb):
    _check(_index(row["slot"], 0), "first slot")
    for key in ("owner_id", "renderer_id", "mesh_id"):
        _check(static._digest(row[key]) == proof[key], key)
    for key in ("material_id", "shader_id", "shader_sha256", "texture_id"):
        static._digest(row[key])
    _check(static._digest(row["sha256"]) == proof["sha256"] == rgb["blend_sha256"], "changed blend")


def _rgb_binding(slot, row):
    for key in ("material_id", "shader_sha256", "texture_id"):
        _check(slot[key] == row[key], "changed " + key)
    _check(slot["property"] == "_MainTex" and slot["cull"] == "Back"
           and slot["tint_property"] == "_StandaloneColor" and slot["color_space"] == "sRGB",
           "opaque base")
    tint = slot["tint"]
    _check(isinstance(tint, list) and len(tint) == 4 and tint[3] == 1.
           and all(static._number(v) and 0 <= v <= 1 for v in tint), "tint")
    return static._digest(slot["packed_sha256"])


def _ordered_color(slot, rgb, count):
    _check(static._integer(count) and 0 < count <= MAX_SWATCH_TRIANGLES and rgb["backface_culled"] is True
           and _below(rgb["max_linear_rgb_error"]) and static._integer(rgb["uv_centroids"])
           and rgb["uv_centroids"] == count and _index(rgb["chromatic"], count)
           and _numeric(rgb["tint"], slot["tint"][:3])
           and rgb["sampling"] == "bilinear_repeat_then_srgb_decode", "CPU RGB coverage")
    step = (count + 1023) // 1024
    _check(static._integer(slot["centroid_samples"])
           and slot["centroid_samples"] == (count + step - 1) // step
           and _index(slot["chromatic_samples"], slot["centroid_samples"]), "diagnostic sample count")


def _sampler(image):
    return (image["orientation"] == "identity" and image["sampler"] == "repeat"
            and _numeric(image["scale"], [1., 1.]) and _numeric(image["offset"], [0., 0.]))


@_guard
def verify_typed_receipt(row, proof, rgb):
    """Only one fully reviewed slot is currently supported by the worker."""
    _base(row, proof, rgb)
    material = proof["material"]
    _check(row["typed_slots"] is True and material["mapping"] == static.SLOT_PROFILE
           and len(material["slots"]) == len(rgb["slots"]) == 1
           and proof["material_ids"] == [row["material_id"]], "typed coverage")
    slot, color = material["slots"][0], rgb["slots"][0]
    _check(_index(slot["slot"], 0) and _index(color["slot"], 0)
           and slot["material_id"] == color["material_id"] and slot["shader_id"] == row["shader_id"],
           "wrong typed slot")
    _rgb_binding(slot, row)
    static._digest(slot["serialized_slot_sha256"])
    static._digest(slot["uv0_corner_sha256"])
    _check(("uv1_corner_sha256" in slot) == ("ao" in slot), "UV layer coverage")
    if "ao" in slot:
        static._digest(slot["uv1_corner_sha256"])
    _ordered_color(slot, color, proof["triangles"])
    for left, right, fields in (
            (material, slot, ("centroid_samples", "chromatic_samples")),
            (rgb, color, ("uv_centroids", "chromatic", "backface_culled", "max_linear_rgb_error"))):
        for key in fields:
            _check(type(left[key]) is type(right[key]) and left[key] == right[key], "changed totals")
    ambient = row["shader_sha256"] == static.AO_SHADER
    tinted = row["shader_sha256"] == static.CORE_SHADER and row["material_id"] == static.TINT_ID
    _check(ambient or tinted or row["shader_sha256"] == static.NOFOG_SHADER, "unapproved typed shader")
    base_tint = .6274510025978088 if ambient else .529411792755127
    _check(SUPPLEMENTAL_SHADERS[row["shader_sha256"]] == slot["shader_id"]
           and slot["texture_id"] == (static.TINT_MAIN if tinted else static.AO_BASE)
           and slot["emission"]["texture_id"] == static.AO_GLOW
           and _numeric(slot["tint"], [base_tint]*3 + [1.])
           and (ambient or tinted or slot["material_id"] == NOFOG_ID), "unreviewed source roles or tint")
    suffix = "ao-v1" if ambient else "tint-v2" if tinted else "nofog-v1"
    _check(slot["mapping"] == "wzcorewar-" + suffix, "typed mapping")
    images = [slot, slot["emission"]]
    glow, measured = images[1], color["emission"]
    verify_raster_witness(color, proof["triangles"], tinted)
    verify_raster_witness(measured, proof["triangles"], tinted)
    strength = 1. if ambient else static.TINT_STRENGTH if tinted else 6.
    _check(glow["property"] == static.EMISSION_PROPERTY
           and glow["texture_id"] == static._digest(row["emission_texture_id"])
           and static._number(glow["strength"]) and glow["strength"] == strength
           and static._number(measured["control_peak"]) and measured["control_peak"] > TOLERANCE
           and _index(measured["nonzero_centroids"], proof["triangles"])
           and _below(measured["max_linear_rgb_error"]), "typed emission")
    _check(("tint" in glow) == ("tint" in measured) == ("tint_property" in glow) == tinted,
           "unexpected emission multiplier")
    if tinted:
        _check(slot["texture_id"] == static.TINT_MAIN and glow["texture_id"] == static.AO_GLOW
               and glow["tint_property"] == "_EmisColor"
               and _numeric(glow["tint"], static.TINT_COLOR) and _numeric(measured["tint"], static.TINT_COLOR),
               "tinted emission")
    _check(("ao" in slot) == ("ao" in color) == (row.get("ao_texture_id") is not None) == ambient,
           "unexpected AO")
    if ambient:
        ao, control = slot["ao"], color["ao"]
        images.append(ao)
        _check(slot["texture_id"] == static.AO_BASE and glow["texture_id"] == static.AO_GLOW
               and ao["property"] == "_AO" and ao["channel"] == "R"
               and static._integer(ao["uv_set"]) and ao["uv_set"] == 1
               and ao["texture_id"] == row["ao_texture_id"] and static._number(ao["power"])
               and [ao["power"], ao["texture_id"]] == static.AO_RECIPES[AO_MATERIALS[slot["material_id"]]]
               and static._number(control["power"]) and control["power"] == ao["power"]
               and static._digest(ao["uv_sha256"]) == control["uv_sha256"]
               and static._number(control["minimum"]) and static._number(control["maximum"])
               and 0. <= control["minimum"] <= control["maximum"] <= 1.
               and static._integer(control["samples_per_pixel"]) and control["samples_per_pixel"] == 16
               and static._integer(control["uv1_centroids"])
               and control["uv1_centroids"] == proof["triangles"], "AO red and UV1")
    ids = [static._digest(image["texture_id"]) for image in images]
    _check(len(set(ids)) == len(ids) and proof["texture_ids"] == ids, "packed texture order")
    for image in images:
        static._digest(image["packed_sha256"])
        _check(image["color_space"] == "sRGB" and _sampler(image), "typed image sampler")
    return slot


@_guard
def verify_prefab_color(rgb, count):
    """All controls are mandatory. The reported error is the worst, not the best."""
    native = rgb.get("native_uv")
    _check(static._integer(count) and count == 96 and isinstance(native, dict)
           and static._integer(native.get("samples_per_pixel"))
           and native["samples_per_pixel"] == 64 and static._integer(native.get("uv_centroids"))
           and static._integer(rgb.get("uv_centroids")) and native["uv_centroids"] == rgb["uv_centroids"] == count,
           "prefab CPU coverage")
    errors = [native.get(key) for key in (
        "obj_rgb_error", "decimal_rgb_error", "stored_rgb_error", "source_rgb_error")]
    _check(all(_below(v) for v in errors) and _below(rgb.get("max_linear_rgb_error"))
           and rgb["max_linear_rgb_error"] == max(errors), "prefab CPU RGB error")


@_guard
def _prefab_scope(job, row, proof):
    _check(all(item.get("source_scope") == "prefab" for item in (job, row, proof))
           and row["recipe_version"] == "object-local-prefab.1" and static._integer(row["instances"])
           and row["instances"] == 1 and all(row[key] == expected for key, expected in static.PREFAB_IDS.items()),
           "prefab-only review")
    expected = [static.PREFAB_MESH, static.PREFAB_MATERIAL, DIFFUSE, static.PREFAB_TEXTURE]
    _check(len(job["dependencies"]) == 4 and all(
        dep["role"] == role and dep["id"] == row[role] and dep["sha256"] == sha
        for dep, role, sha in zip(job["dependencies"], ROLES, expected, strict=True)), "prefab dependency")
    tex, mat = job["texture"], job["material"]
    _check(_sha(job["keyword_review"]) == _sha(PREFAB_KEYWORDS)
           and mat["keywords"] == static._CORE_KEYWORDS and static._number(mat["emissive_intensity"])
           and mat["emissive_intensity"] == 0.
           and _numeric(mat["tint"], [.6274510025978088] * 3 + [1.]), "prefab saved keywords")
    _check(tex["sha256"] == static.PREFAB_PNG and tex["payload_sha256"] == static.PREFAB_PAYLOAD
           and tex["source_format"] == 10 and tex["width"] == tex["height"] == 2048
           and static._integer(tex["mip_count"]) and tex["mip_count"] == 1, "prefab source map")


def _source_key(node):
    return dict(game_id="wz2", build_id=BUILD,
                **{k: node[k] for k in ("source_sha256", "member", "path_id")})


def _job(packet):
    m, selection = packet["manifest"], packet["selection"]
    _check(m["profile"] == static.SLOT_PROFILE and m["game"] == "wz2" and m["build"] == BUILD
           and len(m["slots"]) == len(packet["authored"]["slots"]) == 1, "single typed source")
    slot, view = packet["authored"]["slots"][0], m["slots"][0]
    nodes = {n["id"]: n for n in selection["objects"]}
    linked = {n["id"]: n for n in selection["linked"]}
    ids = [m["mesh_id"], slot["material_id"], slot["shader_id"], view["texture_id"]]
    deps = [dict(role=role, source=_source_key(linked[key]), id=key, sha256=linked[key]["sha256"])
            for role, key in zip(ROLES, ids, strict=True)]
    meta = nodes[slot["material_id"]]["metadata"]
    renderer = nodes[m["renderer_id"]]["metadata"]
    mesh, files = m["mesh"], m["files"]
    material = dict(
        keywords=meta["keywords"], tags=meta["tags"], queue=meta["render_queue"],
        disabled_passes=meta["disabled_passes"], instancing=meta["instancing"],
        double_sided_gi=meta["double_sided_gi"], tint=meta["colors"]["_StandaloneColor"],
        blend=[meta["floats"].get(k) for k in ("_Mode", "_SrcBlend", "_DstBlend", "_ZWrite", "_Metallic")],
        lightmap_indexes=renderer["lightmap_indexes"], probe_anchor=renderer["probe_anchor"],
        probe_override=renderer["light_probe_volume_override"], serialized_slot_sha256=hashlib.sha256(json.dumps(
            slot, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest())
    texture = {k: view["texture"][k] for k in (
        "payload_sha256", "sha256", "source_format", "filter_mode", "wrap_u", "wrap_v", "encoding",
        "color_space", "alpha", "orientation", "mip_count", "file_mip_count", "width", "height",
        "sampler", "scale", "offset")}
    job = dict(schema="gdatb.job.v2", kind="material", game_id="wz2", build_id=BUILD,
               recipe_version=PROFILE, owner=_source_key(nodes[m["owner_id"]]),
               renderer=_source_key(nodes[m["renderer_id"]]), slot=0,
               dependencies=deps, dependency_sha256=_sha(deps), programs=deepcopy(PROGRAMS),
               mesh_sha256=files["mesh.obj"], mesh_payload_sha256=mesh["payload_sha256"],
               authored_sha256=files["authored.json"], selection_sha256=files["selection.json"],
               vertices=mesh["vertices"], triangles=mesh["triangles"],
               mesh_channels={k: mesh[k] for k in ("normals", "uv0", "submeshes")},
               material=material, texture=texture)
    if m.get("source_scope") == "prefab":
        job.update(source_scope="prefab", keyword_review=deepcopy(PREFAB_KEYWORDS),
                   prefab_root=prefab_root.source(selection))
        material["emissive_intensity"] = meta["floats"]["_EmissiveIntensity"]
    return job


def _blockers(job):
    material, texture, channels = job["material"], job["texture"], job["mesh_channels"]
    null = dict(file_id=0, path_id="0")
    keywords = static._CORE_KEYWORDS if job.get("source_scope") == "prefab" else ""
    issues = {
        "mesh_channels": channels["normals"] is True and channels["uv0"] is True
                         and static._integer(channels["submeshes"]) and channels["submeshes"] == 1,
        "material_pass": material["queue"] == -1 and material["keywords"] == keywords
                         and material["disabled_passes"] == material["tags"] == []
                         and material["instancing"] is False and material["double_sided_gi"] is False,
        "opaque_diffuse": _numeric(material["blend"], [0, 1, 0, 1, 0])
                          and len(material["tint"]) == 4 and material["tint"][3] == 1
                          and all(static._number(v) and 0 <= v <= 1 for v in material["tint"]),
        "renderer_lightmap": material["lightmap_indexes"] == [65535, 65535],
        "renderer_probe": material["probe_anchor"] == material["probe_override"] == null,
        "texture_decode": texture["encoding"] == "PNG" and type(texture["color_space"]) is int
                          and texture["color_space"] == 1 and texture["alpha"] == "STRAIGHT"
                          and texture["source_format"] in (3, 4, 10, 12, 25)
                          and static._integer(texture["file_mip_count"]) and texture["file_mip_count"] == 1
                          and static._integer(texture["mip_count"])
                          and static._integer(texture["width"]) and static._integer(texture["height"])
                          and texture["width"] * texture["height"] <= 16_777_216,
        "uv0_sampler": _sampler(texture) and type(texture["filter_mode"]) is int
                       and texture["filter_mode"] in (1, 2)
                       and _index(texture["wrap_u"], 0) and _index(texture["wrap_v"], 0),
    }
    return [reason for reason, ok in issues.items() if not ok]


def _material(job):
    by = {dep["role"]: dep["id"] for dep in job["dependencies"]}
    tex, mat = job["texture"], job["material"]
    return dict(material_id=by["material_id"], shader_id=by["shader_id"], shader_sha256=DIFFUSE,
                mapping="wzdiffuse-v1", texture_id=by["texture_id"], packed_sha256=tex["sha256"],
                color_space="sRGB", property="_MainTex", width=tex["width"], height=tex["height"],
                tint=mat["tint"], tint_property="_StandaloneColor", cull="Back",
                serialized_slot_sha256=mat["serialized_slot_sha256"])


def _validate_job(job, row, proof, rgb):
    from game_direct_api import dots_v2
    dots_v2.validate_job(job, "wz2", BUILD)
    _base(row, proof, rgb)
    _check(job["kind"] == "material" and job["slot"] == 0 and job["recipe_version"] == PROFILE
           and job["programs"] == PROGRAMS and row["game_id"] == proof["game"] == "wz2"
           and row["build_id"] == proof["build"] == BUILD and proof["status"] == "STATIC_PREVIEW"
           and row["status"] == "PREVIEW" and row["runtime_verified"] is False
           and proof["schema"] == "gdatb.static.receipt.v1" and proof["ready"] is False
           and proof["runtime_verified"] is False and proof["texture_id"] == row["texture_id"]
           and proof["checks"] == ["scripts_off_reopen", "fresh_object_append"]
           and static._integer(proof["material_views"]) and proof["blender"] == "5.3.1", "origin or checks")
    for key in ("owner", "renderer"):
        _check(dots_v2.source_id(job[key], "wz2", BUILD) == row[key + "_id"], key)
    _check(job["owner"]["source_sha256"] == row["source_sha256"], "source file")
    deps = job["dependencies"]
    _check([d["role"] for d in deps] == list(ROLES)
           and all(d["id"] == row[d["role"]] for d in deps)
           and row["shader_id"] == SHADER_ID and deps[2]["sha256"] == row["shader_sha256"] == DIFFUSE,
           "ordered diffuse source closure")
    refs = [[d["role"], d["id"], d["source"]["source_sha256"], d["sha256"]] for d in deps]
    digest = _sha(["gdatb-slot-v1", 0, refs])
    _check(row["dependency_sha256"] == digest
           and row["variant_id"] == _sha(["gdatb-static-object-local-v2", BUILD, digest]), "visual identity")
    if (any("source_scope" in x for x in (job, row, proof)) or row["material_id"] == static.PREFAB_IDS["material_id"]
            or deps[1]["sha256"] == static.PREFAB_MATERIAL):
        _prefab_scope(job, row, proof)
        verify_prefab_color(rgb, job["triangles"])
        prefab_root.basis(job["prefab_root"])
        root = proof["prefab_root"]
        _check(_sha(root["source"]) == _sha(job["prefab_root"]) and _below(root["max_world_error"])
               and root["world_corners"] == 3 * proof["triangles"], "prefab world coverage")
    else:
        _check("keyword_review" not in job and "prefab_root" not in job and "prefab_root" not in proof
               and row["recipe_version"] != "object-local-prefab.1", "mixed scene/prefab")
    for k in ("vertices", "triangles"):
        _check(static._integer(job[k]) and static._integer(proof[k]) and job[k] == proof[k], k)
    for k in ("mesh_sha256", "mesh_payload_sha256", "authored_sha256", "selection_sha256"):
        static._digest(job[k])
    static._digest(job["texture"]["payload_sha256"])
    static._digest(job["material"]["serialized_slot_sha256"])
    static._digest(proof["manifest_sha256"])
    slot = proof["material"]
    _rgb_binding(slot, row)
    _ordered_color(slot, rgb, job["triangles"])
    _check(not any(k in x for k in ("ao", "emission", "slots") for x in (slot, rgb))
           and "emission_texture_id" not in proof, "unexpected diffuse branch")
    for key, value in _material(job).items():
        # Old V1 preview reports do not include these two fields. The actual
        # saved nodes, slot and shader ID are checked against the fresh packet.
        if key not in slot and key in ("shader_id", "serialized_slot_sha256") and "source_scope" not in job:
            continue
        _check(slot[key] == value, "source and saved " + key)


def _exclusions(job, proof):
    blockers = _blockers(job)
    slot = proof["material"]
    # Old V1 files have no explicit zero-specular response and lack both
    # new fields. Incomplete new receipts are invalid, not legacy evidence.
    _check(("shader_id" in slot) == ("serialized_slot_sha256" in slot), "partial shader binding")
    if "shader_id" not in slot:
        blockers.append("legacy_glossy_preview")
    return blockers


def _receipt(evidence, row, proof, rgb):
    from game_direct_api import dots_v2
    job = evidence["job"]
    refs = dict(typed_manifest=evidence["typed_manifest_sha256"], static_proof=_sha(proof),
                color_report=_sha(rgb), shader_programs=_sha(job["programs"]))
    exclusions = evidence["blockers"]
    receipt = dict(schema="gdatb.receipt.v2", job_sha256=_sha(job), runtime_verified=False, evidence=refs,
                   status="HOLD" if exclusions else "PREVIEW",
                   reason=", ".join(exclusions) if exclusions else SCOPE)
    if not exclusions:
        refs["fresh_observation"] = _sha(evidence["observation"])
        receipt["sha256"] = row["sha256"]
    return dots_v2.validate(job, receipt, "wz2", BUILD)


def _binding(evidence, row, proof, rgb):
    return _sha([row["variant_id"], row["dependency_sha256"], row["recipe_version"], proof, rgb,
                 {k: v for k, v in evidence.items() if k != "binding"}])


@_guard
def verify_diffuse_evidence(evidence, *, row, proof, rgb):
    """Return False only for correctly bound, documented exclusions."""
    job = evidence["job"]
    _validate_job(job, row, proof, rgb)
    _check(evidence["schema"] == PROFILE and evidence["scope"] == SCOPE
           and evidence["runtime_verified"] is False
           and evidence["binding"] == _binding(evidence, row, proof, rgb), "changed evidence")
    static._digest(evidence["typed_manifest_sha256"])
    _check(evidence["blockers"] == _exclusions(job, proof), "changed material exclusions")
    _check(evidence["receipt"] == _receipt(evidence, row, proof, rgb), "material worker receipt")
    sample = evidence["observation"]
    if evidence["blockers"]:
        _check(sample is None, "unexpected positive observation")
        return False
    _check(sample["job_sha256"] == _sha(job) and sample["source_mesh_sha256"] == job["mesh_sha256"]
           and sample["manifest_sha256"] == evidence["typed_manifest_sha256"]
           and sample["legacy_manifest_sha256"] == proof["manifest_sha256"]
           and sample["blend_sha256"] == row["sha256"] and sample["pixel_sha256"] == job["texture"]["sha256"]
           and sample["serialized_slot_sha256"] == job["material"]["serialized_slot_sha256"]
           and sample["blender"] == "5.3.1" and sample["engine"] == "CYCLES_CPU"
           and static._integer(sample["uv_loops"]) and sample["uv_loops"] == 3 * job["triangles"],
           "fresh source observation")
    static._digest(sample["surface_sha256"])
    witness = sample["swatch"]
    _ordered_color(proof["material"], witness, job["triangles"])
    _check(_below(witness["front_alpha_error"]) and _below(witness["back_rgba_error"])
           and all(witness[key] == rgb[key] for key in (
               "tint", "sampling", "chromatic", "uv_centroids", "backface_culled")),
           "opaque and culled RGB coverage")
    if "prefab_root" in job:
        verify_prefab_color(witness, job["triangles"])
        _check(_sha(witness["native_uv"]) == _sha(rgb["native_uv"]), "independent prefab CPU evidence")
        _check(_sha(sample["prefab_root"]) == _sha(proof["prefab_root"]), "changed root")
    return True


def _surface(mesh):
    digest = hashlib.sha256()
    uv, normals = mesh.uv_layers["UV0"].data, mesh.corner_normals
    for p in mesh.polygons:
        digest.update(struct.pack("<I", p.material_index))
        for k in p.loop_indices:
            i = mesh.loops[k].vertex_index
            digest.update(struct.pack("<I8f", i, *mesh.vertices[i].co, *normals[k].vector, *uv[k].uv))
    return digest.hexdigest()


def _uv_hash(layer):
    return hashlib.sha256(b"".join(struct.pack("<2f", *loop.uv) for loop in layer.data)).hexdigest()


def _inspect_object(obj, slot, append_source):
    mesh = obj.data
    _check(obj.type == "MESH" and obj.parent is None and not obj.constraints and not obj.modifiers
           and not mesh.shape_keys and not obj.animation_data and not mesh.animation_data
           and len(obj.material_slots) == len(mesh.materials) == 1 and obj.active_material_index == 0
           and obj.material_slots[0].link == "DATA" and obj.active_material == mesh.materials[0]
           and mesh.has_custom_normals, "data link, normals or static object")
    sub = mesh.attributes["unity_submesh"]
    _check(sub.domain == "FACE" and sub.data_type == "INT" and len(sub.data) == len(mesh.polygons) > 0
           and all(p.material_index == sub.data[p.index].value == 0 and p.loop_total == 3
                   for p in mesh.polygons), "submesh polygons")
    mat = obj.active_material
    tree = mat.node_tree
    _check(not mat.animation_data and tree and not tree.animation_data and mat.surface_render_method == "DITHERED"
           and all(not n.mute for n in tree.nodes), "material settings")
    for key in ("material_id", "texture_id", "shader_id", "shader_sha256", "mapping", "property"):
        _check(mat["gdatb_" + key] == slot[key], "wrong material " + key)
    raw = mat["gdatb_serialized_slot"]
    _check(hashlib.sha256(raw.encode()).hexdigest() == slot["serialized_slot_sha256"], "serialized slot")
    authored = static.parse_json(raw.encode())
    _check(authored["shader_id"] == slot["shader_id"] and authored["material_id"] == slot["material_id"]
           and authored["slot"] == 0, "slot identity")
    uv0 = mesh.uv_layers["UV0"]
    _check(len(mesh.uv_layers) == (2 if "ao" in slot else 1)
           and mesh.uv_layers.active == uv0 and uv0.active_render, "UV0 layer")
    if "uv0_corner_sha256" in slot:
        _check(_uv_hash(uv0) == slot["uv0_corner_sha256"], "UV0 corner hash")
    output, = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
    _check(output.target == "ALL", "universal output")
    # Walk actual sockets backwards, not node labels or presence counts.
    seen, edges = {output}, set()

    def source(socket, kind, output_index=0):
        link, = socket.links
        node = link.from_node
        _check(link.is_valid and not link.is_muted and node.type == kind
               and link.from_socket == node.outputs[output_index], "wrong or inactive " + kind + " output")
        seen.add(node)
        edges.add(link)
        return node

    def same(actual, expected):
        return len(actual) == len(expected) and all(
            math.isfinite(x) and abs(x - y) < 1.e-7 for x, y in zip(actual, expected, strict=True))

    def multiply(socket):
        node = source(socket, "MIX_RGB")
        _check(node.blend_type == "MULTIPLY" and not node.use_clamp and not node.use_alpha
               and node.inputs[0].default_value == 1., "unmodified multiplier")
        return node

    def texture(socket, descriptor, uv_map):
        node = source(socket, "TEX_IMAGE", "Color")
        uv = source(node.inputs["Vector"], "UVMAP", "UV")
        _check(uv.uv_map == uv_map and not uv.from_instancer and node.extension == "REPEAT"
               and node.interpolation == "Linear" and node.projection == "FLAT", "texture sampler")
        image, identity = node.image, descriptor["texture_id"]
        relative = "//" + identity + ".png"
        allowed = {relative}
        if append_source:
            allowed.add(str(Path(append_source).parent / relative[2:]))
        _check(image and not image.library and image.source == "FILE" and image.get("gdatb_texture_id") == identity
               and len(image.packed_files) == 1 and image.packed_files[0].filepath == relative
               and image.filepath in allowed and not image.is_dirty and image.alpha_mode == "NONE"
               and image.colorspace_settings.name == descriptor["color_space"] == "sRGB"
               and hashlib.sha256(image.packed_file.data).hexdigest() == descriptor["packed_sha256"],
               "packed " + uv_map)
        w, h = image.size  # Decoding is lazy on a fresh Append.
        _check(w > 0 and h > 0 and image.has_data and image.channels == 4 and len(image.pixels) == w*h*4,
               "decodable " + uv_map)
        return node

    mix = source(output.inputs["Surface"], "MIX_SHADER")
    source(mix.inputs[0], "NEW_GEOMETRY", "Backfacing")
    shader = source(mix.inputs[1], "BSDF_PRINCIPLED", "BSDF")
    back = source(mix.inputs[2], "BSDF_TRANSPARENT")
    _check(same(back.inputs["Color"].default_value, [1.] * 4) and shader.inputs["Alpha"].default_value == 1.,
           "opaque front and transparent back")
    base = shader.inputs["Base Color"]
    if "ao" in slot:
        branch = slot["ao"]
        _check(branch["texture_id"] == mat["gdatb_ao_texture_id"], "AO image ID")
        factor = multiply(base)
        power = source(factor.inputs[2], "MATH")
        _check(power.operation == "POWER" and not power.use_clamp and power.inputs[1].default_value == branch["power"],
               "AO exponent")
        channels = source(power.inputs[0], "SEPARATE_COLOR", 0)
        _check(channels.mode == "RGB", "AO red")
        texture(channels.inputs[0], branch, "UV1")
        layer = mesh.uv_layers["UV1"]
        if "uv1_corner_sha256" in slot:
            _check(_uv_hash(layer) == slot["uv1_corner_sha256"], "UV1 corner hash")
        else:
            by_vertex = {}
            for loop in mesh.loops:
                pair = struct.pack("<2f", *layer.data[loop.index].uv)
                _check(by_vertex.setdefault(loop.vertex_index, pair) == pair, "secondary UV seams")
            raw_uv = b"".join(by_vertex[i] for i in range(len(mesh.vertices)))
            _check(hashlib.sha256(raw_uv).hexdigest() == branch["uv_sha256"], "UV1 coordinates")
        base = factor.inputs[1]
    multiplier = multiply(base)
    color = texture(multiplier.inputs[1], slot, "UV0")
    _check(color == tree.nodes.active and tuple(color.image.size) == (slot["width"], slot["height"]),
           "active source map")
    for tint in (multiplier.inputs[2].default_value, mat.diffuse_color, shader.inputs["Base Color"].default_value):
        _check(same(tint, slot["tint"]), "changed diffuse tint")
    if "emission" in slot:
        glow = slot["emission"]
        _check(glow["texture_id"] == mat["gdatb_emission_texture_id"]
               and shader.inputs["Emission Strength"].default_value == glow["strength"], "glow binding")
        socket = shader.inputs["Emission Color"]
        if "tint" in glow:
            factor = multiply(socket)
            _check(same(factor.inputs[2].default_value, glow["tint"]), "glow tint")
            socket = factor.inputs[1]
        texture(socket, glow, "UV0")
    else:
        _check(mat.get("gdatb_diffuse_response") == "opaque-diffuse-v2", "unreviewed diffuse response")
        for key, value in (("Metallic", 0.), ("Roughness", 0.), ("Specular IOR Level", 0.), ("IOR", 1.),
                           ("Coat Weight", 0.), ("Transmission Weight", 0.), ("Subsurface Weight", 0.),
                           ("Sheen Weight", 0.), ("Emission Strength", 0.)):
            _check(shader.inputs[key].default_value == value, "unreviewed diffuse " + key)
    _check(seen == set(tree.nodes) and edges == set(tree.links), "additional shader nodes or links")
    return color.image


def _identity(obj, proof):
    for key in ("owner_id", "renderer_id", "mesh_id"):
        _check(obj["gdatb_" + key] == proof[key], key)
    _check(obj["gdatb_game"] == "wz2" and obj["gdatb_build"] == BUILD
           and obj["gdatb_manifest_sha256"] == proof["manifest_sha256"]
           and len(obj.data.vertices) == proof["vertices"] and len(obj.data.polygons) == proof["triangles"],
           "object scope or coverage")


@_guard
def inspect_typed_object(obj, proof, append_source=None):
    """Check the offline supplemental graph and return the verified preview image."""
    _identity(obj, proof)
    mat = proof["material"]
    slot, = mat["slots"]
    _check(mat["mapping"] == static.SLOT_PROFILE and slot["slot"] == 0
           and static.parse_json(obj["gdatb_material_ids"].encode()) == proof["material_ids"]
           and static.parse_json(obj["gdatb_texture_ids"].encode()) == proof["texture_ids"], "typed slot IDs")
    return _inspect_object(obj, slot, append_source)


@_guard
def verify_diffuse_object(obj, evidence, append_source=None):
    """Repeat node, packed ID, geometry, normal, UV and root checks after publishing."""
    from mathutils import Matrix
    from game_direct_api import dots_v2

    job, sample = evidence["job"], evidence["observation"]
    dots_v2.validate_job(job, "wz2", BUILD)
    _identity(obj, dict(owner_id=dots_v2.source_id(job["owner"], "wz2", BUILD),
                        renderer_id=dots_v2.source_id(job["renderer"], "wz2", BUILD),
                        mesh_id=job["dependencies"][0]["id"], manifest_sha256=sample["legacy_manifest_sha256"],
                        vertices=job["vertices"], triangles=job["triangles"]))
    _check(not _blockers(job) and evidence["blockers"] == [] and sample["job_sha256"] == _sha(job)
           and job["programs"] == PROGRAMS and obj["gda_obj_sha256"] == job["mesh_sha256"]
           and obj["gdatb_manifest_sha256"] == sample["legacy_manifest_sha256"]
           and obj["gdatb_texture_id"] == job["dependencies"][3]["id"], "wrong saved source")
    _inspect_object(obj, _material(job), append_source)
    _check(_surface(obj.data) == sample["surface_sha256"], "changed surface")
    if "prefab_root" in job:
        prefab_root.verify(obj, job["prefab_root"])
    else:
        _check(obj.matrix_world == Matrix.Identity(4) and "gdatb_source_scope" not in obj, "local frame")
    return True


def _probe(directory, asset):
    import bpy
    import verify_swatches as sw
    from preview_mesh import parse_obj
    from verify_geometry import verify_geometry
    from mathutils import Matrix
    flags = set(sys.argv[:sys.argv.index("--")])
    _check(bpy.app.background and {"--factory-startup", "--disable-autoexec"} <= flags
           and not ({"--enable-autoexec", "-y"} & flags)
           and not bpy.context.preferences.filepaths.use_scripts_auto_execute
           and bpy.app.version_string == "5.3.1", "isolated supported Blender")
    packet, saved = static.check_packet(directory), _hash(asset)
    job = _job(packet)
    _check(not _blockers(job), "unsupported source")
    geometry = parse_obj(directory / "mesh.obj", job["mesh_sha256"])
    _check("FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(asset), load_ui=False, use_scripts=False),
           "reopen")
    scene = bpy.context.scene
    obj, = scene.objects
    _check(len(bpy.data.scenes) == len(bpy.data.objects) == len(bpy.data.images)
           == len(bpy.data.materials) == len(bpy.data.meshes) == 1
           and not scene.animation_data and not bpy.data.actions and not bpy.data.texts and not bpy.data.libraries
           and not bpy.utils.blend_paths(absolute=True, packed=False) and not obj.hide_render
           and all(layer.material_override is None and obj.visible_get(view_layer=layer)
                   for layer in scene.view_layers), "standalone scene")
    m = packet["manifest"]
    for key in ("game", "build", "owner_id", "renderer_id", "mesh_id"):
        _check(obj.get("gdatb_" + key) == m[key], key)
    _check(obj.get("gdatb_texture_id") == m["texture_ids"][0], "base texture ID")
    verify_geometry(obj, packet["geometry"], geometry)
    uv = obj.data.uv_layers["UV0"].data
    for loop in obj.data.loops:
        _check(struct.pack("<ff", *uv[loop.index].uv)
               == struct.pack("<ff", *geometry[1][loop.vertex_index]), "UV0 source bits")
    _inspect_object(obj, _material(job), None)
    report = dict(job_sha256=_sha(job), source_mesh_sha256=job["mesh_sha256"],
                  manifest_sha256=_hash(directory / "manifest.json"),
                  legacy_manifest_sha256=obj["gdatb_manifest_sha256"],
                  blend_sha256=saved, pixel_sha256=job["texture"]["sha256"],
                  serialized_slot_sha256=job["material"]["serialized_slot_sha256"],
                  blender=bpy.app.version_string, engine="CYCLES_CPU", surface_sha256=_surface(obj.data),
                  uv_loops=len(obj.data.loops))
    if "prefab_root" in job:
        report["prefab_root"] = prefab_root.verify(obj, job["prefab_root"], geometry[0])
    else:
        _check(obj.matrix_world == Matrix.Identity(4) and "gdatb_source_scope" not in obj, "local frame")
    centers = [tuple(sum(geometry[1][v][axis] for v in face) / 3 for axis in (0, 1)) for face in geometry[3]]
    source_uv = sw.native_centers(geometry[1], geometry[3]) if "prefab_root" in job else None
    report["swatch"] = sw._sample_slot(packet, m["slots"][0], 0, obj, centers, directory,
                                       include_alpha=True, source_uv=source_uv)
    _check(_hash(asset) == saved and _hash(directory / "manifest.json") == report["manifest_sha256"],
           "stable source")
    print("DIFFUSE_WITNESS", json.dumps(report, allow_nan=False))


def _fresh_packet(source, binary, row, directory):
    command = "prefab-slots" if row.get("source_scope") == "prefab" else "static-slots"
    run = subprocess.run([binary, command, source, row["owner_id"], row["renderer_id"], directory],
                         stdout=subprocess.PIPE, check=True, timeout=1800)
    native = static.parse_json(run.stdout)
    _check(native["status"] == "STATIC_INPUT" and native["runtime_verified"] is False
           and native["manifest_sha256"] == _hash(directory / "manifest.json")
           and all(native[key] == row[key] for key in ("owner_id", "renderer_id", "mesh_id")),
           "unconfirmed native packet")


@_guard
def assess_diffuse(*, source, binary, row, proof, rgb, private, asset, blender, packet_dir=None):
    """Use a second native selection, optionally from a trusted slots=True worker.

    This is evidence, never a promotion. The caller must separately verify the
    pinned source files, hierarchy, geometry, producer logs and final library.
    """
    asset, private, source = map(Path, (asset, private, source))
    _check(not private.is_symlink() and not private.resolve().is_relative_to(source.resolve())
           and not asset.resolve().is_relative_to(source.resolve()) and asset.suffix == ".blend"
           and _hash(asset) == row["sha256"], "isolated inputs")
    private.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="diffuse-", dir=private) as temporary:
        if packet_dir is None:
            directory = Path(temporary) / "slots"
            _fresh_packet(source, binary, row, directory)
        else:
            directory = Path(packet_dir)
        _check(not directory.is_symlink() and not asset.resolve().is_relative_to(directory.resolve()),
               "separate typed packet")
        packet = static.check_packet(directory)
        job = _job(packet)
        _validate_job(job, row, proof, rgb)
        result = dict(schema=PROFILE, scope=SCOPE, runtime_verified=False, job=job, blockers=_exclusions(job, proof),
                      typed_manifest_sha256=_hash(directory / "manifest.json"), observation=None)
        if not result["blockers"]:
            run = subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", "--threads", "1",
                                  "--python-exit-code", "91", "--python", Path(__file__).resolve(), "--",
                                  directory.resolve(), asset.resolve()], timeout=1800,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if run.returncode:
                raise ValueError("diffuse Blender probe: " + run.stdout[-1200:].decode("utf-8", "replace"))
            line, = [s for s in run.stdout.splitlines() if s.startswith(b"DIFFUSE_WITNESS ")]
            result["observation"] = static.parse_json(line.partition(b" ")[2])
        _check(_hash(asset) == row["sha256"]
               and _hash(directory / "manifest.json") == result["typed_manifest_sha256"], "stable inputs")
        result["receipt"] = _receipt(result, row, proof, rgb)
        result["binding"] = _binding(result, row, proof, rgb)
        verify_diffuse_evidence(result, row=row, proof=proof, rgb=rgb)
        return result


if __name__ == "__main__":
    _probe(*(Path(p) for p in sys.argv[sys.argv.index("--") + 1:]))
