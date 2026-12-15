"""A face-constant authored UV2 palette is never a replacement for mesh UVs."""
import math
import unittest

from awake_palette_a import palette_points, require_identity_st

PALETTE = [[i / 16, 1 - i / 16, .25, 1.] for i in range(16)]


class PaletteGate(unittest.TestCase):
    def test_two_source_bins_have_separate_four_float_values(self):
        uv = [[.05, .1], [.12, .04], [.18, .20], [.55, .80], [.69, .90], [.59,.96]]
        colors, cells = palette_points(uv,[[0,1,2],[3,4,5]], PALETTE)
        self.assertEqual(cells,[0,11])
        self.assertEqual(colors, [PALETTE[0]]*3+[PALETTE[11]]*3)

    def test_crossing_face_is_not_interpolated_as_palette(self):
        with self.assertRaisesRegex(ValueError, "palette boundary"):
            palette_points([[.24,.01],[.25,.01],[.24,.12]],[[0,1,2]],PALETTE)

    def test_outside_uv2_is_not_silently_clamped(self):
        for x in (-.01,1,math.inf,math.nan):
            with self.subTest(x=x), self.assertRaisesRegex(ValueError, "UV2 domain"):
                palette_points([[x,.01],[.02,.01],[.02,.12]],[[0,1,2]],PALETTE)

    def test_bad_alpha_is_not_passed_to_the_color_node(self):
        palette=[p[:] for p in PALETTE]; palette[15][3]=.5
        with self.assertRaisesRegex(ValueError, "authored palette"):
            palette_points([[.01,.01],[.02,.01],[.02,.12]],[[0,1,2]],palette)

    def test_identity_st_only(self):
        ok={"_MainTex":dict(scale=[1,1],offset=[0,0]),
            "_texcoord":dict(scale=[1,1],offset=[0,0]),
            "_texcoord3":dict(scale=[1,1],offset=[0,0])}
        require_identity_st(ok)
        ok["_texcoord3"]["scale"][1]=.5
        with self.assertRaisesRegex(ValueError, "_texcoord3"):
            require_identity_st(ok)


if __name__ == "__main__":
    unittest.main()
