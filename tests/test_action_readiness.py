"""Action readiness cannot inherit an existing PREVIEW's label."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from game_direct_api import dots_v2
from game_direct_api.action_readiness import assess_action, SOURCE_SCHEMA
from game_direct_api.rig_complete import _evidence
from tests.test_rig_receipt_v2 import sample


def independently_observed(doc):
    """Synthetic evidence in the format of the independent Player reader."""
    job = doc["exchange"]["job"]
    take = job["takes"][0]
    ids = doc["direct_ids"]
    clip = next(d for d in job["dependencies"] if d["role"] == "clip")
    layout = job["portable_actions"]["takes"][0]
    return dict(
        schema=SOURCE_SCHEMA, game_id=doc["game_id"], build_id=doc["build_id"],
        runtime_verified=False, packet_sha256=doc["dependency_sha256"],
        owner_id=doc["owner_id"], renderer_id=doc["renderer_id"],
        mesh_id=ids["mesh"][0], animator_id=ids["animator"][0], avatar_id=ids["avatar"][0],
        controller_id=ids["controller"][0], base_controller_id=None,
        controller_table_sha256=dots_v2.digest(job["controller_table"]),
        original_table_sha256=dots_v2.digest(job["original_table"]),
        clip_id=take["id"], clip_sha256=clip["sha256"], positions=take["positions"],
        fps=take["fps"], stop=take["stop"], times_sha256=dots_v2.digest(take["times"]),
        binding_sha256=take["binding_sha256"], layout_sha256=layout["layout_sha256"],
        controls_sha256=layout["controls_sha256"], sparse_sha256=layout["sparse_sha256"],
        scalars=take["scalars"], records=job["records"],
        joint_order_sha256=job["joint_order_sha256"], inverse_binds_sha256=job["inverse_binds_sha256"],
        vertex_records_sha256=job["vertex_records_sha256"], morph_sha256=job["morph_sha256"],
        source_apply_root_motion=False, loop_time=False, event_count=0, generic_root_transform=False,
        motion_float_curves=False, loop_blend=False, mirror=False,
    )


class ActionReadinessTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample()
        self.clip = self.doc["source_take"]
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / self.doc["file"]
        self.path.write_bytes(b"synthetic exact Blender file")
        seal = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.doc["sha256"] = self.doc["exchange"]["receipt"]["sha256"] = seal
        self.doc["swatches"]["sha256"] = seal
        self.doc["exchange"]["receipt"]["evidence"] = _evidence(self.doc)
        self.source = independently_observed(self.doc)

    def assess(self, source=None):
        return assess_action(self.doc, self.clip, artifact=self.path, source=source)

    def test_exact_named_action_candidate_does_not_promote_rig_or_sibling(self):
        result = self.assess(self.source)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["clip_id"], self.clip)
        self.assertEqual(result["renderer_id"], self.doc["renderer_id"])
        self.assertIs(result["runtime_verified"], False)
        self.assertEqual(result["blockers"], [])
        self.assertEqual(self.doc["status"], "PREVIEW")
        self.assertEqual(len(self.doc["exchange"]["job"]["held_clips"]), 1)
        self.assertNotIn("status", result)

    def test_existing_preview_alone_cannot_pass(self):
        result = self.assess()
        self.assertFalse(result["eligible"])
        self.assertEqual(result["blockers"], ["missing_independent_source"])

    def test_unhandled_source_features_are_explicit_hold(self):
        for key, bad, reason in (
            ("event_count", 1, "authored_events_not_replayed"),
            ("generic_root_transform", True, "generic_root_transform_not_replayed"),
            ("motion_float_curves", True, "motion_float_curves_not_replayed"),
            ("loop_blend", True, "loop_blend_not_replayed"),
            ("mirror", True, "mirrored_motion_not_replayed"),
        ):
            with self.subTest(key=key):
                result = self.assess(self.source | {key: bad})
                self.assertFalse(result["eligible"])
                self.assertEqual(result["blockers"], [reason])

    def test_loop_and_root_motion_do_not_inherit_single_pass_proof(self):
        job = self.doc["exchange"]["job"]
        job["takes"][0]["loop_time"] = True
        job["source_apply_root_motion"] = True
        self.doc["player"]["source_apply_root_motion"] = True
        self.doc["exchange"]["receipt"]["job_sha256"] = dots_v2.digest(job)
        self.doc["exchange"]["receipt"]["evidence"] = _evidence(self.doc)
        result = self.assess(self.source | {"loop_time": True, "source_apply_root_motion": True})
        self.assertFalse(result["eligible"])
        self.assertEqual(result["blockers"], ["root_motion_not_replayed", "loop_replay_not_verified"])

    def test_independent_id_timing_binding_and_skin_must_match(self):
        for key, bad in (
            ("packet_sha256", "5" * 64), ("renderer_id", "1" * 64), ("clip_sha256", "4" * 64),
            ("positions", [0]), ("fps", 24), ("times_sha256", "5" * 64),
            ("controls_sha256", "6" * 64), ("vertex_records_sha256", "7" * 64),
            ("mirror", 0), ("event_count", False), ("runtime_verified", True),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.assess(self.source | {key: bad})

    def test_rehashed_incomplete_append_is_not_a_candidate(self):
        self.doc["checks"]["append"]["removed_source_before_playback"] = False
        self.doc["exchange"]["receipt"]["evidence"] = _evidence(self.doc)
        with self.assertRaises(ValueError):
            self.assess(self.source)

    def test_changed_file_and_unobserved_take_are_not_candidates(self):
        with self.assertRaises(ValueError):
            assess_action(self.doc, "9" * 64, artifact=self.path, source=self.source)
        self.path.write_bytes(b"replacement Bytes")
        with self.assertRaises(ValueError):
            self.assess(self.source)
