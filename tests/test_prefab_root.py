"""Regression controls for the tiny, non-identity authored prefab basis."""
import unittest
from adapters.blender import prefab_root as root


class PrefabBasis(unittest.TestCase):
    def setUp(self):
        self.src = dict(position=[-0., 0., 0.], rotation=[2.1855694143368964e-08, 0., -0., 1.],
                        scale=[1., 1., 1.], transform_id=root.ID)

    def test_signed_quaternion_and_world_corner(self):
        pos, quat, scale = root.basis(self.src)
        self.assertEqual(pos, (0., 0., 0.))
        self.assertEqual(quat, (1., -2.1855694143368964e-08, 0., 0.))
        self.assertEqual(scale, (1., 1., 1.))
        world = root.world(self.src, [0., 1., 0.])
        self.assertAlmostEqual(world[2], -4.371138828673793e-08, places=15)

    def test_identity_substitution_not_within_tolerance(self):
        for field, value in (("rotation", [0., 0., 0., 1.]), ("rotation", [-2.1855694143368964e-08, 0., 0., -1.]),
                             ("transform_id", "a"*64), ("scale", [True, 1., 1.])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                root.basis(dict(self.src, **{field: value}))
