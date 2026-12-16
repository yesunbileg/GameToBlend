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
                        typed_slots=True, slot=0, material_id=ready.NOFOG_ID, texture_id=proof.AO_BASE,
                        emission_texture_id=proof.AO_GLOW, shader_id=ready.SUPPLEMENTAL_SHADERS[proof.NOFOG_SHADER], shader_sha256=proof.NOFOG_SHADER)
        uv = dict(color_space="sRGB", orientation="identity", sampler="repeat",
                  scale=[1, 1], offset=[0, 0])
        glow = dict(property=proof.EMISSION_PROPERTY, texture_id=proof.AO_GLOW,
                    packed_sha256="8"*64, strength=6., **uv)
        slot = dict(slot=0, material_id=ready.NOFOG_ID, texture_id=proof.AO_BASE, packed_sha256="7"*64,
                    serialized_slot_sha256="6"*64, uv0_corner_sha256="7"*64,
                    shader_sha256=proof.NOFOG_SHADER, shader_id=ready.SUPPLEMENTAL_SHADERS[proof.NOFOG_SHADER],
                    mapping="wzcorewar-nofog-v1", property="_MainTex",
                    tint_property="_StandaloneColor", tint=[.529411792755127] * 3 + [1.], cull="Back",
                    emission=glow, centroid_samples=1, chromatic_samples=1, **uv)
        self.proof = dict(owner_id="a"*64, renderer_id="b"*64, mesh_id="c"*64,
                          texture_ids=[proof.AO_BASE, proof.AO_GLOW], material_ids=[ready.NOFOG_ID], triangles=1,
                          material=dict(mapping=proof.SLOT_PROFILE, slots=[slot],
                                        centroid_samples=1, chromatic_samples=1), sha256="e"*64)
        color = dict(slot=0, material_id=ready.NOFOG_ID, uv_centroids=1, tint=slot["tint"][:3],
                     sampling="bilinear_repeat_then_srgb_decode", backface_culled=True,
                     max_linear_rgb_error=1.e-7, chromatic=1, emission=dict(
                         control_peak=6., nonzero_centroids=0, max_linear_rgb_error=2.e-7))
        self.rgb = dict(slots=[color], blend_sha256="e"*64, uv_centroids=1,
                        backface_culled=True, chromatic=1, max_linear_rgb_error=1.e-7)
        self.check = ready.verify_typed_receipt

    def test_wrong_texture_slot_shader_and_tint(self):
        self.assertEqual(self.check(self.row, self.proof, self.rgb)["texture_id"], proof.AO_BASE)
        for field, value in (("texture_id", proof.AO_GLOW), ("shader_sha256", proof.CORE_SHADER),
                             ("slot", True), ("tint", [1., 1., 1., 1.]), ("orientation", "flip_v"),
                             ("serialized_slot_sha256", "invalid")):
            doc = deepcopy(self.proof)
            doc["material"]["slots"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(self.row, doc, self.rgb)
        for branch, field, bad in (("emission", "strength", 5.), ("emission", "texture_id", proof.AO_BASE)):
            doc = deepcopy(self.proof)
            doc["material"]["slots"][0][branch][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(self.row, doc, self.rgb)

    def test_cannot_skip_a_bad_slot_or_reuse_another_receipt(self):
        for key, value in (("texture_ids", self.proof["texture_ids"][::-1]),
                           ("material_ids", [ready.NOFOG_ID, ready.NOFOG_ID]), ("owner_id", "b"*64)):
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
        self.row["shader_id"] = ready.SUPPLEMENTAL_SHADERS[proof.CORE_SHADER]
        self.proof["material"]["slots"][0]["shader_id"] = self.row["shader_id"]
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

    def test_matching_forged_ids_are_not_source_references(self):
        for field in ("material_id", "texture_id", "shader_id", "emission_texture_id", "tint"):
            row, static, rgb = deepcopy((self.row, self.proof, self.rgb))
            slot, color = static["material"]["slots"][0], rgb["slots"][0]
            if field == "tint":
                slot["tint"] = [.8, .8, .8, 1.]
                color["tint"] = slot["tint"][:3]
            elif field == "emission_texture_id":
                slot["emission"]["texture_id"] = row[field] = static["texture_ids"][1] = "a"*64
            else:
                slot[field] = row[field] = "a"*64
                if field == "texture_id":
                    static["texture_ids"][0] = row[field]
                if field == "material_id":
                    static["material_ids"][0] = color[field] = row[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(row, static, rgb)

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


    def fixture(self):
        """A synthetic row with the reviewed shader key; no artifact or claim of provenance."""
        from game_direct_api import dots_v2

        def source(index):
            return dict(game_id="wz2", build_id=ready.BUILD, member="synthetic",
                        source_sha256="b"*64, path_id=str(index))

        def identity(key):
            return dots_v2.source_id(key, "wz2", ready.BUILD)

        shader = dict(source(3), member="CAB-7045c99615e466a3a6cd2ede34fcf05f",
                      path_id="-2073647712445656134",
                      source_sha256="d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2")
        keys = [source(1), source(2), shader, source(4)]
        deps = [dict(id=identity(key), role=role, source=key, sha256=sha)
                for key, role, sha in zip(keys, ready.ROLES, ("a"*64, "b"*64, ready.DIFFUSE, "c"*64), strict=True)]
        job = deepcopy(self.job)
        job.update(schema="gdatb.job.v2", kind="material", game_id="wz2", build_id=ready.BUILD,
                   owner=source(5), renderer=source(6), dependencies=deps, dependency_sha256=ready._sha(deps),
                   slot=0, recipe_version=ready.PROFILE, programs=deepcopy(ready.PROGRAMS), vertices=3, triangles=1,
                   mesh_sha256="0"*64, mesh_payload_sha256="1"*64, selection_sha256="2"*64, authored_sha256="3"*64)
        job["texture"].update(sha256="4"*64, payload_sha256="5"*64)
        job["material"]["serialized_slot_sha256"] = "6"*64
        refs = [[d["role"], d["id"], d["source"]["source_sha256"], d["sha256"]] for d in deps]
        dep = ready._sha(["gdatb-slot-v1", 0, refs])
        row = dict(game_id="wz2", build_id=ready.BUILD, slot=0, owner_id=identity(source(5)),
                   renderer_id=identity(source(6)), source_sha256="b"*64, shader_sha256=ready.DIFFUSE,
                   dependency_sha256=dep, variant_id=ready._sha(["gdatb-static-object-local-v2", ready.BUILD, dep]),
                   recipe_version="object-local-material.2", sha256="7"*64, status="PREVIEW", runtime_verified=False,
                   **{d["role"]: d["id"] for d in deps})
        material = dict(ready._material(job), centroid_samples=1, chromatic_samples=1)
        static = dict(schema="gdatb.static.receipt.v1", status="STATIC_PREVIEW", ready=False, runtime_verified=False,
                      blender="5.3.1", material_views=1, checks=["scripts_off_reopen", "fresh_object_append"],
                      game="wz2", build=ready.BUILD, vertices=3, triangles=1, material=material, manifest_sha256="8"*64,
                      **{k: row[k] for k in ("owner_id", "renderer_id", "mesh_id", "texture_id", "sha256")})
        rgb = dict(blend_sha256=row["sha256"], uv_centroids=1, tint=[1.]*3, max_linear_rgb_error=1.e-8,
                   chromatic=1, backface_culled=True, sampling="bilinear_repeat_then_srgb_decode")
        sample = dict(job_sha256=ready._sha(job), source_mesh_sha256=job["mesh_sha256"], manifest_sha256="9"*64,
                      legacy_manifest_sha256=static["manifest_sha256"], blend_sha256=row["sha256"],
                      pixel_sha256="4"*64, serialized_slot_sha256="6"*64, blender="5.3.1", engine="CYCLES_CPU",
                      surface_sha256="e"*64, uv_loops=3, swatch=dict(rgb, front_alpha_error=0., back_rgba_error=0.))
        evidence = dict(schema=ready.PROFILE, scope=ready.SCOPE, runtime_verified=False, job=job, blockers=[],
                        typed_manifest_sha256="9"*64, observation=sample)
        return evidence, dict(row=row, proof=static, rgb=rgb)

    @staticmethod
    def seal(evidence, inputs):
        evidence["receipt"] = ready._receipt(evidence, **inputs)
        evidence["binding"] = ready._binding(evidence, **inputs)
        return ready.verify_diffuse_evidence(evidence, **inputs)

    def test_resealing_cannot_hide_state_or_identity_mismatch(self):
        evidence, inputs = self.fixture()
        self.assertTrue(self.seal(evidence, inputs))
        for branch, key, value in (
                ("observation", "pixel_sha256", "a"*64), ("observation", "uv_loops", 4),
                ("observation", "engine", "EEVEE"), ("job", "programs", {}),
                ("row", "variant_id", "b"*64), ("row", "status", "READY"),
                ("proof", "runtime_verified", True), ("rgb", "max_linear_rgb_error", 1.e-5),
                ("rgb", "tint", [0., 1., 1.])):
            doc, producer = deepcopy((evidence, inputs))
            (doc if branch in doc else producer)[branch][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.seal(doc, producer)
        for key in ("front_alpha_error", "back_rgba_error"):
            doc = deepcopy(evidence)
            doc["observation"]["swatch"][key] = 1.e-5
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.seal(doc, inputs)

    def test_material_hold_has_no_file_and_no_success_witness(self):
        evidence, inputs = self.fixture()
        evidence["job"]["material"]["lightmap_indexes"] = [0, 65535]
        evidence.update(blockers=["renderer_lightmap"], observation=None)
        self.assertFalse(self.seal(evidence, inputs))
        self.assertEqual(evidence["receipt"]["status"], "HOLD")
        self.assertNotIn("sha256", evidence["receipt"])
        evidence["blockers"] = []
        with self.assertRaises(ValueError):
            self.seal(evidence, inputs)

    def test_legacy_slot_record_cannot_be_upgraded_by_rerunning_only_the_receipt_gate(self):
        evidence, inputs = self.fixture()
        material = inputs["proof"]["material"]
        del material["serialized_slot_sha256"]
        with self.assertRaises(ValueError):
            self.seal(evidence, inputs)
        del material["shader_id"]
        with self.assertRaises(ValueError):
            self.seal(evidence, inputs)
        evidence.update(blockers=["legacy_glossy_preview"], observation=None)
        self.assertFalse(self.seal(evidence, inputs))
