import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("rusty_gate", ROOT / "examples/rusty/source_stage.py")
pilot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pilot)


class OrphanWeights(unittest.TestCase):
    def test_only_exact_inert_metadata_is_accepted(self):
        self.assertTrue(pilot.inert_weights([0.] * 7, [[], [], [], []]))

    def test_nonzero_or_changed_count_is_not_inert(self):
        for value in ([], [0.] * 6, [0.] * 6 + [.1], [0.] * 6 + [float("nan")], [False] * 7):
            with self.subTest(value=value):
                self.assertFalse(pilot.inert_weights(value, [[], [], [], []]))

    def test_any_target_data_is_not_inert(self):
        for i in range(4):
            groups = [[], [], [], []]
            groups[i].append(0)
            with self.subTest(array=i):
                self.assertFalse(pilot.inert_weights([0.] * 7, groups))
        self.assertFalse(pilot.inert_weights([0.] * 7, [[], [], None, []]))
