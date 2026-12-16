"""Pinned renderer-material scope and inactive-keyword checks."""
import unittest

from adapters.blender import proof_static as proof
from adapters.blender.material_census import inspect_rule


class ReviewedProfiles(unittest.TestCase):
    def test_ao_exact_exponent_and_bc7_only(self):
        self.assertEqual(len(proof.AO_RECIPES), 5)
        self.assertEqual(sorted(p for p, _ in proof.AO_RECIPES.values()),
                         [1., 1., 1., 1.149999976158142, 1.149999976158142])
        self.assertEqual(len({t for _, t in proof.AO_RECIPES.values()}), 5)

    def test_emission_exact_role_and_strength(self):
        src = proof
        roles = {"_MainTex": src.TINT_MAIN, src.EMISSION_PROPERTY: src.AO_GLOW, "_texcoord": None}
        props = dict(colors={"_StandaloneColor": [.53, .53, .53, 1.], "_EmisColor": src.TINT_COLOR[:]},
                     floats={"_EmissiveIntensity": src.TINT_STRENGTH}, keywords=src._CORE_KEYWORDS,
                     disabled_passes=[], render_queue=-1)
        maps = [dict(property=k, texture_id=v, file_id=0, type="texture",
                     scale=[1, 1], offset=[0, 0]) for k, v in roles.items()]

        def rule():
            return inspect_rule(src.CORE_SHADER, src.TINT_MATERIAL, props, maps)[0]

        self.assertEqual(rule(), "wzcorewar-tint-v2")
        maps[0]["texture_id"] = src.AO_BASE
        self.assertIsNone(rule())
        maps[0]["texture_id"] = src.TINT_MAIN
        props["colors"]["_EmisColor"] = [1., 1., 1., 1.]
        self.assertIsNone(rule())
        props["colors"]["_EmisColor"] = src.TINT_COLOR[:]
        props["floats"]["_EmissiveIntensity"] = 1.
        self.assertIsNone(rule())

    def test_not_general_keyword_support(self):
        self.assertEqual(inspect_rule(proof._WZ_DIFFUSE, proof.PREFAB_MATERIAL,
                                      {"keywords": proof._CORE_KEYWORDS}, []),
                         (None, "shader_keywords"))
        self.assertEqual(len(proof.PREFAB_IDS), 6)
