"""Exact Springfield witnessed Action smoke. Never changes the archived scene."""
from hashlib import file_digest
from pathlib import Path
import os
import unittest

from gametoblend.unity import Package, UnityGraph

BASE = "mognol/StreamingAssets/Standalone/Bundles/base"
SCENE = "mognol/StreamingAssets/Standalone/Bundles/springfield"
SHA = "3b96e90072266f182c0fe4b362c81fec5d5f02091272939afe6686b8a98f7dc2"


class RubySceneAction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = os.environ.get("GDATB_TEST_SOURCE")
        if not raw:
            raise unittest.SkipTest("GDATB_TEST_SOURCE not set")
        src = Path(raw)
        g = UnityGraph(src, [BASE])
        # Explicit exact-scene test only. Never change the production reader's
        # general streamed scene exclusion or pass arbitrary bundles here.
        path = src / SCENE
        with path.open("rb") as s:
            if file_digest(s, "sha256").hexdigest() != SHA:
                raise ValueError("scene digest")
        seen = g.env.load_file(str(path))
        g._index_file(seen, SCENE)
        cls.serial, = g.serialized["buildplayer-springfield"]
        cls.graph = g

    def package(self):
        g = self.graph
        p = Package(g, None, {})
        tr = self.serial.objects[10316]
        anim = self.serial.objects[20905]

        def walk(reader, parent=None):
            v = g.get(reader)
            item = g.resolve(v.m_GameObject, "GameObject")
            uid = g.identity(reader)
            p.nodes[uid] = {"id":uid, "name":g.get(item).m_Name, "parent":parent,
                            "game_object":g.identity(item)}
            for pptr in v.m_Children:
                walk(g.resolve(pptr, "Transform"), uid)

        walk(tr)
        return p, anim, g.identity(tr)

    def test_exact_ruby_scene_clip_and_identity_ancestry(self):
        from clip_gate import select_pinned_action, omit_redundant_endpoint, raw_playback_oracle
        p, animator, root_id = self.package()
        data = select_pinned_action(p, animator, root_id, pinned="Ruby Springfield")
        self.assertEqual([x["path_id"] for x in data["identity_scene_ancestors"]],
                         ["6768","6870","7101","7015","7088"])
        self.assertEqual([data[k]["path_id"] for k in ("root", "root_transform", "animator")],
                         ["2401","10316","20905"])
        self.assertEqual(len(data["bindings"]), 88)
        restored = raw_playback_oracle(p, data)
        self.assertEqual(len(restored["rows"]), 84)
        self.assertEqual(restored["source_target"], "Ruby Springfield")
        self.assertEqual(omit_redundant_endpoint(p.actions[0], data), 3)

    def test_reject_nested_or_unrelated_animator(self):
        from clip_gate import select_pinned_action
        p, _, rid = self.package()
        with self.assertRaisesRegex(ValueError, "scope"):
            select_pinned_action(p, self.serial.objects[20968], rid, pinned="Ruby Springfield")
        self.assertFalse(p.actions)


if __name__ == "__main__":
    unittest.main()
