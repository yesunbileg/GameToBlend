"""Read-only live regression of two separately pinned CityOfSun owners."""
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
from unittest import TestCase, main, SkipTest

from gametoblend.unity import Package, UnityGraph

BUNDLES = "mognol/StreamingAssets/Standalone/Bundles/"
MEMBER = "cab-6c8ca290717211f4e29460929bba8cb9"
PINS = {
    "GenericMan_A_RIG": (-1808023899132302137, -6605347065447170739, True),
    "GenericMan_B_RIG": (724395807395314037, -1487489789629577328, False),
}


class CityAction(TestCase):
    @classmethod
    def setUpClass(cls):
        source = os.environ.get("GDATB_TEST_SOURCE")
        if not source:
            raise SkipTest("GDATB_TEST_SOURCE is not set")
        cls.graph = UnityGraph(Path(source), [BUNDLES + x for x in ("base", "basecityofsun")])
        cls.serial, = cls.graph.serialized[MEMBER]

    def package(self, name):
        tr_id, animator_id, _ = PINS[name]
        g = self.graph
        p = Package(g, None, {})
        tr = self.serial.objects[tr_id]
        animator = self.serial.objects[animator_id]

        def walk(reader, parent=None):
            source = g.get(reader)
            owner = g.resolve(source.m_GameObject, "GameObject")
            uid = g.identity(reader)
            p.nodes[uid] = {"id": uid, "name": g.get(owner).m_Name, "parent": parent,
                            "game_object": g.identity(owner)}
            for ptr in source.m_Children:
                walk(g.resolve(ptr, "Transform"), uid)

        walk(tr)
        return p, animator, g.identity(tr)

    def test_exact_raw_closure_and_native_timing_for_both(self):
        from clip_gate import omit_redundant_endpoint, raw_playback_oracle, select_pinned_action
        for pin, (_, _, root_motion) in PINS.items():
            with self.subTest(prefab=pin):
                p, animator, root_id = self.package(pin)
                proof = select_pinned_action(p, animator, root_id, pinned=pin)
                action, = p.actions
                before = deepcopy(action)
                self.assertEqual(proof["source_target"], pin)
                self.assertIs(proof["animator_apply_root_motion"], root_motion)
                self.assertIs(proof["runtime_verified"], False)
                self.assertEqual(proof["root_transform"]["id"], root_id)
                self.assertEqual(len(proof["bindings"]), 88)
                self.assertEqual(len({b["node"] for b in proof["bindings"]}), 30)
                self.assertEqual(sum(b["width"] for b in proof["bindings"]), 294)
                self.assertTrue(all(b["path_hash"] != "00000000" for b in proof["bindings"]))
                self.assertEqual(omit_redundant_endpoint(action, proof), 3)
                self.assertEqual(action["duration"], before["duration"])
                for now, was in zip(action["curves"], before["curves"], strict=True):
                    if (now["node"], now["path"]) == (proof["position_node"], "location"):
                        self.assertEqual(now["channels"], [x[:-1] for x in was["channels"]])
                    else:
                        self.assertEqual(now, was)
                raw = raw_playback_oracle(p, proof)
                self.assertEqual((raw["times"][0], raw["times"][-1]), (0., 1.3666667938232422))
                self.assertEqual(len(raw["times"]), 84)
                self.assertTrue(all(len(row) == 294 for row in raw["rows"]))
                self.assertNotEqual(raw["rows"][0], raw["rows"][30])
                self.assertEqual(raw["clip_id"], proof["clip"]["id"])

    def test_same_archive_other_prefab_animator_refused(self):
        from clip_gate import select_pinned_action
        p, animator, root_id = self.package("GenericMan_A_RIG")
        with self.assertRaisesRegex(ValueError, "scope"):
            select_pinned_action(p, animator, root_id, pinned="GenericMan_B_RIG")
        self.assertEqual(p.actions, [])

    def test_renamed_transform_refused(self):
        from clip_gate import select_pinned_action
        p, animator, root_id = self.package("GenericMan_A_RIG")
        node = next(n for n in p.nodes.values() if n["name"] == "Bip001 Head")
        node["name"] = "some bone"
        with self.assertRaisesRegex(ValueError, "hierarchy"):
            select_pinned_action(p, animator, root_id, pinned="GenericMan_A_RIG")
        self.assertEqual(p.actions, [])

    def test_oracle_rejects_binding_list_altered_after_admission(self):
        from clip_gate import raw_playback_oracle, select_pinned_action
        p, animator, rid = self.package("GenericMan_A_RIG")
        proof = select_pinned_action(p, animator, rid, pinned="GenericMan_A_RIG")
        proof["bindings"][0]["node"] = proof["bindings"][4]["node"]
        with self.assertRaisesRegex(ValueError, "oracle binding scope"):
            raw_playback_oracle(p, proof)

    def test_mutated_generated_stop_must_not_be_dropped(self):
        from clip_gate import omit_redundant_endpoint, select_pinned_action
        p, animator, root_id = self.package("GenericMan_B_RIG")
        proof = select_pinned_action(p, animator, root_id, pinned="GenericMan_B_RIG")
        for field, different in ((0, 1.25), (1, 1.75), (2, 0.01), (3, 0.01), (4, "LINEAR"), (5, 0.1)):
            with self.subTest(field=field):
                take = deepcopy(p.actions[0])
                pos, = [b for b in take["curves"] if b["node"] == proof["position_node"]
                        and b["path"] == "location"]
                pos["channels"][2][-1][field] = different
                before = deepcopy(take)
                with self.assertRaisesRegex(ValueError, "terminal"):
                    omit_redundant_endpoint(take, proof)
                self.assertEqual(take, before)

    def test_oracle_cannot_borrow_the_other_owners_transform_set(self):
        from clip_gate import raw_playback_oracle, select_pinned_action
        p, animator, root_id = self.package("GenericMan_B_RIG")
        proof = select_pinned_action(p, animator, root_id, pinned="GenericMan_B_RIG")
        proof["source_target"] = "GenericMan_A_RIG"
        with self.assertRaisesRegex(ValueError, "scope"):
            raw_playback_oracle(p, proof)


if __name__ == "__main__":
    main()
