"""Map Unity material properties to Blender with source slot evidence."""
import math

from .common import Hold, error_text
from .shader_culling import cull_mode_name
from .shader_passes import (
    SURFACE_PASSES,
    SURFACE_PROPERTIES,
    SURFACES,
    compose_uv,
    surface_cutout,
    surface_uv,
)

SHADERS = {
    "Standard": ("_MainTex", "_Color", False),
    "Universal Render Pipeline/Lit": ("_BaseMap", "_BaseColor", False),
    # The Built-in unlit variants do not share the same source inputs.
    "Unlit/Texture": ("_MainTex", None, True),
    "Unlit/Color": (None, "_Color", True),
    "Universal Render Pipeline/Unlit": ("_BaseMap", "_BaseColor", True),
}
BASE_TEXTURE = ("_BaseMap", "_MainTex", "_BaseColorMap", "_Base_Texture", "_Albedo_Map", "_MainTexture", "_Texture")
BASE_COLOR = ("_BaseColor", "_Color", "_Color_Tint", "_ColorTint", "_BaseColour")
EMISSION_TEXTURE = ("_EmissionMap", "_Emission_Texture", "_Emission_Map")
EMISSION_COLOR = ("_EmissionColor", "_Emission_Color", "_Emission_Color_Tint")
EMISSION_STRENGTH = ("_EmissionIntensity", "_Emission_Intensity", "_EmissionStrength", "_Emission_Strength")
NORMAL_TEXTURE = ("_BumpMap", "_NormalMap", "_Normal_Texture", "_Normal_Map")
PBR_VARIANTS = {
    "Standard": ("_METALLICGLOSSMAP", "_Glossiness", "_GlossMapScale"),
    "Universal Render Pipeline/Lit": ("_METALLICSPECGLOSSMAP", "_Smoothness", "_Smoothness"),
}
ALBEDO_ALPHA_KEYWORD = "_SMOOTHNESS_TEXTURE_ALBEDO_CHANNEL_A"
URP_LIT = "Universal Render Pipeline/Lit"
URP_UNLIT = "Universal Render Pipeline/Unlit"
URP_CULL_SHADERS = {URP_LIT, URP_UNLIT}
_CULL_NOT_INSPECTED = object()
WHITE = (1, 1, 1, 1)
AO_SHADOW = "Custom/AO shadow"
WZ_CORE_WAR = "Custom/Standalone/WzCoreWar"
# Do not expand by prefix: blinking, layered and transparent variants
# require distinct source evidence and do not share this preview contract.
WZ_CORE_WAR_AO = WZ_CORE_WAR + "AO"
WZ_CORE_WAR_SHADERS = {WZ_CORE_WAR, WZ_CORE_WAR + "NoFog", WZ_CORE_WAR_AO}
WZ_CORE_WAR_PROPERTIES = {
    "_MainTex": 4, "_StandaloneColor": 0, "_EmissivieTexture": 4,
    "_EmisColor": 0, "_EmissiveIntensity": 3,
}
WZ_TERRAIN = "Custom/Standalone/WzTerrain"
WZ_TERRAIN_NIGHT = WZ_TERRAIN + "Night"
WZ_TERRAIN_VERTEX = WZ_TERRAIN + "VertexColor"
WZ_TERRAIN_PROPERTIES = {"_MainTex": 4, "_SecondTex": 4, "_StandaloneColor": 0}
TYPED_PREVIEW_PROPERTIES = {
    **SURFACE_PROPERTIES,
    **{name: WZ_CORE_WAR_PROPERTIES for name in WZ_CORE_WAR_SHADERS},
    WZ_CORE_WAR_AO: WZ_CORE_WAR_PROPERTIES | {"_AO": 4, "_AOIntensity": 3},
    WZ_TERRAIN: WZ_TERRAIN_PROPERTIES,
    WZ_TERRAIN_NIGHT: WZ_TERRAIN_PROPERTIES,
    WZ_TERRAIN_VERTEX: {"_SecondTex": 4, "_StandaloneColor": 0},
}


# The reviewed serialized Shader objects include the complete pass, bindings and
# compiled D3D11 programs. A similarly named shader does not qualify.
_FORWARD_PASSES = {
    **SURFACE_PASSES,
    (WZ_CORE_WAR, "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a"): "wzcorewar-forward-v1",
    (WZ_CORE_WAR + "NoFog", "5abfbecfcbb3071f1418e77bca5133a4283a3cbc8b1863be1eddf278e59d0482"): "wzcorewar-nofog-forward-v1",
    (WZ_CORE_WAR_AO, "6d92cac9f8b3fa9f858957353e10d3b364b9b6db166c49a9e3bb1d927bdcac89"): "wzcorewar-ao-forward-v1",
    (WZ_TERRAIN, "3f4ee8d3fd00dde886696d39411806a87c8000b08e2fdefd78225b9f63798ce2"): "wzterrain-forward-v1",
    (WZ_TERRAIN_NIGHT, "7c99f2adbbcd328f9607a129542f026fae703dde9ec0043d937f3176e8b8bfe9"): "wzterrain-night-forward-v1",
    (WZ_TERRAIN_VERTEX, "cac9518655ec27042dbf09b1dbfbb3e9c54e670db2c8b5d9249a864012c8ff90"): "wzterrain-vertex-forward-v1",
}


def reviewed_forward_pass(name, version, source_hash):
    if version == "2019.4.26f1":
        return _FORWARD_PASSES.get((name, source_hash))
    return None


class UnsupportedAOShadow(Hold):
    """The exact serialized Custom/AO shadow pass cannot be mapped."""


def resolve_property(label, role, candidates, available):
    matches = [key for key in candidates if key in available]
    if not matches:
        return None
    first, *rest = matches
    if any(available[key] != available[first] for key in rest):
        raise Hold(f"Material {label!r} has conflicting {role} properties: {', '.join(matches)}")
    return first


def urp_lit_nonmetallic_workflow(shader, properties, keywords):
    return shader == URP_LIT and (properties.get("_WorkflowMode", 1) != 1 or "_SPECULAR_SETUP" in keywords)


def map_pbr(shader, active, properties, keywords, base, resolve_texture):
    """Follow the channel layout of the recognized Unity metallic shader variant."""
    if shader not in PBR_VARIANTS:
        return None, None
    if urp_lit_nonmetallic_workflow(shader, properties, keywords):
        return None, None
    map_keyword, _, strength_property = PBR_VARIANTS[shader]
    metallic = None
    if map_keyword in keywords and "_MetallicGlossMap" in active:
        metallic = resolve_texture("_MetallicGlossMap", "packed")
    alpha_source = "base" if ALBEDO_ALPHA_KEYWORD in keywords else "metallic"
    binding = base if alpha_source == "base" else metallic
    if binding is None or not binding.get("alpha_from_input", True):
        return metallic, None
    # Unity samples the alpha independently from the color channels.
    scale_default = 0.5 if shader == URP_LIT else 1.0
    return metallic, {"source": alpha_source, "scale": properties.get(strength_property, scale_default),
                      "scale_property": strength_property}


def cutout_opacity(shader, properties, keywords, base, tint):
    standard = shader == "Standard" and properties.get("_Mode") == 1
    urp = shader == URP_LIT and properties.get("_AlphaClip") == 1 and properties.get("_Surface", 0) == 0
    if not (standard or urp) or "_ALPHATEST_ON" not in keywords:
        return None
    if {"_ALPHABLEND_ON", "_ALPHAPREMULTIPLY_ON", "_SURFACE_TYPE_TRANSPARENT"}.intersection(keywords):
        return None
    cutoff = properties.get("_Cutoff", 0.5)
    if not (0 <= cutoff <= 1 and 0 <= tint[3] <= 1):
        raise Hold("Source alpha cutoff or alpha tint is outside [0, 1]")
    gloss_uses_alpha = ALBEDO_ALPHA_KEYWORD in keywords or (urp and "_GLOSSINESS_FROM_BASE_ALPHA" in keywords)
    texture_alpha = base is not None and not gloss_uses_alpha
    if texture_alpha and not base.get("alpha_from_input", True):
        return None
    return {"cutoff": cutoff, "tint_alpha": tint[3], "texture_alpha": texture_alpha}


def urp_culling(label, shader, floats, ints, shader_cull_default=_CULL_NOT_INSPECTED):
    """Resolve authored material state before verified serialized shader evidence."""
    if shader not in URP_CULL_SHADERS:
        return None
    modes = [fields["_Cull"] for fields in (floats, ints) if "_Cull" in fields]
    if len(modes) == 2 and modes[0] != modes[1]:
        raise Hold(f"Material {label!r}: Conflicting _Cull material values {modes!r}")
    if modes:
        value = modes[0]
        mode = cull_mode_name(value)
        if mode is None:
            raise Hold(f"Material {label!r}: Unsupported _Cull material value {value!r}")
        return mode
    # The editor-package path has no parsed Shader pass table. Native Unity
    # callers must pass a value explicitly, including None when unverified.
    if shader_cull_default is _CULL_NOT_INSPECTED:
        return None
    mode = cull_mode_name(shader_cull_default)
    if mode is None:
        raise Hold(f"Material {label!r}: _Cull shader default or render-pass binding could not be verified")
    return mode


def _validate_saved_properties(label, floats, colors, textures):
    # Python accepts NaN/Infinity even though they are not portable JSON
    # and cannot be faithful Blender material parameters. Reject before
    # resolving textures or marking the material as mapped.
    for key, value in floats.items():
        if not math.isfinite(value):
            raise Hold(f"Material {label!r}: Non-finite material scalar {key!r}")
    for key, channels in colors.items():
        if not all(math.isfinite(value) for value in channels):
            raise Hold(f"Material {label!r}: Non-finite material color {key!r}")
    for slot, binding in textures.items():
        for field in ("scale", "offset"):
            if not all(math.isfinite(value) for value in binding.get(field, ())):
                raise Hold(f"Material {label!r}: Non-finite material {field} for texture {slot!r}")


def plan_material(
    material_id, label, shader, shader_id, *, textures, floats, ints, colors, keywords,
    render_queue, preview, resolve_texture, shader_properties=None, shader_cull_default=_CULL_NOT_INSPECTED,
    shader_recipe=None,
):
    _validate_saved_properties(label, floats, colors, textures)
    if shader == AO_SHADOW:
        # The source pass blends procedural sphere AO against the scene;
        # a serialized legacy _Color is not an authored surface color.
        raise UnsupportedAOShadow(
            f"Material {label!r}: Unsupported shader {shader!r}; sphere-driven ambient occlusion "
            "and transparent compositing require Unity runtime verification"
        )
    supported = shader in SHADERS
    texture_slot, color_slot, unlit = SHADERS.get(shader, (None, None, False))
    declarations = TYPED_PREVIEW_PROPERTIES.get(shader)
    surface = SURFACES.get(shader_recipe) if preview else None
    if surface and surface.name != shader:
        raise Hold(f"Material {label!r}: reviewed pass does not belong to shader {shader!r}")
    if shader in SURFACE_PROPERTIES and not surface:
        declarations = None
    if shader in {WZ_TERRAIN_NIGHT, WZ_TERRAIN_VERTEX} and shader_recipe is None:
        declarations = None
    typed_preview = declarations is not None and declarations.items() <= (shader_properties or {}).items()
    wz_core_war = typed_preview and shader in WZ_CORE_WAR_SHADERS
    wz_terrain = typed_preview and shader in {WZ_TERRAIN, WZ_TERRAIN_NIGHT, WZ_TERRAIN_VERTEX}
    vertex_terrain = typed_preview and shader == WZ_TERRAIN_VERTEX
    vertex_color = vertex_terrain or (surface and surface.vertex_color)
    active = {key: slot for key, slot in textures.items() if slot["reference"] is not None}
    if preview and declarations is not None and not typed_preview:
        # Saved materials can contain stale slots from a previous shader.
        raise Hold(f"Material {label!r}: {shader.rsplit('/', 1)[-1]} preview requires verified shader property declarations")
    if surface:
        texture_slot = "_MainTex" if surface.textured else None
        color_slot, unlit = surface.tint, surface.unlit
        if color_slot not in colors:
            raise Hold(f"Material {label!r}: reviewed pass requires saved {color_slot}")
    elif typed_preview:
        texture_slot, color_slot = ("_SecondTex" if vertex_terrain else "_MainTex"), "_StandaloneColor"
    if preview and wz_terrain and (texture_slot not in active or color_slot not in colors):
        raise Hold(f"Material {label!r}: WzTerrain preview requires saved {texture_slot} and _StandaloneColor")
    combined = floats | ints
    nonmetallic_workflow = urp_lit_nonmetallic_workflow(shader, combined, keywords)
    reasons = []
    cull = urp_culling(label, shader, floats, ints, shader_cull_default)
    if surface:
        cull = surface.cull
    directional_cull = cull in {"Front", "Back"}
    if directional_cull and not surface:
        reasons.append(f"URP {shader.rsplit('/', 1)[-1]} _Cull {cull} requires review: only rendered surface visibility is mapped; "
                       "shadow/depth passes and Solid/Workbench are unverified")
    if surface:
        reasons.append(f"Static preview of {shader!r} using the reviewed D3D11 pass")
    elif not supported:
        reasons.append(f"Unsupported shader {shader!r}")
    modes = ("_Surface", "_AlphaClip", "_SmoothnessTextureChannel")
    if shader != URP_LIT:
        modes += ("_Mode",)
    if (keywords or any(combined.get(key, 0) for key in modes)
            or nonmetallic_workflow):
        reasons.append("Shader keywords or surface mode require review")
    if render_queue not in {None, -1, 2000}:
        reasons.append("Custom render queue requires review")
    # URP retains a hidden _MainTex compatibility property; Built-in
    # Unlit/Color may retain it after a shader change, but never samples it.
    obsolete = {"_MainTex"} & active.keys() if shader in {URP_LIT, "Unlit/Color"} else set()
    extra = active.keys() - {texture_slot} - obsolete
    if extra:
        reasons.append(f"Additional source slots: {', '.join(sorted(extra))}")
    if reasons and not preview:
        raise Hold(f"Material {label!r}: {reasons[0]}")

    emitter = normal = metallic_map = smoothness_map = None
    approximation = layer = None

    def pbr_texture(slot, usage="color"):
        binding = resolve_texture(slot, usage) if usage != "color" else resolve_texture(slot)
        if binding and shader in PBR_VARIANTS:
            # The Standard and URP Lit shaders sample these maps using the base-map UV transform.
            uv = textures.get(SHADERS[shader][0], {"scale": [1, 1], "offset": [0, 0]})
            binding = binding | {"scale": uv["scale"], "offset": uv["offset"]}
        return binding

    if reasons:
        if not supported:
            if not typed_preview:
                texture_slot = resolve_property(label, "base texture", BASE_TEXTURE, active)
                color_slot = resolve_property(label, "base color", BASE_COLOR, colors)
            if texture_slot not in active and color_slot not in colors:
                raise Hold(f"Material {label!r} has no recognized base color or texture")
        mapped = {texture_slot}
        approximation = {"reasons": reasons, "base_texture_slot": texture_slot if texture_slot in active else None,
                         "color_property": color_slot if color_slot in colors else None}
        if directional_cull or surface:
            approximation["cull"] = {"mode": cull, "scope": "rendered_surface_only"}
        if not supported and not typed_preview:
            approximation["mapping_scope"] = "heuristic_material_fallback"
            reasons.append("Preview uses recognizable saved material properties only; "
                           "no verified shader or runtime effect reproduction")
            if render_queue is not None and render_queue >= 3000:
                approximation["surface_preview"] = "opaque_placeholder"
                reasons.append("Opaque placeholder; authored render queue alone does not establish source opacity")
        if obsolete:
            approximation["ignored_obsolete_slots"] = sorted(obsolete)
        terrain_layer = wz_terrain and shader_recipe in {"wzterrain-forward-v1", "wzterrain-night-forward-v1"}
        core_emission = wz_core_war and shader_recipe in {
            "wzcorewar-forward-v1", "wzcorewar-nofog-forward-v1", "wzcorewar-ao-forward-v1",
        }
        if terrain_layer or vertex_terrain or core_emission or surface:
            approximation["reviewed_forward_pass"] = shader_recipe
            reasons.append("Texture sampling follows the reviewed D3D11 pass. "
                           "Unity lighting and runtime appearance require review")
        if shader_recipe == "wzblink-v1":
            reasons.append("Emission shows peak intensity. Unity time-dependent blinking is omitted")
        if shader_recipe in {"wzwind-v1", "wzwind-both-v1"}:
            reasons.append("The preview uses the source mesh without runtime wind")
        if surface and surface.ao:
            reasons.append("Cubemap reflections and global environment lighting require Unity runtime evidence")
        if vertex_color:
            approximation["vertex_color"] = "UnityColor"
        if vertex_terrain:
            reasons.append("Runtime reflection probes in the terrain vertex-color pass require Unity evidence")
        if wz_terrain and not vertex_terrain and "_SecondTex" in active:
            if terrain_layer:
                binding = resolve_texture("_SecondTex", "packed")
                if not binding:
                    raise Hold(f"Material {label!r}: missing _SecondTex for the reviewed terrain pass")
                layer = {"texture_slot": "_SecondTex", "uv_map": "UV2", "channel": "red", "operation": "multiply",
                         "texture": compose_uv(binding, textures.get("_texcoord3"))}
                approximation["layer"] = {key: value for key, value in layer.items() if key != "texture"}
                mapped.add("_SecondTex")
            else:
                reasons.append("WzTerrain _SecondTex layer blending and UV selection are unverified")
        ao_slot = "_AOTexture" if surface and surface.ao else (
            "_AO" if wz_core_war and shader_recipe == "wzcorewar-ao-forward-v1" else None
        )
        if ao_slot in active:
            intensity = combined.get("_AOIntensity")
            if intensity is not None and intensity > 0 and texture_slot in active:
                binding = resolve_texture(ao_slot, "packed")
                if not binding:
                    raise Hold(f"Material {label!r}: missing {ao_slot} for the reviewed ambient occlusion pass")
                layer = {"texture_slot": ao_slot, "uv_map": "UV1", "channel": "red", "operation": "multiply",
                         "exponent": intensity, "texture": compose_uv(binding, textures.get("_texcoord2"))}
                approximation["layer"] = {key: value for key, value in layer.items() if key != "texture"}
                mapped.add(ao_slot)
            else:
                reasons.append("Reviewed AO mapping requires a base image and positive _AOIntensity")
        custom_emission = wz_core_war or (surface and surface.emission)
        use_emission = surface.emission if surface else (
            core_emission or (not supported and not wz_core_war) or "_EMISSION" in keywords
        )
        if not unlit and not wz_terrain and use_emission:
            glow = resolve_property(label, "emission tint", ("_EmisColor",) if custom_emission else EMISSION_COLOR, colors)
            if glow and (any(colors[glow][:3]) or custom_emission and "_EmissivieTexture" in active):
                # URP Lit samples the already-resolved HDR _EmissionColor.
                # Its Inspector intensity controls do not multiply it in the shader.
                strength = None if shader == URP_LIT else resolve_property(
                    label, "emission strength",
                    ("_EmissiveIntensity",) if custom_emission else EMISSION_STRENGTH, combined,
                )
                emission_slot = resolve_property(label, "emission texture",
                                                 ("_EmissivieTexture",) if custom_emission else EMISSION_TEXTURE, active)
                if custom_emission and (not strength or not emission_slot):
                    reasons.append(f"{shader.rsplit('/', 1)[-1]} emission requires the saved intensity and texture")
                else:
                    # In this RGB preview, alpha is not connected. Keep it from
                    # dimming the sampled color via Blender's straight-alpha handling.
                    # The packed image variant preserves source bytes and color space.
                    rgb_only = custom_emission or (shader in PBR_VARIANTS and emission_slot == "_EmissionMap")
                    usage = "packed" if rgb_only else "color"
                    emitter = {
                        "color": colors[glow], "strength": combined.get(strength, 1),
                        "texture": pbr_texture(emission_slot, usage) if emission_slot else None,
                    }
                    if surface:
                        emitter["texture"] = surface_uv(surface, emitter["texture"], textures)
                    elif core_emission:
                        emitter["texture"] = compose_uv(emitter["texture"], textures.get("_texcoord"))
                    approximation["emission"] = {"color_property": glow, "texture_slot": emission_slot,
                                                  "strength_property": strength}
                    if rgb_only:
                        approximation["emission"]["preview_texture_alpha"] = "not_sampled"
                    mapped.add(emission_slot)
        normal_slot = None
        if shader in PBR_VARIANTS and "_NORMALMAP" in keywords and "_BumpMap" in active:
            normal_slot = "_BumpMap"
        elif not supported and not typed_preview:
            normal_slot = resolve_property(label, "normal texture", NORMAL_TEXTURE, active)
        if normal_slot:
            binding = pbr_texture(normal_slot, "normal")
            if binding:
                strength = combined.get("_BumpScale", combined.get("_NormalScale", 1.0))
                normal = {"texture": binding, "strength": strength}
                approximation["normal"] = {"texture_slot": normal_slot, "strength": strength,
                                           "flip_green": binding["flip_green"]}
                mapped.add(normal_slot)
            else:
                reasons.append("Normal texture lacks verified authored tangent-space encoding")

    # Unity samples albedo RGB independently of alpha for the mapped
    # shaders. Blender's straight-alpha sampling can destroy RGB beneath
    # zero alpha, including when the same alpha is used for a data channel.
    # Use the byte-preserving, channel-independent variant; cutout and
    # smoothness may still read its original Alpha output explicitly.
    packed_preview = wz_core_war or wz_terrain or surface
    if texture_slot in active:
        base = (resolve_texture(texture_slot, "packed") if supported or packed_preview
                else resolve_texture(texture_slot))
    else:
        base = None
    if approximation and packed_preview and base and not (surface and surface.cutout):
        approximation["base_texture_alpha"] = "not_sampled"
    if surface and base:
        base = surface_uv(surface, base, textures)
    elif approximation and approximation.get("reviewed_forward_pass"):
        base = compose_uv(base, textures.get("_texcoord3" if vertex_terrain else "_texcoord"))
    tint = colors.get(color_slot, WHITE)
    opacity = cutout_opacity(shader, combined, keywords, base, tint)
    if surface and surface.cutout:
        opacity = surface_cutout(surface, label, combined, tint, base)
    if surface and surface.clamp:
        if "_LambertWrapHack" not in combined:
            raise Hold(f"Material {label!r}: reviewed pass requires saved _LambertWrapHack")
        approximation["diffuse_clamp"] = {"scale": combined["_LambertWrapHack"], "min": .1, "max": 3.}
    if approximation:
        if opacity:
            approximation["opacity"] = {"mode": "cutout", "cutoff": opacity["cutoff"],
                                        "texture_slot": texture_slot if opacity["texture_alpha"] else None,
                                        "color_property": color_slot if color_slot in colors else None}
        elif not surface and (tint[3] != 1 or any("ALPHA" in key or "TRANSPARENT" in key for key in keywords)
              or any(combined.get(key, 0) for key in ("_Mode", "_AlphaClip", "_Surface"))
              or render_queue is not None and render_queue >= 2450):
            reasons.append("Source opacity mode is outside the verified cutout mapping")
        if nonmetallic_workflow:
            # URP Lit's specular BRDF does not read _Metallic. The Blender
            # preview uses a neutral non-metallic fallback, not converted specular.
            reasons.append("URP Lit specular workflow is not mapped; using a non-metallic preview")
        metallic_map, smoothness_map = map_pbr(shader, active, combined, keywords, base, pbr_texture)
        if metallic_map:
            mapped.add("_MetallicGlossMap")
            approximation["metallic"] = {"texture_slot": "_MetallicGlossMap", "channel": "red"}
        if smoothness_map:
            approximation["roughness"] = {
                "texture_slot": texture_slot if smoothness_map["source"] == "base" else "_MetallicGlossMap",
                "channel": "alpha", "scale_property": smoothness_map["scale_property"],
                "scale": smoothness_map["scale"],
            }
        unmapped = sorted(active.keys() - mapped - obsolete)
        approximation["unmapped_texture_slots"] = unmapped
        if approximation.get("reviewed_forward_pass") and extra:
            reasons.remove(f"Additional source slots: {', '.join(sorted(extra))}")
            if unmapped:
                reasons.append(f"Unmapped source slots: {', '.join(unmapped)}")

    retained = {}
    if approximation:
        failures = {}
        for slot in sorted(active.keys() - mapped):
            try:
                binding = resolve_texture(slot, "packed")
                if not binding:
                    raise Hold("No verified decoded image")
                retained[slot] = binding
            except Exception as exc:
                failures[slot] = error_text(exc)
        approximation["retained_texture_slots"] = sorted(retained)
        approximation["unretained_texture_slots"] = failures

    if typed_preview:
        # These shaders do not declare the saved Standard material scalars.
        smoothness = 0.5
    elif shader in PBR_VARIANTS:
        smoothness = combined.get(PBR_VARIANTS[shader][1], 0.5)
    else:
        smoothness = combined.get("_Smoothness", combined.get("_Glossiness", 0.5))
    return {
        "id": material_id, "name": label, "shader": shader, "shader_id": shader_id, "unlit": unlit,
        "base": base,
        "tint": tint, "metallic": 0 if typed_preview or nonmetallic_workflow else combined.get("_Metallic", 0),
        "roughness": 1 - smoothness,
        "emission": emitter, "normal": normal, "metallic_map": metallic_map,
        **({"layer": layer} if layer else {}),
        **({"vertex_color": "UnityColor"} if vertex_color else {}),
        **({"uv_map": "UV2"} if vertex_terrain else {}),
        **({"diffuse_clamp": approximation["diffuse_clamp"]} if surface and surface.clamp else {}),
        "smoothness_map": smoothness_map,
        "opacity": opacity,
        "cull": cull,
        "approximation": approximation, "retained_textures": retained,
        "original": {"floats": floats, "ints": ints, "colors": colors, "keywords": keywords,
                     "texture_slots": textures, "render_queue": render_queue},
    }


def material_checks(materials):
    """Required proof for actual planned bindings, including exact materials."""
    labels = {"emission": "emission_mapping", "normal": "normal_mapping",
              "diffuse_clamp": "diffuse_clamp_mapping",
              "layer": "surface_layer_mapping", "vertex_color": "vertex_color_mapping",
              "metallic_map": "metallic_red_channel", "smoothness_map": "smoothness_alpha_channel",
              "opacity": "opacity_mapping", "retained_textures": "unmapped_source_textures"}
    return [check for key, check in labels.items() if any(mat.get(key) for mat in materials.values())]


def material_approximations(materials):
    return [
        {"material": item["name"], "shader": item["shader"], **item["approximation"]}
        for item in materials.values() if item["approximation"]
    ]
