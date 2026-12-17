"""Synthetic proof fixtures. None is a claim about a real game map."""
import copy
from pathlib import Path
import tempfile
import unittest

from game_direct_api import dots, library_gate, map_ready, scenes


def fixture():
    scope = dict(game_id=library_gate.GAME, build_id=library_gate.BUILD,
                 source_sha256="a"*64, member="BuildPlayer-Fixture")
    aid = lambda p: dots.asset_id(dict(scope, path_id=str(p)))
    summary = dict(scope, scene_id=scenes.scene_id(scope), renderer_count=1, owners=1,
                   transforms=1, externals=[], orphan_lod_refs=0, runtime_verified=False,
                   duplicates=0, unowned_renderers=0, resolved=1, missing=0, inactive=0,
                   unsupported=0, verified_sources=77, uv1_requested=True, uv1_meshes=1,
                   uv1_unsupported=0, environment=dict(classes={}, enabled_lights=0,
                                                       lightmaps=[], skyboxes=[]))
    node = dict(scope, name="Pivot", instance_id=aid(3), path_id="3", owner_path_id="1",
                owner_id=aid(1), parent_id=None, parent_path_id="0", active_self=True,
                position=[0.,0.,0.], rotation=[0.,0.,0.,1.], scale=[1.,1.,1.])
    row = dict(scope, owner_id=aid(1), path_id="1", renderer_id=aid(4), renderer_path_id="4",
               instance_id=aid(3), transform_path_id="3", parent_id=None, mesh_id=aid(5),
               mesh_file_id=0, mesh_path_id="5", material_ids=[aid(-6)],
               material_file_ids=[0], material_path_ids=["-6"], shader_sha256=[scenes.DIFFUSE],
               submeshes=1, flags=[], active=True, enabled=True, lod=[], class_id=23, offset=0,
               static_batch=[0,0], lightmap_indexes=[65535,65535], runtime_verified=False,
               script_context=False, scene_id=summary["scene_id"], schema="gdatb.scene.v1")
    uv = {aid(5):dict(scope, schema="gdatb.uv.v1", layer=1, vertices=1, mesh_id=aid(5),
                     payload_sha256="b"*64, uv=None)}
    return scenes.Scene(summary, {aid(3):node}, [row], uv)


class MapReadiness(unittest.TestCase):
    def setUp(self):
        self.scene = fixture().validate()
        s, r = self.scene.summary, self.scene.placements[0]
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.asset = Path(self.tmp.name) / "fixture.blend"
        self.asset.write_bytes(b"synthetic, not an actual .blend")
        self.report = {k:s[k] for k in ("game_id","build_id","source_sha256","member","scene_id")}
        self.report.update(schema="gdatb.scene_preview.v1", status="PREVIEW", ready=False,
                           full_scene=False, runtime_verified=False, root=None, lod_level=None,
                           scene_total=1, selected=1, placed=1, outside_scope=0, omitted=[],
                           placements=[dict(r, owner_path_id=r["path_id"])],
                           sha256=library_gate.file_hash(self.asset))
        self.source = {k:self.report[k] for k in ("game_id","build_id","source_sha256","member","scene_id")}
        self.source.update(components={r["owner_id"]:[4,23,33]},
                           static_mesh_channels={r["mesh_id"]:[0,0]},
                           channels=dict(geometry="1"*64, materials="2"*64, images="3"*64))
        proof = dict(artifact_sha256=self.report["sha256"], scene_id=s["scene_id"],
                     bindings_sha256=map_ready.bindings_digest(self.scene),
                     hierarchy_sha256=map_ready.hierarchy_digest(self.scene),
                     channels=copy.deepcopy(self.source["channels"]),
                     blender="5.3.1", asset_metadata=True, editable=True, autoexec=False,
                     isolated=True, packed_images=1, external_links=[], script_data=[],
                     private_paths=[])
        self.audits = dict(reopen=dict(proof, operation="scripts_off_reopen"),
                           append=dict(proof, operation="fresh_append"),
                           edit=dict(proof, operation="isolated_edit_save_reopen",
                                     edited_sha256="4"*64, checked_edits=1))

    def assess(self):
        return map_ready.assess(self.scene, self.report, asset=self.asset,
                                source=self.source, audits=self.audits)

    def reject(self, reason):
        result = self.assess()
        self.assertFalse(result.eligible)
        self.assertIn(reason, result.blockers)

    def test_complete_independently_bound_synthetic_static_scope_can_be_eligible(self):
        self.assertTrue(self.assess().eligible)
        self.assertEqual(self.report["status"], "PREVIEW")

    def test_lod_partial_or_failed_map_cannot_be_promoted(self):
        for key, bad in (("placed",0),("outside_scope",1),("lod_level",0),("root","3"),
                         ("runtime_verified",True),("omitted",[{"status":"FAILED"}]),
                         ("ready",True),("full_scene",True),("scene_total",2),("placed",True)):
            old = self.report[key]
            with self.subTest(key=key, bad=bad):
                self.report[key] = bad
                self.reject("projection_scope")
            self.report[key] = old

    def test_unknown_or_extra_components_require_a_new_route(self):
        components = self.source["components"]
        owner, = components
        components[owner].append(114)  # MonoBehaviour
        self.reject("full_component_inventory")
        components[owner].pop()
        components["c"*64] = [4]
        self.reject("full_component_inventory")

    def test_wrong_exact_slot_or_parent_does_not_borrow_mesh_identity(self):
        for field, bad in (("material_ids",["f"*64]), ("parent_id","e"*64),
                           ("owner_path_id","8"), ("renderer_id","d"*64)):
            row = self.report["placements"][0]
            old = row[field]
            with self.subTest(field=field):
                row[field] = bad
                self.reject("renderer_bindings")
            row[field] = old

    def test_old_report_without_independent_inventory_or_blender_proof_never_eligible(self):
        result = map_ready.assess(self.scene, self.report)
        self.assertFalse(result.eligible)
        self.assertIn("full_component_inventory", result.blockers)
        self.assertIn("isolated_blender_readback", result.blockers)

    def test_lights_or_unsupported_environment_never_count_as_excluded(self):
        original = self.scene.summary["environment"]
        for fields in (dict(enabled_lights=1),dict(classes={"terrain":1}),
                       dict(skyboxes=[{"path_id":"2"}]),dict(lightmaps=[[{"path_id":"3"}]])):
            self.scene.summary["environment"] = dict(original, **fields)
            self.reject("unsupported_environment")
        self.scene.summary["environment"] = original

    def test_receipts_are_artifact_bound_and_require_real_portability_checks(self):
        fields = (("artifact_sha256","9"*64), ("autoexec",True), ("isolated",False),
                  ("channels",{}), ("editable",False), ("packed_images",0),
                  ("private_paths",["source"]), ("external_links",["remote.blend"]),
                  ("hierarchy_sha256","8"*64), ("script_data",["script.py"]),
                  ("bindings_sha256","7"*64), ("operation","scripts_off_reopen"))
        for key, bad in fields:
            old = self.audits["append"][key]
            with self.subTest(key=key):
                self.audits["append"][key] = bad
                self.reject("isolated_blender_readback")
            self.audits["append"][key] = old
        self.audits["edit"]["edited_sha256"] = self.report["sha256"]
        self.reject("isolated_blender_readback")

    def test_hash_change_rejected_even_if_summary_and_proof_keep_old_digest(self):
        self.asset.write_bytes(b"changed after receipt")
        self.reject("artifact_identity")

    def test_numeric_visibility_not_equal_to_authored_boolean(self):
        self.report["placements"][0]["enabled"] = 1
        self.reject("renderer_bindings")

    def test_fresh_native_pinned_census_fails_closed_on_unresolved_scope(self):
        for key, bad in (("missing",1),("resolved",0),("verified_sources",76),
                         ("uv1_unsupported",1),("uv1_requested",False),("externals",[{"file_id":1,"error":"missing"}])):
            old = self.scene.summary[key]
            with self.subTest(key=key):
                self.scene.summary[key] = bad
                self.reject("native_source_scope")
            self.scene.summary[key] = old

    def test_source_observation_requires_neither_skin_nor_morph(self):
        mesh, = self.source["static_mesh_channels"]
        for channels in ([1,0], [0,1], [False,False]):
            with self.subTest(channels=channels):
                self.source["static_mesh_channels"][mesh] = channels
                self.reject("full_component_inventory")

    def test_different_file_cannot_reuse_same_map_readbacks(self):
        self.asset.write_bytes(b"same scene rerun, different artifact")
        self.report["sha256"] = library_gate.file_hash(self.asset)
        self.reject("isolated_blender_readback")
