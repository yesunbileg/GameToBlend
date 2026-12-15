"""Frozen source slot contract: a hidden copy or a wrong atlas is not proof."""
from copy import deepcopy
from pathlib import Path
import json
import os
import unittest

# First run: a real legacy probe expects only Mask_F and the *hidden* LOD1.
# Load no game/player, and reproduce that rejection as a negative control.
from rusty_material_contract import verify_plan

STAGE = os.environ.get("GDATB_RUSTY_STAGE")
ORACLE = os.environ.get("GDATB_RUSTY_GEOMETRY")


@unittest.skipUnless(STAGE and ORACLE, "provide a freshly checked Rusty stage and geometry oracle")
class MaterialPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(STAGE).resolve(strict=True)
        cls.baseline = json.loads((cls.root / "spec.json").read_bytes())
        cls.geometry = json.loads(Path(ORACLE).read_bytes())

    def setUp(self):
        self.spec = deepcopy(self.baseline)

    def test_legacy_missing_visible_body_is_rejected(self):
        # Earlier Package material-planning output omitted exactly this body.
        for n in self.spec["nodes"]:
            n["renderers"] = [r for r in n["renderers"] if r["id"] != "34d8f2f436c7f02f56d76117"]
        with self.assertRaisesRegex(ValueError, "missing exact LOD0"):
            verify_plan(self.spec, self.geometry, self.root)

    def complete_fixture(self):
        return next(r for n in self.spec["nodes"] for r in n["renderers"]
                    if r["id"] == "34d8f2f436c7f02f56d76117")

    def test_two_exact_slots_and_lod1_do_not_count_twice(self):
        self.complete_fixture()
        got = verify_plan(self.spec, self.geometry, self.root)
        self.assertEqual(got["visible_faces"], 2562)
        self.assertEqual(len(got["materials"]), 2)

    def test_color_mutation_is_rejected(self):
        self.complete_fixture()
        self.spec["materials"]["b8dc5b1f726626001d6e0318"]["tint"] = [1, 1, 1, 0]
        with self.assertRaisesRegex(ValueError, "authored tint"):
            verify_plan(self.spec, self.geometry, self.root)

    def test_swapped_atlas_is_rejected(self):
        self.complete_fixture()
        self.spec["materials"]["b8dc5b1f726626001d6e0318"]["base"]["image"] = "086708ba0a8e750242b85f5c-packed"
        with self.assertRaisesRegex(ValueError, "base-map identity"):
            verify_plan(self.spec, self.geometry, self.root)

    def test_face_cannot_fall_through_to_other_slot(self):
        body = self.complete_fixture()
        self.spec["meshes"][body["mesh"]]["slots"] = [1] + [0] * 2449
        with self.assertRaisesRegex(ValueError, "face-slot"):
            verify_plan(self.spec, self.geometry, self.root)

    def test_hidden_body_cannot_stand_in_for_lod0(self):
        body = self.complete_fixture()
        body["enabled"] = False
        with self.assertRaisesRegex(ValueError, "LOD visibility"):
            verify_plan(self.spec, self.geometry, self.root)

    def test_linear_upload_cannot_silently_replace_srgb(self):
        self.complete_fixture()
        self.spec["images"]["62413e2c8cb16d8b130e2da3-packed"]["color_space"] = 0
        with self.assertRaisesRegex(ValueError, "atlas settings"):
            verify_plan(self.spec, self.geometry, self.root)


if __name__ == "__main__":
    unittest.main()
