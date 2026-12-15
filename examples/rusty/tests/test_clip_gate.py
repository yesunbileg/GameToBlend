"""Source-only smoke of the Rusty clip gate on an exact local pinned snapshot."""
from copy import deepcopy
import json
import os
from pathlib import Path
from unittest import TestCase, main

from gametoblend.unity import Package, UnityGraph


BASE = "mognol/StreamingAssets/Standalone/Bundles/"
BODY_CAB = "CAB-6c8ca290717211f4e29460929bba8cb9"
ROOT, ANIM, CONTROLLER = 3942642451820247161, 198550115063189095, 8128061466599590128


class RustyAction(TestCase):
    @classmethod
    def setUpClass(cls):
        # Set only when you have the locally authorized build whose hashes match.
        source = os.environ.get("GDATB_TEST_SOURCE")
        if not source:
            import unittest
            raise unittest.SkipTest("GDATB_TEST_SOURCE not supplied")
        cls.graph = UnityGraph(Path(source), [BASE + "base", BASE + "basecityofsun"])
        cls.file, = cls.graph.serialized[BODY_CAB.casefold()]

    def package(self):
        pkg = Package(self.graph, None, {})
        graph = self.graph
        reader, anim = self.file.objects[ROOT], self.file.objects[ANIM]

        def capture_node(row, parent=None):
            q = self.graph.get(row)
            key = graph.identity(row)
            go = graph.resolve(q.m_GameObject, "GameObject")
            pkg.nodes[key] = {"id": key, "parent": parent, "name": graph.get(go).m_Name,
                              "game_object": graph.identity(go), "active": True}
            pkg.refs[key] = graph.reference(row)
            for ptr in q.m_Children or ():
                capture_node(graph.resolve(ptr, "Transform"), key)

        capture_node(reader)
        return pkg, anim, graph.identity(reader)

    def test_one_bound_action_with_all_294_raw_tracks(self):
        from clip_gate import raw_playback_oracle, select_rusty_action
        pkg, animator, rid = self.package()
        evidence = select_rusty_action(pkg, animator, rid)
        self.assertEqual(len(pkg.actions), 1)
        action = pkg.actions[0]
        self.assertEqual(action["name"], "Male_walkWithGun")
        self.assertEqual(action["wrap"], 1)
        self.assertEqual((evidence["streamed_scalars"], evidence["constant_scalars"]), (71, 223))
        self.assertEqual(len(evidence["bindings"]), 88)
        self.assertEqual(evidence["clip"]["path_id"], "-6228981631371845295")
        self.assertEqual(evidence["controller"]["path_id"], str(CONTROLLER))
        self.assertEqual(evidence["root"]["path_id"], "1947668777166322497")
        self.assertEqual(action["source_sample_count"], 84)
        oracle = raw_playback_oracle(pkg, evidence)
        self.assertEqual(len(oracle["times"]), 84)
        self.assertEqual(oracle["times"][:3], [0, 1/60, 1/30])
        self.assertEqual(oracle["times"][-1], 1.3666667938232422)
        self.assertTrue(all(len(row) == 294 for row in oracle["rows"]))
        self.assertNotEqual(oracle["rows"][0], oracle["rows"][30])
        json.dumps(evidence, allow_nan=False)
        json.dumps(oracle, allow_nan=False)

    def test_retains_every_native_key_and_duration(self):
        from clip_gate import omit_redundant_endpoint, select_rusty_action
        pkg, animator, rid = self.package()
        proof = select_rusty_action(pkg, animator, rid)
        before = deepcopy(pkg.actions[0])
        final = pkg.actions[0]
        trimmed = omit_redundant_endpoint(final, proof)
        self.assertEqual(trimmed, 3)
        self.assertEqual(final["duration"], before["duration"])
        self.assertEqual(final["owner"], before["owner"])
        self.assertEqual(len(final["curves"]), len(before["curves"]))
        for a, b in zip(final["curves"], before["curves"], strict=True):
            if a["path"] == "location" and a["node"] == "28607e858bd4e2af433f3cb3":
                self.assertEqual(a["channels"], [keys[:-1] for keys in b["channels"]])
            else:
                self.assertEqual(a, b)

    def test_refuses_changed_terminal_samples_without_partial_mutation(self):
        from clip_gate import omit_redundant_endpoint, select_rusty_action
        pkg, animator, rid = self.package()
        proof = select_rusty_action(pkg, animator, rid)
        for index, value in ((0, 1.25), (1, 0.1), (2, 1.0), (3, 1.0), (4, "LINEAR"), (5, 1.0)):
            with self.subTest(field=index):
                changed = deepcopy(pkg.actions[0])
                row = next(x for x in changed["curves"] if x["path"] == "location"
                           and x["node"] == "28607e858bd4e2af433f3cb3")
                row["channels"][2][-1][index] = value
                before = deepcopy(changed)
                with self.assertRaisesRegex(ValueError, "terminal"):
                    omit_redundant_endpoint(changed, proof)
                self.assertEqual(changed, before)

    def test_another_animator_refused_before_action(self):
        from clip_gate import select_rusty_action
        pkg, _, rid = self.package()
        with self.assertRaisesRegex(ValueError, "scope"):
            select_rusty_action(pkg, self.file.objects[-7697510298933973826], rid)
        self.assertEqual(pkg.actions, [])

    def test_package_transform_renaming_refused(self):
        from clip_gate import select_rusty_action
        pkg, animator, rid = self.package()
        affected = next(x for x in pkg.nodes.values() if x["name"] == "Bip001 Head")
        affected["name"] = "a_pretty_but_wrong_name"
        with self.assertRaisesRegex(ValueError, "hierarchy"):
            select_rusty_action(pkg, animator, rid)
        self.assertEqual(pkg.actions, [])


if __name__ == "__main__":
    main()
