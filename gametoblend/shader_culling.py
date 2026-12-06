"""Read only the native serialized evidence needed for URP Lit culling."""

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


def urp_lit_shader_cull_default(parsed):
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
    for subshader in getattr(parsed, "m_SubShaders", None) or ():
        for shader_pass in getattr(subshader, "m_Passes", None) or ():
            state = getattr(shader_pass, "m_State", None)
            modes = _light_modes(getattr(state, "m_Tags", None))
            modes.update(_light_modes(getattr(shader_pass, "m_Tags", None)))
            relevant = modes & _URP_COLOR_LIGHT_MODES
            if modes and not relevant:
                continue
            # URP can also draw untagged passes as SRPDefaultUnlit. They
            # cannot establish URP identity but must not contradict it.
            binding = getattr(getattr(state, "culling", None), "name", None)
            if not isinstance(binding, str):
                binding = getattr(binding, "name", None)  # Unity FastPropertyName
            if len(modes) > 1 or getattr(shader_pass, "m_Type", None) != _NORMAL_PASS or binding != "_Cull":
                return None
            verified |= bool(relevant)
    return int(default) if verified else None
