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
