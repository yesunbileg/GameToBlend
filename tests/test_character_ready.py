"""Read-only character eligibility; public READY is a separate gate."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from game_direct_api import rig_complete as rc
from game_direct_api.character_ready import review_character, summarize_character
from tests.test_rig_receipt_v2 import changed, sample


class CharacterReady(unittest.TestCase):
    def test_valid_receipt_stays_preview_and_reports_remaining_scope(self):
        result = summarize_character(sample())
        self.assertEqual(result["status"], "PREVIEW")
        self.assertFalse(result["ready"])
        self.assertFalse(result["source_bound"])
        self.assertEqual(result["coverage"]["bones"], 1)
        self.assertEqual(result["coverage"]["skinned_vertices"], 3)
        self.assertEqual(result["coverage"]["action_links_verified"], 1)
        self.assertEqual(result["coverage"]["action_links_held"], 1)
        self.assertIn("held_controller_clips", result["missing"])
        self.assertIn("full_render_hierarchy", result["missing"])
        self.assertIn("approved_shader_scope", result["missing"])
        self.assertIn("final_isolated_relocation", result["missing"])

    def test_rejects_rehashed_incomplete_skin_and_fake_ready(self):
        doc = sample()
        for invalid in (
            changed(doc, ("checks", "append", "takes", 0, "checked_vertices"), 1),
            changed(doc, ("checks", "append", "removed_source_before_playback"), False),
            changed(doc, ("checks", "reopen", "packed"), 0),
            changed(doc, ("asset_tags",), ["READY"]),
            changed(doc, ("status",), "READY"),
        ):
            with self.assertRaises(ValueError):
                summarize_character(invalid)

    def test_does_not_accept_a_path_with_the_wrong_bytes(self):
        doc = sample()
        with TemporaryDirectory() as directory:
            path = Path(directory) / doc["file"]
            path.write_bytes(b"not the checked blend")
            with self.assertRaisesRegex(ValueError, "character artifact digest"):
                review_character(doc, source_packet=path, source_packet_sha256="a"*64, blend=path)
            self.assertEqual(path.read_bytes(), b"not the checked blend")

    def test_report_flags_cannot_close_an_unwitnessed_domain(self):
        doc = sample()
        doc["complete_scope"] = True
        doc["shader_parity"] = True
        result = summarize_character(doc)
        self.assertFalse(result["ready"])
        self.assertIn("approved_shader_scope", result["missing"])

    def test_reports_unsupported_native_motion_without_inventing_it(self):
        doc = sample()
        job = doc["exchange"]["job"]
        job["source_apply_root_motion"] = doc["player"]["source_apply_root_motion"] = True
        job["takes"][0]["loop_time"] = True
        doc["exchange"]["receipt"]["job_sha256"] = rc.v2.digest(job)
        doc["exchange"]["receipt"]["evidence"] = rc._evidence(doc)
        result = summarize_character(doc)
        self.assertIn("root_motion_replay", result["missing"])
        self.assertIn("loop_replay", result["missing"])
