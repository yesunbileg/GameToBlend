"""Neutral classification must not equate zero chroma with a bad export."""
from pathlib import Path
import tempfile
import unittest

from examples.material_pilot import neutral_v2 as audit


class NeutralReview(unittest.TestCase):
    def test_conversion_and_missing_evidence_are_not_source_neutral(self):
        row = dict(uv_centroids=12, chromatic=0, backface_culled=True,
                   tint=[.5]*3, max_linear_rgb_error=1.e-7,
                   emission=dict(nonzero_centroids=0, max_linear_rgb_error=1.e-7, control_peak=1.8))
        source = dict(uv_centroids=12, chromatic=0, nonzero_emission=0, tint=[.5]*3)
        self.assertEqual(audit.classify(source, row), "SOURCE_NEUTRAL")
        for changed in (dict(source, chromatic=1), dict(source, nonzero_emission=1)):
            self.assertEqual(audit.classify(changed, row), "CONVERSION_ERROR")
        for changed in (dict(row, tint=None), dict(row, emission=None), dict(row, uv_centroids=0)):
            self.assertEqual(audit.classify(source, changed), "INSUFFICIENT_EVIDENCE")
        self.assertEqual(audit.classify(source, dict(row, max_linear_rgb_error=1.e-5)), "CONVERSION_ERROR")

    def test_uv_corners_not_just_vertex_positions(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = Path(tmp) / "mesh.obj"
            obj.write_text("vt 0 1\nvt 1 1\nvt 0 0\nf 3/2/3 1/2/1 2/3/2\n")
            with self.assertRaises(ValueError):
                audit.centers(obj)
            obj.write_text("vt 0 1\nvt 1 1\nvt 0 0\nf 3/3/3 1/1/1 2/2/2\n")
            x, y = audit.centers(obj)[0]
            self.assertAlmostEqual(x, 1/3)
            self.assertAlmostEqual(y, 2/3)
