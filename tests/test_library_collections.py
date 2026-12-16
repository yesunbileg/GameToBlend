"""Optional map/rig report ingestion: ID graph and QA must agree before use."""

import sqlite3
import unittest

from game_direct_api import library_catalog as cat
from game_direct_api import library_collections as extra
from game_direct_api import library_gate as g
from game_direct_api.dots import asset_id
from game_direct_api.library_blender import catalog


def ident(number):
    return asset_id(
        dict(game_id=g.GAME, build_id=g.BUILD, member="Test", path_id=str(number), source_sha256="a" * 64)
    )


class Supplements(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        cat.create_tables(self.db)
        self.db.execute("insert into scenes values (?,?)", ("Test", 1))
        self.db.execute(
            "insert into placements values (?,?,?,?,?,?,?,?,?,?,?)",
            (ident(1), "Test", "a" * 64, "Test", 0, "1", "b" * 64, None, None, None, "not local"),
        )
        for i, kind in enumerate(("mesh", "material", "texture", "action"), 5):
            self.db.execute(
                "insert into assets values (?,?,?,?,?,?,?,?,?,?)",
                (ident(i), "Example", kind, "a" * 64, "Test", str(i), None, "b" * 64, "HOLD", "test"),
            )
        scene = g.digest(g.encode([g.GAME, g.BUILD, "a" * 64, "Test"])[:-1])
        placement = dict(
            owner_id=ident(1),
            instance_id=ident(2),
            renderer_id=ident(3),
            mesh_id=ident(5),
            material_ids=[ident(6)],
            variant_id="4" * 64,
            transform_path_id="2",
            renderer_path_id="3",
            parent_id=None,
        )
        proof = dict(
            renderers=1,
            meshes=1,
            transforms=1,
            images=1,
            vertices=3,
            triangles=1,
            uv_loops=3,
            packed_sha256={ident(7): "c" * 64},
        )
        self.scene = dict(
            schema="gdatb.scene_preview.v1",
            game_id=g.GAME,
            build_id=g.BUILD,
            source_sha256="a" * 64,
            status="PREVIEW",
            runtime_verified=False,
            ready=False,
            scene_id=scene,
            full_scene=False,
            member="Test",
            root="2",
            lod_level=None,
            scene_total=1,
            selected=1,
            placed=1,
            outside_scope=0,
            omitted=[],
            placements=[placement],
            plan_sha256="7" * 64,
            sha256="8" * 64,
            asset_path="Preview/map.blend",
            collection="Test",
            catalog_id=catalog("Maps"),
            asset_tags=["PREVIEW", "Maps"],
            asset_browser_discovered=True,
            checks=dict(reopen=proof, append=proof),
            blender="5.3.1",
            manifest_sha256={"4" * 64: "3" * 64},
        )

    def test_full_scene_claims_and_cross_build_not_allowed(self):
        self.assertEqual(extra.describe(self.db, self.scene)["category"], "Maps")
        with self.assertRaisesRegex(ValueError, "collection exchange"):
            extra.describe(self.db, self.scene | {"rigs": []})
        for patch in (
            dict(build_id="6" * 64),
            dict(full_scene=True),
            dict(runtime_verified=True),
            dict(status="READY"),
            dict(ready=True),
            dict(asset_browser_discovered=False),
            dict(catalog_id=catalog("Characters")),
            dict(scene_total=0),
            dict(checks={}),
            dict(asset_path="../../map.blend"),
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                extra.describe(self.db, self.scene | patch)

    def test_unique_components_include_supplements_without_double_counting(self):
        deps = extra.dependency_set(self.scene)
        self.assertEqual(deps, {ident(i) for i in (5, 6, 7)})
        for i in (10, 11):
            self.db.execute(
                "INSERT INTO collections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    ident(i),
                    "title",
                    "Maps",
                    ident(1),
                    "d" * 64,
                    "Maps",
                    str(i),
                    "e" * 64,
                    "example.json",
                    "f" * 64,
                    "PREVIEW",
                ),
            )
            self.db.executemany(
                "INSERT INTO collection_dependencies VALUES (?,?)", ((ident(i), key) for key in deps)
            )
        _, coverage, _ = cat._counts(self.db)
        for kind in ("mesh", "material", "texture"):
            self.assertEqual(coverage[kind]["referenced"], 1)
            self.assertEqual(coverage[kind]["converted_as_component"], 1)
            self.assertEqual(coverage[kind]["ready"], 0)
        self.assertEqual(coverage["action"]["referenced"], 0)

    def test_rig_material_evidence_is_required_and_binding_specific(self):
        graph = dict(
            renderer_id=ident(3),
            mesh_id=ident(5),
            material_id=ident(6),
            triangles=1,
            kind="core",
            tint_property="_StandaloneColor",
            tint_rgb=[0.46, 0.46, 0.46],
            cull="Back",
            cycles_backface_linked=True,
            main_texture_id=ident(7),
            main_png_sha256="5" * 64,
            main_pixel_sha256="6" * 64,
        )
        checked = dict(
            source_points=1,
            authored_keys=3,
            checked_vertices=3,
            joints=1,
            packed=1,
            material_proof=[graph],
        )
        actor = dict(
            schema="gdatb.receipt.v1",
            game_id=g.GAME,
            build_id=g.BUILD,
            owner_id=ident(1),
            renderer_id=ident(3),
            sha256="4" * 64,
            dependency_sha256="7" * 64,
            recipe_version="rig-local-2",
            reason="editor-local",
            status="PREVIEW",
            runtime_verified=False,
            source_take=ident(8),
            file="sample.blend",
            collection="Test",
            asset_browser_discovered=True,
            catalog_id=catalog("Characters"),
            asset_tags=["PREVIEW", "Characters"],
            checks={"reopen": checked, "append": checked},
            dependencies=dict(mesh=[ident(5)], material=[ident(6)], texture=[ident(7)]),
        )
        with self.assertRaises(ValueError):
            extra.describe(self.db, actor | dict(recipe_version="rig-local-1"))
        self.assertEqual(extra.describe(self.db, actor)["category"], "Characters")
        for added in ("action_assets", "direct_ids", "source_layout_sha256"):
            with self.subTest(stripped=added), self.assertRaisesRegex(ValueError, "collection exchange"):
                extra.describe(self.db, actor | {added: []})
        for invalid in (
            [],
            [graph, graph],
            [graph | dict(tint_rgb=[True, 1, 1])],
            [graph | dict(tint_property="_TintColorHack")],
            [graph | dict(cull="Front")],
            [graph | dict(cycles_backface_linked=False)],
            [graph | dict(main_texture_id=ident(5))],
            [graph | dict(main_png_sha256=None)],
            [graph | dict(main_pixel_sha256="8")],
            [graph | dict(material_id=ident(7))],
            [graph | dict(mesh_id=ident(8))],
            [graph | dict(triangles=-1)],
        ):
            with self.subTest(material=invalid), self.assertRaises(ValueError):
                changed = checked | dict(material_proof=invalid)
                extra.describe(self.db, actor | dict(checks={"append": changed, "reopen": changed}))
        with self.assertRaises(ValueError):
            changed = checked | dict(material_proof=[graph | dict(tint_rgb=[1, 1, 1])])
            extra.describe(self.db, actor | dict(checks={"append": changed, "reopen": checked}))

    def test_source_identity_and_order(self):
        (row,) = self.scene["placements"]
        for change in (
            dict(renderer_path_id="1"),
            dict(transform_path_id="4"),
            dict(owner_id=ident(4)),
            dict(mesh_id=ident(6)),
            dict(material_ids=[ident(5)]),
            dict(variant_id="a" * 64),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                extra.describe(self.db, self.scene | dict(placements=[row | change]))


if __name__ == "__main__":
    unittest.main()
