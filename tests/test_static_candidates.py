"""Offline candidate filter: same-name assets are *not* interchangeable."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from .test_static_proof import make_packet
else:
    from test_static_proof import make_packet


class StaticCandidates(unittest.TestCase):
    def setUp(self):
        from adapters.blender.static_candidates import candidates
        self.candidates = candidates
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        m, s, _ = make_packet(self.root)
        self.page = dict(evidence="SERIALIZED_SCENE", offset=6, total=100, items=[s])
        self.status = dict(game=m["game"], build=m["build"], verified_sources=1)
        self.m = m

    def test_candidate_has_exact_ids_but_no_ready_claim(self):
        report = self.candidates(self.page, self.status)
        self.assertEqual(report["next_offset"], 7)
        self.assertEqual(report["held"], [])
        self.assertFalse(report["ready"])
        self.assertFalse(report["runtime_verified"])
        self.assertEqual(report["candidates"], [{k: self.m[k] for k in
                         ("owner_id", "renderer_id", "mesh_id", "texture_id")}])

    def test_one_bad_renderer_cannot_consume_sibling(self):
        changed = copy.deepcopy(self.page["items"][0])
        changed["objects"][3]["metadata"]["materials"].clear()
        self.page["items"].insert(0, changed)
        report = self.candidates(self.page, self.status)
        self.assertEqual(report["held"][0]["offset"], 6)
        self.assertEqual(len(report["candidates"]), 1)
        self.assertEqual(report["next_offset"], 8)

    def test_wrong_build_or_unrecognized_shader_is_held(self):
        wrong = self.candidates(self.page, {**self.status, "build": "0"*64})
        self.assertEqual(wrong["candidates"], [])
        s = self.page["items"][0]
        next(a for a in s["linked"] if a["type"] == "shader")["sha256"] = "f"*64
        report = self.candidates(self.page, self.status)
        self.assertEqual(report["candidates"], [])
        self.assertIn("shader", report["held"][0]["reason"])

    def test_invalid_page_or_empty_source_rejected(self):
        for change in (dict(evidence="SIMULATION"), dict(offset=-1), dict(total=6),
                       dict(items=[]), dict(items=self.page["items"] * 33)):
            with self.assertRaises(ValueError):
                self.candidates({**self.page, **change}, self.status)
        with self.assertRaises(ValueError):
            self.candidates(self.page, {**self.status, "verified_sources": 0})
        last = self.candidates({**self.page, "total": 7}, self.status)
        self.assertIsNone(last["next_offset"])

    def test_local_cli_only_returns_ids(self):
        from adapters.blender import static_candidates
        status, page = self.root/"status.json", self.root/"page.json"
        status.write_text(json.dumps(self.status), encoding="utf-8")
        page.write_text(json.dumps(self.page), encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", static_candidates.__file__, status, page],
                                check=True, stdout=subprocess.PIPE)
        self.assertEqual(json.loads(result.stdout), self.candidates(self.page, self.status))
        self.assertNotIn(b"mognol/", result.stdout)

    def test_duplicate_key_cannot_hide_bad_status(self):
        from adapters.blender.static_candidates import _read
        status = self.root / "status.json"
        status.write_text('{"verified_sources":0,"verified_sources":1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            _read(status, 1024)
