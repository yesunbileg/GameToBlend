"""Only the reviewed source-local garage shutter clip can enter this preview route."""

import unittest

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
                {"node": TARGET, "attribute": 1, "width": 3, "offset": 0, "crc32": 367113056},
                {"node": TARGET, "attribute": 3, "width": 3, "offset": 3, "crc32": 367113056},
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
