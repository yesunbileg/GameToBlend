"""Regression controls for the independent material gate. No game fixtures."""
from copy import deepcopy
import unittest

from adapters.blender import material_ready as ready
from adapters.blender import proof_static as proof


class PrefabScope(unittest.TestCase):
    def setUp(self):
        self.row = dict(proof.PREFAB_IDS, source_scope="prefab", recipe_version="object-local-prefab.1",
                        instances=1)
        self.doc = dict(source_scope="prefab")
        self.job = dict(
            source_scope="prefab", keyword_review=deepcopy(ready.PREFAB_KEYWORDS),
            material=dict(keywords=proof._CORE_KEYWORDS, emissive_intensity=0.,
                          tint=[0.6274510025978088] * 3 + [1.]),
            dependencies=[dict(role=role, id=proof.PREFAB_IDS[role], sha256=sha)
                          for role, sha in zip(ready.ROLES, (proof.PREFAB_MESH, proof.PREFAB_MATERIAL,
                                                            ready.DIFFUSE, proof.PREFAB_TEXTURE), strict=True)],
            texture=dict(sha256=proof.PREFAB_PNG, payload_sha256=proof.PREFAB_PAYLOAD,
                         source_format=10, width=2048, height=2048, mip_count=1))

    def test_prefab_requires_every_pin(self):
        ready._prefab_scope(self.job, self.row, self.doc)
        for field in proof.PREFAB_IDS:
            with self.subTest(field=field), self.assertRaises(ValueError):
                ready._prefab_scope(self.job, dict(self.row, **{field: "a"*64}), self.doc)
        for doc in (self.job, self.row, self.doc):
            scope = doc.pop("source_scope")
            with self.assertRaises(ValueError):
                ready._prefab_scope(self.job, self.row, self.doc)
            doc["source_scope"] = scope

    def test_stale_tokens_are_not_generic_keyword_support(self):
        for which, key, wrong in (("keyword_review", "total", 201),
                                  ("keyword_review", "effective_saved_keywords", ["_EMISSION"]),
                                  ("keyword_review", "directory_sha256", "0"*64),
                                  ("material", "keywords", "_EMISSION"),
                                  ("material", "emissive_intensity", 1.),
                                  ("texture", "payload_sha256", "a"*64),
                                  ("texture", "sha256", "a"*64)):
            job = deepcopy(self.job)
            job[which][key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                ready._prefab_scope(job, self.row, self.doc)
        for dependency in range(4):
            job = deepcopy(self.job)
            job["dependencies"][dependency]["sha256"] = "e"*64
            with self.assertRaises(ValueError):
                ready._prefab_scope(job, self.row, self.doc)


class SupplementalProof(unittest.TestCase):
    def setUp(self):
        self.row = dict(owner_id="a"*64, renderer_id="b"*64, mesh_id="c"*64, sha256="e"*64,
                        typed_slots=True, slot=0, material_id="d"*64, texture_id="1"*64,
                        emission_texture_id="2"*64, shader_id="3"*64, shader_sha256=proof.NOFOG_SHADER)
        uv = dict(color_space="sRGB", orientation="identity", sampler="repeat",
                  scale=[1, 1], offset=[0, 0])
        glow = dict(property=proof.EMISSION_PROPERTY, texture_id="2"*64,
                    packed_sha256="8"*64, strength=6., **uv)
        slot = dict(slot=0, material_id="d"*64, texture_id="1"*64, packed_sha256="7"*64,
                    serialized_slot_sha256="6"*64, uv0_corner_sha256="7"*64,
                    shader_sha256=proof.NOFOG_SHADER, shader_id="3"*64,
                    mapping="wzcorewar-nofog-v1", property="_MainTex",
                    tint_property="_StandaloneColor", tint=[.5, .3, .2, 1.], cull="Back",
                    emission=glow, centroid_samples=1, chromatic_samples=1, **uv)
        self.proof = dict(owner_id="a"*64, renderer_id="b"*64, mesh_id="c"*64,
                          texture_ids=["1"*64, "2"*64], material_ids=["d"*64], triangles=1,
                          material=dict(mapping=proof.SLOT_PROFILE, slots=[slot],
                                        centroid_samples=1, chromatic_samples=1), sha256="e"*64)
        color = dict(slot=0, material_id="d"*64, uv_centroids=1, tint=slot["tint"][:3],
                     sampling="bilinear_repeat_then_srgb_decode", backface_culled=True,
                     max_linear_rgb_error=1.e-7, chromatic=1, emission=dict(
                         control_peak=6., nonzero_centroids=0, max_linear_rgb_error=2.e-7))
        self.rgb = dict(slots=[color], blend_sha256="e"*64, uv_centroids=1,
                        backface_culled=True, chromatic=1, max_linear_rgb_error=1.e-7)
        self.check = ready.verify_typed_receipt

    def test_wrong_texture_slot_shader_and_tint(self):
        self.assertEqual(self.check(self.row, self.proof, self.rgb)["texture_id"], "1"*64)
        for field, value in (("texture_id", "2"*64), ("shader_sha256", proof.CORE_SHADER),
                             ("slot", True), ("tint", [1., 1., 1., 1.]), ("orientation", "flip_v"),
                             ("serialized_slot_sha256", "invalid")):
            doc = deepcopy(self.proof)
            doc["material"]["slots"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(self.row, doc, self.rgb)
        for branch, field, bad in (("emission", "strength", 5.), ("emission", "texture_id", "1"*64)):
            doc = deepcopy(self.proof)
            doc["material"]["slots"][0][branch][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(self.row, doc, self.rgb)

    def test_cannot_skip_a_bad_slot_or_reuse_another_receipt(self):
        for key, value in (("texture_ids", self.proof["texture_ids"][::-1]),
                           ("material_ids", ["d"*64, "d"*64]), ("owner_id", "b"*64)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(self.row, dict(self.proof, **{key: value}), self.rgb)
        for key, value in (("max_linear_rgb_error", 1.e-5), ("backface_culled", False),
                           ("tint", None), ("uv_centroids", 2)):
            wrong = deepcopy(self.rgb)
            wrong["slots"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(self.row, self.proof, wrong)

    def test_tinted_core_requires_authored_branch_and_observed_glow(self):
        src = proof
        self.row.update(material_id=src.TINT_ID, shader_sha256=src.CORE_SHADER,
                        texture_id=src.TINT_MAIN, emission_texture_id=src.AO_GLOW)
        self.proof.update(material_ids=[src.TINT_ID], texture_ids=[src.TINT_MAIN, src.AO_GLOW])
        slot = self.proof["material"]["slots"][0]
        slot.update(material_id=src.TINT_ID, shader_sha256=src.CORE_SHADER,
                    texture_id=src.TINT_MAIN, mapping="wzcorewar-tint-v2")
        slot["emission"].update(texture_id=src.AO_GLOW, tint_property="_EmisColor",
                                tint=src.TINT_COLOR[:], strength=src.TINT_STRENGTH)
        color = self.rgb["slots"][0]
        color["material_id"] = src.TINT_ID
        color["emission"].update(tint=src.TINT_COLOR[:], control_peak=src.TINT_STRENGTH)
        self.check(self.row, self.proof, self.rgb)
        for branch in (slot["emission"], color["emission"]):
            branch["tint"] = [1., 1., 1., 1.]
            with self.assertRaises(ValueError):
                self.check(self.row, self.proof, self.rgb)
            branch["tint"] = src.TINT_COLOR[:]
        self.row["material_id"] = slot["material_id"] = color["material_id"] = "b"*64
        self.proof["material_ids"] = ["b"*64]
        with self.assertRaises(ValueError):
            self.check(self.row, self.proof, self.rgb)

    def test_boolean_sampler_values_are_not_floats(self):
        for key, value in (("scale", [True, 1.]), ("offset", [0., False])):
            slot = self.proof["material"]["slots"][0]
            old, slot[key] = slot[key], value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(self.row, self.proof, self.rgb)
            slot[key] = old


class DiffuseGate(unittest.TestCase):
    def setUp(self):
        null = dict(file_id=0, path_id="0")
        self.job = dict(
            mesh_channels=dict(submeshes=1, normals=True, uv0=True),
            texture=dict(orientation="identity", encoding="PNG", color_space=1, alpha="STRAIGHT",
                         source_format=10, mip_count=1, file_mip_count=1, sampler="repeat", filter_mode=1,
                         wrap_u=0, wrap_v=0, scale=[1., 1.], offset=[0., 0.], width=16, height=16),
            material=dict(keywords="", tags=[], queue=-1, disabled_passes=[], instancing=False,
                          double_sided_gi=False, tint=[1.] * 4, blend=[0., 1., 0., 1., 0.],
                          lightmap_indexes=[65535, 65535], probe_anchor=null, probe_override=null))

    def test_unknown_state_is_not_ready(self):
        self.assertEqual(ready._blockers(self.job), [])
        for branch, field, value in (
                ("material", "keywords", proof._CORE_KEYWORDS), ("material", "tint", [1., 1., 1., 0.]),
                ("material", "blend", [0., 1., 0., 1., .5]),
                ("material", "lightmap_indexes", [0, 65535]), ("material", "probe_anchor", None),
                ("texture", "wrap_v", 1), ("texture", "orientation", "flip_v"),
                ("texture", "color_space", True), ("texture", "file_mip_count", 2),
                ("texture", "scale", [1., 2.]), ("texture", "filter_mode", 0),
                ("mesh_channels", "normals", False), ("mesh_channels", "submeshes", True)):
            job = deepcopy(self.job)
            job[branch][field] = value
            with self.subTest(field=field):
                self.assertTrue(ready._blockers(job))

    def test_incomplete_or_forged_evidence_rejected(self):
        for document in ({}, {"schema": ready.PROFILE, "job": self.job, "binding": "0"*64, "blockers": []}):
            with self.assertRaises(ValueError):
                ready.verify_diffuse_evidence(document, row={}, proof={}, rgb={})
