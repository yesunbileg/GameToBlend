import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.compare_effect_reference import GEOMETRY_TOLERANCE, IncompleteCapture, compare


def synthetic(effect):
    geometry = [
        {"position": [0, 1, 2], "width": 0.1},
        {"position": [1, 2, 3], "width": 0.2},
    ]
    if effect == "particle":
        for item, identity in zip(geometry, ("a", "b")):
            item["id"] = identity
    unity = {
        "engine": "unity",
        "effect": effect,
        "fixture_id": "synthetic",
        "emitter_motion_id": "scripted_motion_v1",
        "seed": 7,
        "coordinate_system": "world_xyz_m",
        "step_seconds": 0.25,
        "sample_ticks": [0, 2, 4],
        "samples": [
            {"tick": 0, "time_seconds": 0, "items": []},
            {"tick": 2, "time_seconds": 0.5, "items": geometry},
            {"tick": 4, "time_seconds": 1, "items": []},
        ],
    }
    blender = copy.deepcopy(unity)
    blender["engine"] = "blender"
    return unity, blender


class ComparisonTests(unittest.TestCase):
    def test_particle_keyed_match_with_tolerance(self):
        unity, blender = synthetic("particle")
        items = blender["samples"][1]["items"]
        items.reverse()
        items[0]["position"][1] += GEOMETRY_TOLERANCE / 2
        self.assertEqual(compare(unity, blender), [])

    def test_particle_missing_ids_and_differences_in_geometry(self):
        unity, blender = synthetic("particle")
        particles = blender["samples"][1]["items"]
        particles.pop()
        particles[0]["position"][1] += 0.01
        particles[0]["width"] = 0.4
        report = "\n".join(compare(unity, blender))
        self.assertIn("particle IDs: missing ['b']", report)
        self.assertIn("item 'a', y", report)
        self.assertIn("item 'a', width", report)

    def test_empty_candidate_is_mismatch_not_a_match(self):
        unity, blender = synthetic("particle")
        blender["samples"][1]["items"] = []
        self.assertIn("particle IDs: missing ['a', 'b']", compare(unity, blender)[0])

    def test_trail_is_ordered_and_counts_points(self):
        unity, blender = synthetic("trail")
        self.assertEqual(compare(unity, blender), [])
        points = blender["samples"][1]["items"]
        points.reverse()
        self.assertIn("item 0, width", "\n".join(compare(unity, blender)))
        points.pop()
        self.assertIn("trail point indices: missing [1]", compare(unity, blender)[0])

    def test_capture_contract_rejects_incompatible_metadata(self):
        for field, value in {
            "engine": "unity", "seed": 5, "fixture_id": "different",
            "emitter_motion_id": "different_motion", "coordinate_system": "local_xyz_m",
        }.items():
            with self.subTest(field=field):
                unity, blender = synthetic("trail")
                blender[field] = value
                with self.assertRaisesRegex(IncompleteCapture, field):
                    compare(unity, blender)

    def test_rejects_sample_schedule_changes_even_when_samples_fit_new_step(self):
        unity, blender = synthetic("particle")
        blender["sample_ticks"] = [0, 4, 8]
        blender["step_seconds"] = 0.125
        for tick, sample in zip(blender["sample_ticks"], blender["samples"]):
            sample["tick"] = tick
        with self.assertRaisesRegex(IncompleteCapture, "sample_ticks"):
            compare(unity, blender)

    def test_rejects_incomplete_timing_or_geometry(self):
        mutations = (
            ("samples", lambda rows: rows.pop()),
            ("time_seconds", lambda rows: rows[1].update(time_seconds=0.55)),
            ("width", lambda rows: rows[1]["items"][0].pop("width")),
            ("position", lambda rows: rows[1]["items"][0].update(position=[0, float("nan"), 2])),
            ("id", lambda rows: rows[1]["items"][1].update(id="a")),
        )
        for field, mutate in mutations:
            with self.subTest(field=field):
                unity, blender = synthetic("particle")
                mutate(blender["samples"])
                with self.assertRaisesRegex(IncompleteCapture, field):
                    compare(unity, blender)

    def test_rejects_empty_reference(self):
        unity, blender = synthetic("trail")
        unity["samples"][1]["items"].pop()
        with self.assertRaisesRegex(IncompleteCapture, "two points"):
            compare(unity, blender)

    def test_cli_exit_codes_and_untrusted_provenance_disclaimer(self):
        unity, blender = synthetic("particle")
        cli = Path(__file__).resolve().parents[1] / "scripts" / "compare_effect_reference.py"
        with tempfile.TemporaryDirectory() as parent:
            paths = [Path(parent) / f"{engine}.json" for engine in ("unity", "blender")]

            def run(candidate):
                paths[0].write_text(json.dumps(unity), encoding="utf-8")
                paths[1].write_text(candidate, encoding="utf-8")
                return subprocess.run([sys.executable, cli, *paths], capture_output=True, text=True)

            match = run(json.dumps(blender))
            self.assertEqual(match.returncode, 0, match.stderr)
            self.assertIn("provenance", match.stdout)
            blender["samples"][1]["items"][1]["width"] = 0.6
            mismatch = run(json.dumps(blender))
            self.assertEqual(mismatch.returncode, 1, mismatch.stderr)
            self.assertIn("width", mismatch.stdout)
            invalid = run('{"engine":"unity","engine":"blender"}')
            self.assertEqual(invalid.returncode, 2, invalid.stdout)
            self.assertIn("a single JSON field", invalid.stderr)


if __name__ == "__main__":
    unittest.main()
