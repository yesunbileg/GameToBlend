"""A deliberate map exclusion does not fabricate map results or relax other proofs."""

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from game_direct_api import library_catalog as catalog, library_domains as domains
from game_direct_api import library_gate as gate, library_links as links
from game_direct_api.library_blender import catalog_text


class MapScope(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.reports = self.root / "Reports"
        self.reports.mkdir()
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        catalog.create_tables(self.db)
        links.install(self.db)

    def test_map_exclusion_does_not_read_a_scene_directory(self):
        rig = self.root / "rig"
        rig.mkdir()
        textures = self.root / "texture-census.json"
        textures.write_text("{}")
        (rig / "rig-census.json").write_text("{}")
        plan = SimpleNamespace(skip_maps=True, rig=rig, texture_report=textures)
        with patch.object(domains, "verify_private_maps") as verify:
            reports = domains.stage_reports(plan, self.root)
        self.assertEqual(set(reports), {"texture-census.json", "rig-census.json"})
        self.assertEqual(set(reports), {p.name for p in self.reports.iterdir()})
        verify.assert_not_called()

    def test_scope_flag_is_explicit_and_never_claims_full_attempt(self):
        stats = dict(
            static_job_limit=None, profile="expanded", variants={"PREVIEW": 1}, maps={}
        )
        self.assertTrue(domains.run_scope(stats)["all_supported_attempted"])
        self.assertFalse(
            domains.run_scope(dict(stats, maps_requested=False))["all_supported_attempted"]
        )
        with self.assertRaisesRegex(ValueError, "map"):
            domains.run_scope(dict(stats, maps_requested=0))

    def test_excluded_map_scope_rejects_stale_or_smuggled_evidence(self):
        self.assertEqual(domains.verify_map_scope(self.db, self.root, requested=False), {})
        extra = self.reports / "scene-census.json"
        extra.write_text("{}")
        with self.assertRaisesRegex(ValueError, "excluded map"):
            domains.verify_map_scope(self.db, self.root, requested=False)
        extra.unlink()
        self.db.execute(
            """INSERT INTO collections VALUES ('map','','Maps','','','',
            'Preview/Maps/example.blend','','','','PREVIEW')"""
        )
        with self.assertRaisesRegex(ValueError, "excluded map"):
            domains.verify_map_scope(self.db, self.root, requested=False)

    def test_map_exclusion_verifies_all_other_domains_and_legacy_stays_strict(self):
        (self.root / "blender_assets.cats.txt").write_text(catalog_text(True))
        files = {}
        for name in ("texture-census.json", "rig-census.json"):
            path = self.reports / name
            path.write_bytes(b"{}")
            files[name] = gate.file_hash(path)
        batch = dict(
            build_id=gate.BUILD, profile="expanded",
            recipe={"texture_census_sha256": files["texture-census.json"]},
            candidate_placements=1, metadata_holds=117267,
            unique_variants=1, alias_count=0, unique_meshes=1, catalog_assets=16275,
        )
        (self.reports / "batch.json").write_bytes(gate.encode(batch))
        fields = dict(
            schema=gate.VERSION, game_id=gate.GAME, build_id=gate.BUILD, tools={},
            batch_sha256=gate.file_hash(self.reports / "batch.json"), profile="expanded",
            workers=2, runtime_verified=False, catalog_version=2, recipes=gate.RECIPES,
            complete=True, static_job_limit=None, domain_reports=files, maps_requested=False,
        )
        self.db.executemany(
            "INSERT INTO metadata VALUES (?,?)",
            [(k, gate.encode(v).decode().strip()) for k, v in fields.items()],
        )
        stats = dict(
            fields, candidate_placements=1, held_placements=117267, distinct_variants=1,
            aliases=0, distinct_meshes=1, placements=117268, prefab_variants=0,
            variants={"PREVIEW": 1}, assets=16275, scenes=50,
        )
        with (
            patch.object(domains, "verify_maps") as maps,
            patch.object(domains, "verify_rigs", return_value={"clips": 3}) as rigs,
            patch.object(domains, "textures", return_value={}) as textures,
            patch.object(domains, "coverage", return_value={"decoded": 669}) as coverage,
            patch.object(links, "verify_roots", return_value={"candidates": 1}) as prefabs,
        ):
            result = domains.verified_totals(self.db, self.root, stats)
            self.assertFalse(result["all_supported_attempted"])
            self.assertEqual(result["maps"], {})
            self.assertEqual(result["rigs"], {"clips": 3})
            self.assertEqual(result["textures"], {"decoded": 669})
            self.assertEqual(result["prefabs"], {"candidates": 1})
            maps.assert_not_called()
            for check in (rigs, textures, coverage, prefabs):
                check.assert_called_once()
            with self.assertRaisesRegex(ValueError, "metadata"):
                domains.verified_totals(self.db, self.root, dict(stats, maps_requested=True))
            self.db.execute("DELETE FROM metadata WHERE key='maps_requested'")
            stats.pop("maps_requested")
            with self.assertRaisesRegex(ValueError, "domain reports"):
                domains.verified_totals(self.db, self.root, stats)
