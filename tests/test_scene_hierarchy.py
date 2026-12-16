"""Absence of motion, skin and morph needs typed evidence from the exact source."""
import copy
import os
from pathlib import Path
import unittest

from game_direct_api import scene_hierarchy as h, scenes
from test_scenes import aid, node, SCOPE


def sample():
    root = node(3, 1)
    root.update(component_count=3, components=[], children=[], owner_sha256="a"*64,
                transform_sha256="b"*64)
    for path, cls in ((3,4), (4,23), (8,33)):
        root["components"].append(dict(class_id=cls, path_id=str(path), file_id=0,
                                       owner_path_id="1", sha256=("b" if cls == 4 else "a")*64))
    return dict(SCOPE, schema="gdatb.static_hierarchy.v2", owner_id=aid(1), source_scope="instance",
                verified_sources=77, renderer_id=aid(4), renderer_path_id="4", renderer_sha256="a"*64,
                mesh_id=aid(5), material_ids=[aid(-6)], root=root, ancestors=[], children=[],
                mesh_channels=dict(morph=[0]*4, skin=[0]*7, packed=[0]*10, mesh_sha256="b"*64,
                                   compression=0, vertices=8, submeshes=1),
                renderer_dependencies=[], lod=[], enabled=True, runtime_verified=False)


def prefab():
    row = sample()
    image = dict(width=4, height=4, format=10, color_space=0, mips=1,
                 payload_sha256="1"*64, sha256="2"*64,
                 source_sha256=SCOPE["source_sha256"], member=SCOPE["member"], path_id="-8")
    row.update(source_scope="prefab", shader_id=aid(7), shader_sha256=scenes.DIFFUSE,
               material_sha256="3"*64, texture_id=aid(-8), texture=image,
               main_tex=dict(file_id=0,path_id="-8",scale=[1,1],offset=[0,0]))
    return row


def check(doc):
    return h.verify_static_hierarchy(doc, owner_id=aid(1), renderer_id=aid(4),
                                     mesh_id=aid(5), material_ids=[aid(-6)])


class StaticHierarchy(unittest.TestCase):
    def test_complete_source_and_stale_descendant_digest(self):
        record = h.proof(sample())
        self.assertTrue(check(record))
        record["root"]["children"] = ["-100"]
        self.assertRaises(ValueError, check, record)

    def test_unread_child_or_unknown_component_is_not_absence(self):
        for key, value in (("children", ["-100"]), ("component_count", 4), ("active_self", False)):
            row = sample()
            row["root"][key] = value
            with self.subTest(key=key):
                self.assertFalse(check(h.proof(row)))
        for cls in (0, 95, 111, 114, 137, 999999):
            row = sample()
            row["root"]["component_count"] += 1
            row["root"]["components"].append(dict(class_id=cls, path_id="22", file_id=0,
                                                    owner_path_id="1", sha256="c"*64))
            with self.subTest(cls=cls):
                self.assertFalse(check(h.proof(row)))
        row = sample()
        row["root"].update(parent_path_id="2", parent_id=aid(2))
        self.assertFalse(check(h.proof(row)))

    def test_zero_flags_do_not_replace_raw_absence(self):
        for key in ("skin", "morph", "packed"):
            for unread in (True, False):
                row = sample()
                if unread:
                    del row["mesh_channels"][key]
                else:
                    row["mesh_channels"][key][0] = 1
                doc = h.proof(row)
                self.assertFalse(check(doc))
                doc["blockers"] = []
                doc["witness_sha256"] = h.digest({k:v for k,v in doc.items() if k != "witness_sha256"})
                self.assertRaises(ValueError, check, doc)

    def test_altered_component_and_mesh_counts(self):
        row = sample()
        row["root"]["transform_sha256"] = "c"*64
        self.assertFalse(check(h.proof(row)))
        row = sample()
        row["mesh_channels"]["submeshes"] = 2
        self.assertFalse(check(h.proof(row)))
        row = sample()
        row["renderer_sha256"] = "d"*64
        self.assertFalse(check(h.proof(row)))

    def test_extra_parent_renderer_is_not_misattributed_to_child(self):
        row = sample()
        parent = copy.deepcopy(row["root"])
        parent.update(node(2, 7))
        for comp, path in zip(parent["components"], ["2", "17", "18"], strict=True):
            comp.update(path_id=path, owner_path_id="7")
        parent["children"] = ["3"]
        row["root"].update(parent_path_id="2", parent_id=aid(2))
        row["ancestors"] = [parent]
        record = h.proof(row)
        self.assertFalse(check(record))
        self.assertIn("unproved parent or inherited motion", record["blockers"])
        self.assertNotIn("wrong renderer", record["blockers"])

    def test_exact_but_unexported_pure_parent_is_not_a_standalone_root(self):
        row = sample()
        parent = copy.deepcopy(row["root"])
        parent.update(node(2, 7), children=["3"], component_count=1)
        parent["components"] = [dict(parent["components"][0], path_id="2", owner_path_id="7")]
        row["root"].update(parent_path_id="2", parent_id=aid(2))
        row["ancestors"] = [parent]
        self.assertFalse(check(h.proof(row)))

    def test_nonlocal_dependency_lod_disabled_and_foreign_role(self):
        for name, value in (("lod", ["1"]), ("renderer_dependencies", ["probe_anchor"]), ("enabled", False)):
            row = sample()
            row[name] = value
            self.assertFalse(check(h.proof(row)))
        for field in ("renderer_id", "mesh_id", "owner_id", "material_ids"):
            row = sample()
            row[field] = [aid(55)] if field == "material_ids" else aid(55)
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(h.proof(row))

    def test_prefab_null_is_not_a_resolved_image(self):
        row = prefab()
        self.assertTrue(check(h.proof(row)))
        row.update(texture_id=None, texture=None)
        self.assertRaises(ValueError, h.proof, row)
        row["main_tex"]["path_id"] = "0"
        doc = h.proof(row)
        self.assertFalse(check(doc))
        self.assertIn("authored null _MainTex", doc["blockers"])

    def test_prefab_texture_and_signed_identity(self):
        for key, bad in (("path_id", "8"), ("source_sha256","d"*64), ("member","other")):
            row = prefab()
            row["texture"][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                h.proof(row)


@unittest.skipUnless(os.getenv("GDATB_SCENE_BINARY") and os.getenv("GDATB_TEST_SOURCE"),
                     "requires native scene binary and pinned source")
class NativePrefab(unittest.TestCase):
    def test_independent_roots(self):
        rows = h.prefab_hierarchy(source=Path(os.environ["GDATB_TEST_SOURCE"]),
                                  binary=Path(os.environ["GDATB_SCENE_BINARY"]))
        self.assertEqual(len(rows), 11)
        self.assertEqual(sum(r["texture_id"] is None for r in rows.values()), 10)
        selected, = (r for r in rows.values() if r["texture_id"])
        self.assertEqual(selected["owner_id"], "3d291e28bde3ba6db449e989603d5aba37a35b5bbcfdfa0f0673e4399898cd3e")
        self.assertEqual(selected["renderer_id"], "ffae5b568446843f52744b9f3bb3e400136ec1040a056a8ca64e0f5b7413ce24")
        self.assertEqual(selected["root"]["instance_id"], "aced466a88fd5ee6cffa2ac0bbfe6c59d3d239123e505e7e05da403e4121626a")
        self.assertEqual(selected["root"]["rotation"], [2.1855694143368964e-8,0.,-0.,1.])
        self.assertEqual(selected["mesh_channels"]["vertices"], 178)
        self.assertEqual(selected["mesh_channels"]["submeshes"], 1)
        self.assertEqual(selected["blockers"], [])
        self.assertEqual([selected["texture"][k] for k in ("format","width","height","color_space")],
                         [10,2048,2048,1])
        for owner, row in rows.items():
            if row["texture_id"] is None:
                self.assertEqual(row["blockers"], ["authored null _MainTex"])
            passed = h.verify_static_hierarchy(row, owner_id=owner, renderer_id=row["renderer_id"],
                                                mesh_id=row["mesh_id"], material_ids=row["material_ids"])
            self.assertEqual(passed, not row["blockers"])
