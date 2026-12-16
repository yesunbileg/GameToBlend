"""Only exact reviewed local rigid Actions may enter this preview route."""

import unittest

from adapters.blender import rigid_contract as contract
from adapters.blender.rigid_contract import CLIP, TARGET, require_prop_clip


class RigidPropClip(unittest.TestCase):
    def test_clock_binding_and_scope(self):
        clip = {
            "source": {"id": CLIP},
            "controller_positions": [0],
            "sample_rate": 60,
            "start": 0,
            "stop": 3,
            "times": [i / 120 for i in range(361)],
            "bindings": [
                {
                    "node": TARGET,
                    "attribute": 1,
                    "width": 3,
                    "offset": 0,
                    "crc32": 367113056,
                },
                {
                    "node": TARGET,
                    "attribute": 3,
                    "width": 3,
                    "offset": 3,
                    "crc32": 367113056,
                },
            ],
            "loop_time": False,
            "loop_replayed": False,
            "opaque_count": 0,
            "dense": {"curves": 0},
            "constants": [],
            "streamed": [{"keys": [[0.0, 0.0, 0.0, 0.0, 0.0]]} for _ in range(6)],
        }
        self.assertIs(require_prop_clip(clip), clip)
        for damaged in (
            dict(clip, times=clip["times"][:-1]),
            dict(clip, source={"id": "f" * 64}),
            dict(clip, bindings=clip["bindings"][:1]),
            dict(clip, controller_positions=[0, 1]),
            dict(clip, loop_time=True),
        ):
            with self.assertRaises(ValueError):
                require_prop_clip(damaged)

    def test_desert_wagon_door_is_exact_distinct_position_only_clip(self):
        key = "desert-wagon-door-v2"
        self.assertIn(key, getattr(contract, "PROFILES", {}))
        p = contract.PROFILES[key]
        self.assertEqual(
            p.renderer,
            "10228820d3731f2aff3fdd1fd97ed6aff354e95c843f7c096bd5112a0eeaad35",
        )
        clip = {
            "source": {
                "id": "9a9531cada23fddd0d120e98f5f5b8299d9b5861bf020144388a0bee89413afe"
            },
            "controller_positions": [0],
            "sample_rate": 60,
            "start": 0,
            "stop": 1.5,
            "times": [i / 120 for i in range(181)],
            "bindings": [
                {
                    "node": "f8665150f873bf1859c0a3dee9c9422616f8b2b8e5741a33910203a10cf1d9bb",
                    "attribute": 1,
                    "width": 3,
                    "offset": 0,
                    "crc32": 718797587,
                }
            ],
            "loop_time": False,
            "loop_replayed": False,
            "opaque_count": 0,
            "dense": {"curves": 0},
            "constants": [],
            "streamed": [{"keys": [[0.0, 0.0, 0.0, 0.0, 0.0]]} for _ in range(3)],
        }
        self.assertIs(require_prop_clip(clip, p), clip)
        for damaged in (
            dict(clip, source={"id": CLIP}),
            dict(clip, stop=3),
            dict(clip, controller_positions=[0, 1]),
            dict(clip, bindings=[dict(clip["bindings"][0], crc32=367113056)]),
            dict(clip, streamed=clip["streamed"] * 2),
        ):
            with self.assertRaisesRegex(ValueError, "source clip"):
                require_prop_clip(damaged, p)
        with self.assertRaises(ValueError):
            require_prop_clip(clip)

    def test_train_door_controller_duplicates_are_not_invented_motion(self):
        profile = "train-wagon-door-v2"
        self.assertIn(profile, contract.PROFILES)
        p = contract.PROFILES[profile]
        clip = {
            "source": {
                "id": "5bcf8955a4d5f69f30d3956393e3857d46829b8ad77de6c4df7f9e67fec9ef27"
            },
            "controller_positions": [0, 1],
            "sample_rate": 60,
            "start": 0,
            "stop": 1,
            "times": [i / 120 for i in range(121)],
            "bindings": [
                {
                    "node": "b1b740a61f8daf43c61f292869aeef448a5af1d38b98b9d1fbff746c527218bd",
                    "attribute": 1,
                    "width": 3,
                    "offset": 0,
                    "crc32": 718797587,
                }
            ],
            "loop_time": False,
            "loop_replayed": False,
            "opaque_count": 0,
            "dense": {"curves": 0},
            "constants": [],
            "streamed": [{"keys": [[0.0, 0.0, 0.0, 0.0, 0.0]]} for _ in range(3)],
        }
        self.assertIs(require_prop_clip(clip, p), clip)
        for damaged in (
            dict(clip, source={"id": contract.PROFILES["desert-wagon-door-v2"].clip}),
            dict(clip, controller_positions=[0]),
            dict(clip, controller_positions=[1, 0]),
            dict(clip, controller_positions=[False, True]),
            dict(clip, loop_time=True),
            dict(clip, bindings=[dict(clip["bindings"][0], node=p.sibling)]),
        ):
            with self.assertRaisesRegex(ValueError, "source clip"):
                require_prop_clip(damaged, p)

    def test_train_door_exact_sibling_and_table(self):
        profile = "train-wagon-door-v2"
        self.assertIn(profile, contract.PROFILES)
        p = contract.PROFILES[profile]
        portal = "989ff76524a840245972de49978c8cd4f295f20e88ea81f4c0330b389501941a"
        nodes = [
            {"id": k, "parent_id": parent, "active": True}
            for k, parent in ((p.root, None), (p.target, p.root), (portal, p.root))
        ]
        ids = [p.clip, p.clip]
        row = {"nodes": nodes, "clip_ids": ids, "controller": {"originals": ids, "override": None}}
        self.assertEqual(list(contract.prop_tree(row, p)), [p.root, p.target, portal])
        for damaged in (
            dict(row, nodes=nodes[:2]),
            dict(row, nodes=nodes[:2] + [dict(nodes[2], id="f" * 64)]),
            dict(row, nodes=nodes[:2] + [dict(nodes[2], parent_id=p.target)]),
            dict(row, nodes=nodes[:2] + [dict(nodes[2], active=False)]),
            dict(row, clip_ids=[p.clip]),
            dict(row, controller={"originals": [p.clip, CLIP], "override": None}),
            dict(row, controller={"originals": ids, "override": {}}),
            dict(row, additional_clips=[{"source": {"id": CLIP}}]),
        ):
            with self.assertRaisesRegex(ValueError, "prop hierarchy"):
                contract.prop_tree(damaged, p)
