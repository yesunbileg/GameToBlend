"""Static surface inputs from reviewed Unity 2019.4.26f1 D3D11 passes."""

from dataclasses import dataclass

from .common import Hold


@dataclass(frozen=True)
class Surface:
    name: str
    tint: str
    cull: str = "Back"
    unlit: bool = False
    textured: bool = True
    vertex_color: bool = False
    cutout: bool = False
    emission: bool = False
    ao: bool = False
    clamp: bool = False
    coordinates: str = "composed"

    def properties(self):
        props = {self.tint: 0}
        if self.textured:
            props["_MainTex"] = 4
        if self.cutout:
            props["_Cutoff"] = 2 if self.coordinates == "composed" else 3
        if self.emission:
            props.update(_EmissivieTexture=4, _EmisColor=0, _EmissiveIntensity=3)
        if self.ao:
            props.update(_AOTexture=4, _AOIntensity=3)
        if self.clamp:
            props["_LambertWrapHack"] = 2
        return props


# Match the whole serialized Shader, including the render state. Two wind
# shaders share a display name and a fragment equation but differ in culling.
_CUTOUT = "Custom/Standalone/WzCoreDiffuseCutout"
_UNLIT = "Custom/Standalone/UnlitColor"
_REFLECTIVE = "Custom/Standalone/WzGunshineEmissiveAO"
SURFACES = {
    "wzdiffuse-v1": Surface("Custom/Standalone/WzDiffuse", "_StandaloneColor"),
    "wzcutout-v1": Surface(_CUTOUT, "_StandaloneColor", cutout=True),
    "wzcutout-both-v1": Surface(_CUTOUT + "CullOff", "_StandaloneColor", "Off", cutout=True),
    "wzwind-v1": Surface(_CUTOUT + "Wind", "_StandaloneColor", cutout=True),
    "wzwind-both-v1": Surface(_CUTOUT + "Wind", "_StandaloneColor", "Off", cutout=True),
    "wzplant-v1": Surface("Custom/Standalone/WzPlant", "_TintColor", emission=True),
    "wzblink-v1": Surface("Custom/Standalone/WzCoreWarBlinking", "_StandaloneColor", emission=True),
    "wzreflect-v1": Surface(_REFLECTIVE, "_TintColorHack", emission=True, ao=True),
    "clamped-diffuse-v1": Surface("Custom/Standalone/DiffuseShadowClamping", "_TintColorHack", clamp=True),
    "diffuse-cutout-v1": Surface("Custom/Core/DiffuseCutout", "_TintColor", cutout=True, coordinates="scaled"),
    "diffuse-emission-v1": Surface("Custom/Core/DiffuseEmissive", "_TintColor", emission=True, coordinates="scaled"),
    "unlit-color-v1": Surface(_UNLIT, "_Color", unlit=True, textured=False),
    "unlit-nofog-v1": Surface(_UNLIT + "NoFog", "_Color", unlit=True, textured=False),
    "unlit-vertex-v1": Surface("Custom/Standalone/UnlitTextureVertexColorCullOff", "_Color", "Off",
                               unlit=True, vertex_color=True),
    "unlit-cutout-v1": Surface("Custom/UnlitTextureCutout", "_Color", unlit=True, cutout=True, coordinates="raw"),
    "unlit-fx-cutout-v1": Surface("Custom/Effects/UnlitTextureCutout", "_Color", unlit=True, cutout=True,
                                  coordinates="raw"),
}
SURFACE_PROPERTIES = {rule.name: rule.properties() for rule in SURFACES.values()}
_DIGESTS = {
    "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143": "wzdiffuse-v1",
    "5d65eb671501b2543dbb7cf18427d14e3e91691309e90924260a9b69db6950d0": "wzcutout-v1",
    "33df773300952baec9c1543a3cce282262c8f69a938424ee661fb90027c91a53": "wzcutout-both-v1",
    "872636f11f8f8e9abea5812bac2ce418bb9cee844a791977efec802107ca4494": "wzwind-both-v1",
    "8864f18c17fbae7c9af7db66f03dc8efebc412fbc387f09c1a2352db99fce002": "wzwind-v1",
    "9fb0e88d14dc0f86ef45d4f8a528ccc128e19de9ba061aee218bde790375e3c1": "wzplant-v1",
    "00ca135e95b257b3c44e18410ce99a3b378ba31688b1eb9d6dccd2a68256a754": "wzblink-v1",
    "f7a5f72fee4c4a543401e0a55612ca1997a1d17c8158f38d532b72947bb6b051": "wzreflect-v1",
    "d42d33e7e3d4d86d7ef5d0b7c202d9593d65c8403c2c878c713ec4758e8a679f": "wzreflect-v1",
    "4f36bb1446bfe49c86dbde5e8768ca7c6474dfba26353302ab93616cb89721ac": "clamped-diffuse-v1",
    "08bb049af644b34742befdf3f0b5474c1426c257bdfada697cb58869025a7a30": "diffuse-cutout-v1",
    "bad2d948fa0a59d9b9eaca100a0b7183dfc87b1a5b622f99820be7547c69409c": "diffuse-emission-v1",
    "e921ac304364b2aa2e7f49d65fcf39c6a68934143553165bd5fc02ec81c58aaf": "unlit-color-v1",
    "f73bcc6b7a44cfbb9ec73df22adb560bb6751a456af3144603c8e0c58ca28072": "unlit-nofog-v1",
    "cc86df2ac60df2c53c7680c8508890a05073b6c854f7e59949549f4078080b3e": "unlit-vertex-v1",
    "8310f64f35eaa213ce451a2f68a446a6d340eb572eff189557f603427d80a04d": "unlit-cutout-v1",
    "f5763a2bfb83fd9de6e9a4aaec8ac5e9347a6aa8a84502aca00a3a696f8076fd": "unlit-fx-cutout-v1",
}
SURFACE_PASSES = {(SURFACES[key].name, digest): key for digest, key in _DIGESTS.items()}


def surface_uv(surface, binding, textures):
    if surface.coordinates == "raw":
        return binding | {"scale": [1, 1], "offset": [0, 0]}
    if surface.coordinates == "scaled":
        # Both samples use (UV0 * _MainTex_ST.xy + _MainTex_ST.zw) * _MainTex_ST.xy.
        base = textures["_MainTex"]
        scale = base["scale"]
        return binding | {"scale": [v * v for v in scale],
                          "offset": [v * s for v, s in zip(base["offset"], scale, strict=True)]}
    return compose_uv(binding, textures.get("_texcoord"))


def surface_cutout(surface, label, properties, tint, base):
    cutoff = properties.get("_Cutoff")
    # Only these raw-UV unlit passes multiply sampled alpha by the tint before clipping.
    alpha = tint[3] if surface.unlit else 1.
    if not base or not base.get("alpha_from_input", True) or cutoff is None or not (0 <= cutoff <= 1 and 0 <= alpha <= 1):
        raise Hold(f"Material {label!r}: cutout requires a source alpha texture and valid _Cutoff and alpha values")
    return {"texture_alpha": True, "tint_alpha": alpha, "cutoff": cutoff}


def compose_uv(binding, coordinate):
    # Unity first maps the mesh UV by a UV property, then applies the texture ST.
    if coordinate is None or binding is None:
        return binding
    return binding | {
        "scale": [a * b for a, b in zip(binding["scale"], coordinate["scale"], strict=True)],
        "offset": [a + scale * b for a, scale, b in
                   zip(binding["offset"], binding["scale"], coordinate["offset"], strict=True)],
    }
