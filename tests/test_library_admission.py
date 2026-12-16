"""Direct IDs and receipt authority cannot be replaced with names or worker flags."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from game_direct_api import (
    library,
    library_catalog as catalog,
    library_gate as gate,
    library_blender as lb,
)


class CatalogV2(unittest.TestCase):
    def test_isolated_prefab_owner_renderer_and_root_are_independently_searchable(self):
        from game_direct_api import library_links as links

        with closing(sqlite3.connect(":memory:")) as db:
            catalog.create_tables(db)
            links.install(db)
            vid, owner, renderer, transform = [x * 64 for x in "abcd"]
            db.execute(
                "INSERT INTO variants VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    vid,
                    owner,
                    renderer,
                    0,
                    "f" * 64,
                    "9" * 64,
                    "v",
                    "object",
                    "Props",
                    "PREVIEW",
                    "unverified",
                    "1" * 64,
                    "artifact",
                    "2" * 64,
                    "proof",
                    "3" * 64,
                    0,
                ),
            )
            db.execute(
                "INSERT INTO prefab_roots(owner_id,renderer_id,variant_id,witness,witness_sha256,hold_reason,transform_id) VALUES(?,?,?,?,?,?,?)",
                (owner, renderer, vid, "{}", "0" * 64, None, transform),
            )
            expected = {"owner": owner, "renderer": renderer, "transform": transform}
            self.assertEqual(
                dict(db.execute("SELECT role,source_id FROM source_links WHERE artifact=?", (vid,))),
                expected,
            )
            self.assertEqual(list(db.execute("PRAGMA foreign_key_check")), [])

    def test_ordered_collection_links_include_the_controller_and_every_clip(self):
        from game_direct_api import library_links as links

        with closing(sqlite3.connect(":memory:")) as db:
            catalog.create_tables(db)
            links.install(db)
            cid = "a" * 64
            db.execute(
                "INSERT INTO collections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (cid, "alias", "Characters", "src", "deps", "tags", "p", "h", "receipt", "rh", "PREVIEW"),
            )
            doc = {
                "direct_ids": {"controller": ["b" * 64], "clip": ["c" * 64, "d" * 64], "root": ["e" * 64]}
            }
            for key, kind in (("b", "controller"), ("c", "action"), ("d", "action")):
                db.execute(
                    "INSERT INTO assets VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (key * 64, "same name", kind, "sha", "m", key, None, "h", "HOLD", "unreviewed"),
                )
            links.collection(db, cid, doc, write=True)
            links.collection(db, cid, doc, write=False)
            self.assertEqual(
                list(
                    db.execute(
                        "SELECT ordinal,source_id FROM collection_links WHERE role='clip' ORDER BY ordinal"
                    )
                ),
                [(0, "c" * 64), (1, "d" * 64)],
            )
            self.assertEqual(
                list(db.execute("SELECT artifact FROM source_links WHERE source_id=?", ("d" * 64,))),
                [(cid,)],
            )
            db.execute(
                "UPDATE collection_links SET source_id=?1,asset_id=?1 WHERE role='clip' AND ordinal=0",
                ("d" * 64,),
            )
            with self.assertRaises(ValueError):
                links.collection(db, cid, doc, write=False)

    def test_legacy_catalog_cannot_advertise_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with closing(sqlite3.connect(root / "library.db")) as db:
                catalog.create_tables(db)
                with db:
                    db.execute(
                        "INSERT INTO variants VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            "a" * 64,
                            "b" * 64,
                            "c" * 64,
                            0,
                            "d" * 64,
                            "e" * 64,
                            "x",
                            "fake",
                            "Props",
                            "READY",
                            "",
                            "f" * 64,
                            "Props/fake.blend",
                            "0" * 64,
                            "receipt",
                            "1" * 64,
                            0,
                        ),
                    )
            library.seal(root, "f" * 32)
            with self.assertRaises(ValueError):
                catalog.search(root, "fake")

    def test_preview_and_approved_catalogs_are_distinct(self):
        row = dict(variant_id="a" * 64, mesh_id="b" * 64, name="alias")
        proof = dict(material=dict(mapping="wzdiffuse-v1"))
        preview = lb.tag(row, "Props", proof)
        accepted = lb.tag(row, "Props", proof, ready=True)
        self.assertEqual(preview["name"], accepted["name"])
        self.assertIn("PREVIEW", preview["tags"])
        self.assertIn("READY", accepted["tags"])
        self.assertNotEqual(preview["catalog"], accepted["catalog"])
        with tempfile.TemporaryDirectory() as tmp:
            lb.write_catalog(Path(tmp), complete=True)
            text = (Path(tmp) / "blender_assets.cats.txt").read_text()
            self.assertIn(accepted["catalog"] + ":Props:", text)
            self.assertIn(preview["catalog"] + ":Preview/Props:", text)

    def test_v2_all_flags_are_not_authority(self):
        from game_direct_api import library_admission as admission

        checks = dict.fromkeys(gate.REQUIRED, True)
        row = {"owner_id": "e" * 64, "status": "PREVIEW", "variant_id": "f" * 64}
        proof = dict(material=dict(mapping="wzdiffuse-v1"))
        for fake in ({"checks": checks}, {"hierarchy": checks, "material": checks, "binding": "1" * 64}):
            with self.assertRaises(ValueError):
                admission.approved(fake, row, proof, {})
        self.assertEqual(gate.assess("wzdiffuse-v1", checks)[0], "PREVIEW")

    def test_replaced_original_receipt_bytes_fail_even_when_rehashed_as_container(self):
        from game_direct_api.library_admission import verify_bytes

        inputs = dict(worker={}, witness_bytes={})
        for key in ("static", "rgb"):
            data = {"key": key}
            raw = gate.encode(data)
            inputs["worker"][("receipt" if key == "static" else key) + "_sha256"] = gate.digest(raw)
            inputs["witness_bytes"][key] = raw.decode()
            inputs[key] = data
        verify_bytes(inputs)
        for key in ("static", "rgb"):
            inputs[key]["tamper"] = True
            with self.assertRaises(ValueError):
                verify_bytes(inputs)
            del inputs[key]["tamper"]
        inputs["witness_bytes"]["static"] = inputs["witness_bytes"]["rgb"]
        with self.assertRaises(ValueError):
            verify_bytes(inputs)


class PrefabAdmission(unittest.TestCase):
    def test_standalone_producer_requires_both_uv_grids_and_one_real_root(self):
        # Schema-boundary fixture only, not an authorization for READY.
        from adapters.blender import proof_static as static, prefab_root

        ids = static.PREFAB_IDS
        row = dict(
            ids,
            sha256="1" * 64,
            slot=0,
            instances=1,
            source_scope="prefab",
            recipe_version="object-local-prefab.1",
        )
        root = dict(source=prefab_root._SOURCE, world_corners=288, max_world_error=0.0)
        mapping = "wzdiffuse-v1"
        tint = [0.6274510025978088] * 3
        material = dict(
            mapping=mapping,
            property="_MainTex",
            cull="Back",
            material_id=ids["material_id"],
            shader_sha256=gate.RECIPES[mapping],
            texture_id=ids["texture_id"],
            packed_sha256=static.PREFAB_PNG,
            tint_property="_StandaloneColor",
            tint=tint + [1.0],
            centroid_samples=96,
            chromatic_samples=96,
        )
        proof = dict(
            ids,
            sha256=row["sha256"],
            schema="gdatb.static.receipt.v1",
            status="STATIC_PREVIEW",
            runtime_verified=False,
            ready=False,
            build=gate.BUILD,
            game=gate.GAME,
            checks=["scripts_off_reopen", "fresh_object_append"],
            material_views=1,
            manifest_sha256="2" * 64,
            vertices=178,
            triangles=96,
            material=material,
            source_scope="prefab",
            prefab_root=root,
        )
        uv = dict(
            samples_per_pixel=64,
            uv_centroids=96,
            obj_rgb_error=1e-6,
            decimal_rgb_error=2e-6,
            stored_rgb_error=3e-6,
            source_rgb_error=4e-6,
        )
        rgb = dict(
            blend_sha256=row["sha256"],
            backface_culled=True,
            uv_centroids=96,
            chromatic=96,
            tint=tint,
            max_linear_rgb_error=4e-6,
            native_uv=uv,
        )
        gate.validate_producer(row, proof, rgb)
        for key, value in (
            ("source_scope", None),
            ("recipe_version", "ordinary"),
            ("instances", True),
            ("mesh_id", "c" * 64),
            ("shader_id", "b" * 64),
            ("slot", 1),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.validate_producer(dict(row, **{key: value}), proof, rgb)
        for altered in (
            dict(root, world_corners=285),
            dict(root, max_world_error=1e-5),
            dict(root, source=dict(root["source"], rotation=[0.0, 0.0, 0.0, 1.0])),
        ):
            with self.subTest(root=altered), self.assertRaises(ValueError):
                gate.validate_producer(row, dict(proof, prefab_root=altered), rgb)
        for altered_rgb in (
            dict(rgb, native_uv=None),
            dict(rgb, chromatic=0),
            dict(rgb, max_linear_rgb_error=1e-6),
            dict(rgb, native_uv=dict(uv, samples_per_pixel=1)),
            dict(rgb, native_uv=dict(uv, source_rgb_error=1e-5)),
        ):
            with self.subTest(rgb=altered_rgb), self.assertRaises(ValueError):
                gate.validate_producer(row, proof, altered_rgb)
