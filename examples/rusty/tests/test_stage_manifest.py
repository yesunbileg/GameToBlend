"""Detect mixed stages and local legacy checkout drift; no Blender or Source needed."""
from pathlib import Path
import hashlib
import json
import tempfile
import unittest

from stage_manifest import seal_stage, verify_stage

class StageProof(unittest.TestCase):
    def setUp(self):
        tm=tempfile.TemporaryDirectory()
        self.addCleanup(tm.cleanup)
        self.root=Path(tm.name).resolve()
        self.stage=self.root/"stage"
        self.stage.mkdir()
        self.legacy=self.root/"legacy"
        (self.legacy/"gametoblend").mkdir(parents=True)
        self.worker=self.legacy/"gametoblend/blender_worker.py"
        self.worker.write_text("# worker\n")
        (self.stage/"images").mkdir()
        p="images/"+"a"*24+".png"
        q="images/"+"b"*24+".png"
        self.t=self.stage/p
        self.t.write_bytes(b"fixture bytes A")
        (self.stage/q).write_bytes(b"fixture bytes B")
        self.spec=self.stage/"spec.json"
        self.spec.write_text(json.dumps({"asset":{"id":"d08f3d31d1c9c0c7612bfcee"},"images":{
            n:{"path":n,"sha256":hashlib.sha256((self.stage/n).read_bytes()).hexdigest()} for n in (p,q)
        }}))
        self.evidence=self.stage/"source-evidence.json"
        self.evidence.write_text('{"status":"SOURCE_STAGE","ready":false,"runtime_verified":false}')
        self.oracle=self.stage/"action-oracle.json"
        self.oracle.write_text('{"bindings":88}')

    def test_round_trip(self):
        digest=seal_stage(self.stage,self.legacy)
        got=verify_stage(self.stage,self.legacy)
        self.assertEqual(got["manifest_sha256"],digest)
        self.assertEqual(got["spec"]["asset"]["id"],"d08f3d31d1c9c0c7612bfcee")
        self.assertEqual(got["source"]["status"],"SOURCE_STAGE")

    def test_mixed_stage_and_image_refused(self):
        seal_stage(self.stage,self.legacy)
        for p in (self.spec,self.evidence,self.oracle,self.t):
            old=p.read_bytes()
            p.write_bytes(old+b" ")
            with self.assertRaises(ValueError):
                verify_stage(self.stage,self.legacy)
            p.write_bytes(old)

    def test_legacy_drift_refused(self):
        seal_stage(self.stage,self.legacy)
        self.worker.write_text("# changed worker\n")
        with self.assertRaises(ValueError): verify_stage(self.stage,self.legacy)

    def test_files_must_be_relative_and_exact(self):
        raw=json.loads(self.spec.read_bytes())
        next(iter(raw["images"].values()))["path"]="../spec.json"
        self.spec.write_text(json.dumps(raw))
        with self.assertRaises(ValueError): seal_stage(self.stage,self.legacy)

    def test_duplicate_keys_refused(self):
        self.evidence.write_text('{"status":"NO","status":"SOURCE_STAGE","ready":false,"runtime_verified":false}')
        with self.assertRaises(ValueError): seal_stage(self.stage,self.legacy)
