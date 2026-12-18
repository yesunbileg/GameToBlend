"""Verify coverage counts outputs, not provenance-only Unity references."""

import sqlite3
import unittest

from game_direct_api import library_catalog as catalog


class Coverage(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        catalog.create_tables(self.db)
        self.db.executemany(
            "INSERT INTO assets VALUES (?, '', ?, '', '', '', NULL, '', '', '')",
            [
                ("static-shader", "shader"),
                ("other-shader", "shader"),
                ("controller", "controller"),
                ("exported-mesh", "mesh"),
                ("missing-mesh", "mesh"),
                ("exported-clip", "action"),
            ],
        )
        self.db.execute(
            """INSERT INTO variants
               (id,owner_id,renderer_id,slot,source_sha256,dependency_sha256,recipe,
                name,category,status,reason,path)
               VALUES ('prefab','','',0,'','','','','Props','READY','','Props/example.blend')"""
        )
        self.db.executemany(
            "INSERT INTO dependencies VALUES ('prefab', ?, ?)",
            [("shader_id", "static-shader"), ("mesh_id", "exported-mesh")],
        )
        self.db.execute(
            """INSERT INTO collections VALUES
               ('actor','','Characters','','','','Preview/Characters/example.blend',
                '','','','PREVIEW')"""
        )
        self.db.executemany(
            "INSERT INTO collection_dependencies VALUES ('actor', ?)",
            [
                ("other-shader",),
                ("controller",),
                ("exported-mesh",),
                ("exported-clip",),
            ],
        )

    def test_reports_unexported_source_metadata_as_referenced_only(self):
        variants, kinds, _ = catalog._counts(self.db)
        self.assertEqual(variants["READY"], 1)
        for kind, count in (("shader", 2), ("controller", 1)):
            with self.subTest(kind=kind):
                self.assertEqual(kinds[kind]["referenced"], count)
                self.assertEqual(kinds[kind]["converted_as_component"], 0)
                self.assertEqual(kinds[kind]["ready"], 0)
        self.assertEqual(
            kinds["mesh"],
            dict(
                indexed=2,
                referenced=1,
                converted_as_component=1,
                ready=1,
                converted_pct=50.0,
                ready_pct=50.0,
            ),
        )
        self.assertEqual(kinds["action"]["converted_as_component"], 1)
        self.assertEqual(kinds["action"]["ready"], 0)

    def test_legacy_reports_keep_their_original_accounting(self):
        self.assertEqual(catalog._coverage_version(self.db, {}), 1)
        _, kinds, _ = catalog._counts(self.db, coverage_version=1)
        self.assertEqual(kinds["shader"]["converted_as_component"], 1)
        self.assertEqual(kinds["shader"]["ready"], 1)

    def test_version_is_bound_to_both_report_and_catalog(self):
        with self.assertRaisesRegex(ValueError, "coverage"):
            catalog._coverage_version(self.db, {"coverage_version": 2})
        self.db.execute("INSERT INTO metadata VALUES ('coverage_version','2')")
        self.assertEqual(catalog._coverage_version(self.db, {"coverage_version": 2}), 2)
        for bad in ({}, {"coverage_version": 1}, {"coverage_version": 2.0}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "coverage"):
                catalog._coverage_version(self.db, bad)
