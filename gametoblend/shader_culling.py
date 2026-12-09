"""Read only the native serialized evidence needed for URP culling."""

# ShaderLab's SerializedPropertyType.Float, not a material saved-property slot.
_FLOAT_PROPERTY = 2
_NORMAL_PASS = 0
_CULL_MODES = {0: "Off", 1: "Front", 2: "Back"}
_URP_COLOR_LIGHT_MODES = {
    "UniversalForward", "UniversalForwardOnly", "UniversalGBuffer", "Universal2D", "SRPDefaultUnlit",
}


def cull_mode_name(value):
    """Validate Unity's numeric enum without accepting bools or strings."""
    return _CULL_MODES.get(value) if type(value) in {int, float} else None


def _light_modes(tag_map):
    return {value for key, value in (getattr(tag_map, "tags", None) or ()) if key == "LightMode"}


def _color_passes(parsed):
    for subshader in getattr(parsed, "m_SubShaders", None) or ():
        for shader_pass in getattr(subshader, "m_Passes", None) or ():
            state = getattr(shader_pass, "m_State", None)
            modes = _light_modes(getattr(state, "m_Tags", None))
            modes.update(_light_modes(getattr(shader_pass, "m_Tags", None)))
            if not modes or modes & _URP_COLOR_LIGHT_MODES:
                yield shader_pass, modes, getattr(state, "culling", None)


def _culling_binding(culling):
    binding = getattr(culling, "name", None)
    if not isinstance(binding, str):
        binding = getattr(binding, "name", None)  # Unity FastPropertyName
    return binding


def urp_override_conflicts(parsed, value):
    """Reject explicit overrides when identified color passes contradict them."""
    if cull_mode_name(value) is None:
        return False  # The material planner diagnoses invalid authored data.
    for shader_pass, _, culling in _color_passes(parsed):
        if getattr(shader_pass, "m_Type", None) != _NORMAL_PASS:
            continue  # Unknown pass metadata alone does not disprove the override.
        binding = _culling_binding(culling)
        if isinstance(binding, str) and binding not in {"", "_Cull"}:
            return True
        fixed = getattr(culling, "val", None)
        if binding == "" and cull_mode_name(fixed) is not None and fixed != value:
            return True
    return False


def urp_shader_cull_default(parsed, *, allow_untagged=False):
    """Return a numeric default only if serialized color passes bind _Cull.

    A property declaration alone does not show that a pass consumes it. A
    bound ShaderFloatValue's numeric field is not the property default, and
    a depth, shadow or meta pass cannot prove color-surface visibility.
    """
    properties = getattr(getattr(parsed, "m_PropInfo", None), "m_Props", None) or ()
    cull = [prop for prop in properties if getattr(prop, "m_Name", None) == "_Cull"]
    if len(cull) != 1 or getattr(cull[0], "m_Type", None) != _FLOAT_PROPERTY:
        return None
    default = getattr(cull[0], "m_DefValue_0_", None)
    if cull_mode_name(default) is None:
        return None

    verified = False
    for shader_pass, modes, culling in _color_passes(parsed):
        # URP can also draw untagged passes as SRPDefaultUnlit. They
        # prove the pass binding for the recognized URP Unlit shader;
        # Lit still requires a positively recognized color tag.
        if (len(modes) > 1 or getattr(shader_pass, "m_Type", None) != _NORMAL_PASS
                or _culling_binding(culling) != "_Cull"):
            return None
        verified |= bool(modes) or allow_untagged
    return int(default) if verified else None
