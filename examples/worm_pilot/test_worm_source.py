"""Native fixture and synthetic negative gates, never decoder input from archives."""
from copy import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest

from worm_source import (
    ASSET, CLIP, RIG_TR, action_witness, read_scope, decode_source_clip,
    gate_controller, source_stage,
)


class SourceWormTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = os.environ.get("WORM_TEST_SOURCE")
        if not src:
            raise unittest.SkipTest("Exact source fixture not selected")
        cls.source = Path(src).resolve(strict=True)
        cls.scope = read_scope(cls.source)

    def test_no_substitute_binding_and_exact_native_time_grid(self):
        pins, bindings, oracle = action_witness(self.scope)
        self.assertEqual(pins["prefab"]["id"], ASSET)
        self.assertEqual(pins["clip"]["id"], CLIP)
        self.assertEqual(pins["animator_transform"]["id"], RIG_TR)
        self.assertEqual(pins["source_loop_time"], True)
        self.assertEqual(pins["source_apply_root_motion"], False)
        self.assertEqual(pins["selected_controller_positions"], [1, 2])
        self.assertEqual((pins["streamed_channels"], pins["constant_transform_channels"],
                          pins["omitted_opaque_channels"]), (70, 40, 7))
        self.assertEqual(len(bindings), 33)
        self.assertEqual(len({b["node"] for b in bindings}), 11)
        self.assertEqual(oracle["times"], [i / 60 for i in range(31)])
        self.assertEqual({len(row) for row in oracle["rows"]}, {110})
        self.assertGreater(max(abs(a-b) for a,b in zip(oracle["rows"][0],oracle["rows"][11])), .02)

    def test_reject_extra_override_and_invalid_source_order(self):
        membership = (("a", "a0"), ("b", "b0"), ("b", "b0"), ("c", "c0"))
        self.assertEqual(gate_controller(membership, membership, "b0"), [1, 2])
        with self.assertRaisesRegex(ValueError, "controller ordering"):
            gate_controller(membership[::-1], membership, "b0")
        with self.assertRaisesRegex(ValueError, "two exact controller"):
            gate_controller(membership, membership, "c0")

    def test_reject_changed_opaque_constant_and_callback(self):
        g, refs = self.scope
        original = g.get(refs["clip"])
        clip = copy(original)
        clip.m_MuscleClip = copy(original.m_MuscleClip)
        clip.m_MuscleClip.m_Clip = copy(clip.m_MuscleClip.m_Clip)
        clip.m_MuscleClip.m_Clip.data = copy(clip.m_MuscleClip.m_Clip.data)
        packed = clip.m_MuscleClip.m_Clip.data
        packed.m_ConstantClip = copy(packed.m_ConstantClip)
        packed.m_ConstantClip.data = list(packed.m_ConstantClip.data)
        packed.m_ConstantClip.data[-1] = .75
        with self.assertRaisesRegex(ValueError, "opaque"):
            decode_source_clip(clip)
        clip = copy(original)
        clip.m_Events = [object()]
        with self.assertRaisesRegex(ValueError, "source clip header"):
            decode_source_clip(clip)

    def test_producer_writes_one_packed_skin_action_scope(self):
        with TemporaryDirectory(prefix="worm-scope-") as temp:
            stage = Path(temp) / "staged"
            spec, oracle, evidence, native = source_stage(
                self.source, stage, self.scope, write_files=False
            )
            self.assertEqual((len(spec["actions"]),len(spec["materials"]),len(spec["images"])),(1,1,3))
            self.assertEqual(spec["actions"][0]["wrap"],1)
            self.assertEqual(spec["actions"][0]["id"], CLIP)
            self.assertEqual(evidence["omitted_renderer"]["id"], "b38e03e498d8f4b195aecf23")
            self.assertIs(evidence["ready"],False)
            self.assertIs(evidence["runtime_verified"],False)
            bones=set(native["renderer"]["skin"]["bones"])
            self.assertEqual(len(bones),10)
            self.assertLessEqual(bones,{b["node"] for b in oracle["bindings"]})
            self.assertEqual(len(native["renderer"]["vertices"]),4217)
            self.assertEqual(len(native["renderer"]["skin"]["inverse_bind"]),10)
            self.assertEqual(len(native["renderer"]["skin"]["weights"]),4217)
            self.assertEqual(len(oracle["rows"]),31)


if __name__=="__main__":
    unittest.main()
