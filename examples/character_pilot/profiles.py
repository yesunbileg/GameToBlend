"""Narrow profiles for two specific serialized candidates, not name search."""
BUNDLES = "mognol/StreamingAssets/Standalone/Bundles/"
BASE = "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb"
CITY = "d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf"
REGION = "845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec"
SPRINGFIELD = "3b96e90072266f182c0fe4b362c81fec5d5f02091272939afe6686b8a98f7dc2"
ALDA = "d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2"
LEGACY_PACKAGE = "50e40ab6e0b8cf0bb51d51d0e35ce9f9f9a106775703b5d58e9041f0ff13b1af"
CLIP = -6228981631371845295
PROFILES = {
    "genericman-a": {
        "action_profile": "GenericMan_A_RIG",
        "filename": "GenericMan-A-Source-Walk.blend",
        "bundles": {"base": BASE, "basecityofsun": CITY, "basespringfield": REGION, "aldaengine": ALDA},
        "bundle": "basecityofsun", "member": "CAB-6c8ca290717211f4e29460929bba8cb9",
        "root": -750620414108137809, "transform": -1808023899132302137,
        "root_sha": "4fdfba7cfb69a1bd742db0964b60467cc46d801b315c18e9b81ce00aed01545d",
        "transform_sha": "09b5b5e0c43e3d1637eed38c9240bec5e579ac79e9d5bbcd62e28a557d3ec5e3",
        "asset": "55e933e20e04d3f845707471", "main_animator": -6605347065447170739, "other_animators": {},
        "renderers": {
            6078151150677369583: (3315, 1960, 26, True, -2243208199434059662, 7),
            7093301148379970586: (324, 120, 0, True, -2243208199434059662, 0),
            -3599934489235736250: (209, 114, 0, True, 6713345880020016182, 0),
        },
        "shadow": (2260851172674192347, -8020866433159059321, -5313991341510649992),
        "palette_material_pid": -2243208199434059662, "pack_count": 1,
    },
    "ruby-springfield": {
        "action_profile": "Ruby Springfield",
        "filename": "Ruby-Springfield-Source-Walk.blend",
        "bundles": {"base": BASE, "basespringfield": REGION, "aldaengine": ALDA, "springfield": SPRINGFIELD},
        "bundle": "springfield", "member": "BuildPlayer-Springfield",
        "scene_members": {"BuildPlayer-Springfield", "BuildPlayer-Springfield.sharedAssets"},
        "root": 2401, "transform": 10316,
        "root_sha": "1f10558eb57ee84c6d43191f4f8902018adea623d9af5630cb4a475ff96a3add",
        "transform_sha": "5e8650c1a07f7de15bd50e5c5ebed806fddb011941574b851ceb7e81ec204ea5",
        "asset": "7312f7f8057fe1f17440c92b", "main_animator": 20905,
        "other_animators": {20968: "43c4a251001306b81b67b2f5fea81c66a08c38bdc221659c18b3bd729c7395c8",
                            21028: "d521db47dd8a3b274df906d820dd9068921e8d5318f38b7fdd9162d00024beb3"},
        "renderers": {
            21364: (7367, 2868, 25, True, 6713345880020016182, 7),
            21365: (2511, 2868, 25, False, 6713345880020016182, 7),
            15583: (284, 154, 0, True, 3635747343032837672, 0),
            15471: (288, 160, 0, True, 3635747343032837672, 0),
            15494: (293, 144, 0, True, 3635747343032837672, 0),
        },
        "shadow": (14111, 3899, 8160),
        "shadow_sha": "bfacf3c78c65e171e1e486c3b3c3d961343529e30af176017546507783fc2561",
        "ancestors": (6768, 6870, 7101, 7015, 7088), "pack_count": 3,
    },
}
