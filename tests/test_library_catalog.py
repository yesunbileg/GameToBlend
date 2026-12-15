"""Database accounting: source IDs, aliases and file outcomes are distinct."""

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from game_direct_api import library_catalog as cat
from game_direct_api import library_gate as gate
from game_direct_api.dots import asset_id


def row(i, **kwargs):
    attrs = dict(
        name="test asset",
        game_id="wz2",
        build_id=gate.BUILD,
        member="scene",
        path_id=str(i),
        source_sha256="a" * 64,
        sha256="b" * 64,
    )
    attrs.update(kwargs)
    return attrs


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = sqlite3.connect(self.root / "library.db")
        self.addCleanup(self.db.close)
        cat.create_tables(self.db)
        self.sources = {"a" * 64}
        self.assets, self.deps = [], []
        for i, field in enumerate(("mesh_id", "material_id", "shader_id", "texture_id"), 1):
            item = row(
                i,
                type=field.removesuffix("_id"),
                media_id=None,
                scope="catalog_asset",
                offset=i - 1,
                status="DEPENDENCY",
                reason="not standalone",
            )
            item["id"] = asset_id(item)
            self.assets.append(item)
            self.deps.append([field, item["id"], item["source_sha256"], item["sha256"]])
        self.refs = {d[0]: d[1] for d in self.deps}
        self.candidate = row(
            10,
            owner_id=asset_id(row(10)),
            renderer_id=asset_id(row(11)),
            scene="scene",
            offset=0,
            scope="scene_instance",
            status="CANDIDATE",
            reason="pending",
            slot=0,
            variant_id="f" * 64,
            renderer_path_id="11",
            owner_path_id="10",
            dependencies=self.deps,
            representative_owner_id=asset_id(row(10)),
            shader_sha256="b" * 64,
            transform=dict(id=asset_id(row(13)), path_id="13", parents=[]),
            dependency_sha256=gate.digest(gate.encode(["gdatb-slot-v1", 0, self.deps])[:-1]),
            **self.refs,
        )
        self.candidate["variant_id"] = gate.digest(
            gate.encode(
                ["gdatb-static-object-local-v2", gate.BUILD, self.candidate["dependency_sha256"]]
            )[:-1]
        )
        self.worker = {
            k: self.candidate[k]
            for k in (
                "owner_id",
                "renderer_id",
                "source_sha256",
                "dependency_sha256",
                "slot",
                "variant_id",
                "shader_sha256",
                *self.refs,
            )
        }
        self.worker.update(
            schema="gdatb.result.v1",
            build_id=gate.BUILD,
            game_id="wz2",
            recipe_version="fixture",
            status="NOT_RUN_BUDGET",
            reason="deferral",
            runtime_verified=False,
            sha256=None,
            ordinal=0,
            instances=1,
        )

    def test_every_row_counted_even_with_no_export(self):
        cat.import_assets(
            self.db, self.assets, self.sources, {"mesh": 1, "texture": 1, "material": 1, "shader": 1}
        )
        held = row(
            12,
            owner_id=asset_id(row(12)),
            scene="scene",
            offset=1,
            scope="scene_instance",
            status="HOLD",
            reason="unknown",
        )
        cat.import_placements(
            self.db,
            [self.candidate, held],
            self.sources,
            [{"scene": "scene", "expected": 2}],
            {self.worker["variant_id"]: self.worker},
        )
        self.assertEqual(self.db.execute("select count(*) from placements").fetchone()[0], 2)
        self.assertEqual(self.db.execute("select count(*) from dependencies").fetchone()[0], 4)
        self.assertEqual(self.db.execute("select count(*) from assets").fetchone()[0], 4)
        self.assertEqual(self.db.execute("select count(*) from scenes").fetchone()[0], 1)
        self.assertEqual(self.db.execute("select count(*) from variants").fetchone()[0], 1)

    def test_cross_build_and_malformed_media_ids_are_rejected(self):
        for changed in (
            dict(build_id="0" * 64),
            dict(media_id=False),
            dict(media_id=1),
            dict(source_sha256="1" * 64),
        ):
            with self.assertRaises(ValueError):
                cat.import_assets(self.db, [dict(self.assets[0], **changed)], self.sources, {"mesh": 1})

    def test_no_silent_drop(self):
        with self.assertRaises(ValueError):
            cat.import_assets(self.db, [], self.sources, {"mesh": 1})
        with self.assertRaises(ValueError):
            cat.import_placements(self.db, [], self.sources, [{"scene": "scene", "expected": 2}], {})

    def test_identity_before_variant_reuse(self):
        cat.import_assets(
            self.db, self.assets, self.sources, {"mesh": 1, "texture": 1, "material": 1, "shader": 1}
        )
        for change in (
            {"renderer_path_id": "12"},
            {"shader_id": "a" * 64},
            {"slot": 1},
            {"transform": dict(id="e" * 64, path_id="13")},
            {"dependency_sha256": "e" * 64},
        ):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    cat.validate_placement(
                        self.db, dict(self.candidate, **change), self.worker, self.sources
                    )

    def test_search_reads_sealed_catalog_without_source(self):
        from game_direct_api.library import seal

        self.db.execute(
            """INSERT INTO variants (id,owner_id,renderer_id,slot,source_sha256,
               dependency_sha256,recipe,name,category,status,reason,worker_sha256,path)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "b" * 64,
                "c" * 64,
                "d" * 64,
                0,
                "e" * 64,
                "f" * 64,
                "p",
                "Үүд Wheel 10%",
                "Props",
                "PREVIEW",
                "local",
                "5" * 64,
                "Preview/Props/part.blend",
            ),
        )
        self.db.execute("INSERT INTO tags VALUES (?,?)", ("b" * 64, "Packed"))
        self.db.commit()
        seal(self.root, "b" * 32)
        for keyword in ("wheel", "10%", "ҮҮД", "packed", "c" * 12):
            self.assertEqual(len(cat.search(self.root, keyword, 1)), 1)
        self.assertEqual(cat.search(self.root, "irrelevant", 2), [])
        self.assertEqual(cat.search(self.root, "' OR TRUE --", 1), [])
        with self.assertRaises(ValueError):
            cat.search(self.root, "x", -1)
        (self.root / "unexpected").write_text("change")
        with self.assertRaises(ValueError):
            cat.search(self.root, "wheel", 1)

    def test_neutral_uv_samples_are_not_mislabeled(self):
        sample = {"uv_centroids": 100, "chromatic": 0, "max_linear_rgb_error": 1e-7}
        other = {
            "uv_centroids": 10,
            "chromatic": 2,
            "max_linear_rgb_error": 2e-7,
            "emission": {"nonzero_centroids": 1, "max_linear_rgb_error": 1e-6},
        }
        report = cat.color_summary([("a" * 64, sample), ("b" * 64, other)])
        self.assertEqual(report["neutral_only"], ["a" * 64])
        self.assertEqual(report["chromatic_variants"], 1)
        self.assertEqual(report["chromatic_centroids"], 2)
        self.assertEqual(report["tested_centroids"], 110)
        self.assertEqual(report["nonzero_emission_centroids"], 1)
        self.assertEqual(report["max_linear_rgb_error"], 2e-7)

    def test_catalog_paths_and_identity_are_stable(self):
        from game_direct_api.library_blender import (
            CATEGORIES,
            catalog,
            tag,
            write_catalog,
        )

        self.assertEqual(len(set(map(catalog, CATEGORIES))), 9)
        write_catalog(self.root)
        lines = (self.root / "blender_assets.cats.txt").read_text().splitlines()
        self.assertEqual(lines[0], "VERSION 1")
        self.assertIn(f"{catalog('Maps')}:Preview/Maps:Preview-Maps", lines)
        proof = dict(material=dict(mapping="wzdiffuse-v1"))
        val = tag(dict(self.worker, name="/../../../Тайлбар" * 12), "Props", proof)
        self.assertNotIn("/", val["name"])
        self.assertLessEqual(len(val["name"].encode()), 63)
        self.assertIn("PREVIEW", val["tags"])


if __name__ == "__main__":
    unittest.main()
