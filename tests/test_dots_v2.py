"""Proof interchange and frozen v1 search layout. No game inputs required."""
from copy import deepcopy
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from game_direct_api import dots, dots_v2 as v2, library, library_gate, library_catalog


class ContractV2(unittest.TestCase):
    def setUp(self):
        docs = Path(__file__).parents[1] / "docs"
        self.example = dots.loads((docs / "dots-v2.json").read_bytes())
        self.job, self.result = self.example["job"], self.example["receipt"]
        self.game, self.build = self.job["game_id"], self.job["build_id"]

    def test_examples(self):
        for key in ("receipt", "failed", "hold", "not_run_budget"):
            v2.validate(self.job, self.example[key], self.game, self.build)
        self.assertEqual(v2.validate_job(self.job, self.game, self.build),
                         self.result["job_sha256"])
        self.assertEqual(v2.source_id(self.job["owner"], self.game, self.build),
                         dots.asset_id(self.job["owner"]))

    def test_identity_and_dependency_order(self):
        for mutation in ("PathID", "role", "owner", "renderer", "slot", "dep", "order", "version"):
            job = deepcopy(self.job)
            if mutation == "PathID":job["owner"]["path_id"] = 1
            if mutation == "role":job["dependencies"][0]["role"] = "other"
            if mutation == "owner":job["owner"]["member"] = "other"
            if mutation == "renderer":job["renderer"]["path_id"] = "3"
            if mutation == "slot":job["slot"] = False
            if mutation == "dep":job["dependencies"][0]["id"] = "0" * 64
            if mutation == "order":job["dependencies"].reverse()
            if mutation == "version":job["recipe_version"] = "different"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                v2.validate(job, self.result, self.game, self.build)

    def test_not_an_approval(self):
        for change in (dict(status="READY"), dict(runtime_verified=True), dict(evidence={}),
                       dict(reason=""),dict(sha256=None),dict(status="HOLD"),
                       dict(job_sha256="c"*64),dict(status="ERROR")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                v2.validate(self.job, {**self.result, **change}, self.game, self.build)

    def test_read_legacy_library_without_migration(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = sqlite3.connect(root / "library.db")
            try:
                db.executescript("""
                    PRAGMA user_version=1;
                    CREATE TABLE searchable(id, name, category, status, path, tags, owner_id, renderer_id, sha256);
                    CREATE TABLE collections(id, name, category, status, path, tags, source_id, sha256);
                    INSERT INTO searchable VALUES ('old','Legacy','Props','PREVIEW',
                        'Preview/Props/old.blend','Packed','owner','renderer','sha');
                """)
            finally:
                db.close()
            library.seal(root, "b" * 32)
            before = library_gate.file_hash(root / "library.db")
            self.assertEqual(library_catalog.search(root, "Packed", 1)[0]["name"], "Legacy")
            self.assertEqual(library_gate.file_hash(root / "library.db"), before)
