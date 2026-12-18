"""Cross-lane V2 map custody. A matching name or mesh is not a placement."""
import copy
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from game_direct_api import scenes
from test_scenes import aid, decode, fixture, node, placement


class Custody(unittest.TestCase):
    def test_actor_map_not_advertised_as_static(self):
        legacy = ("Static", "PREVIEW", "Maps")
        self.assertEqual(scenes.asset_tags({}), legacy)
        self.assertEqual(scenes.asset_tags({"rigs": []}), legacy)
        self.assertEqual(scenes.asset_tags({"rigs": [{"root_id": aid(1)}]}),
                         ("Animated", "PREVIEW", "Maps"))

    def test_unreachable_transform_and_wrong_owner(self):
        for parent in (0,4242):
            rows = fixture()
            rows.insert(1,node(99,80,parent))
            rows[-1]["transforms"] += 1
            with self.subTest(parent=parent), self.assertRaises(ValueError):
                decode(rows)
        rows = fixture()
        rows[1].update(owner_id=aid(8), owner_path_id="8")
        self.assertRaises(ValueError, decode, rows)

    def test_staged_material_id_must_match_source_pptr(self):
        scene, = decode(fixture())
        key = scenes.variant(placement())
        plan = scenes.project(scene, None, 0, {key:{}}, {})
        for field, bad in (("material_path_ids", ["8"]), ("mesh_file_id",1),
                           ("parent_id",None), ("instance_id",aid(2))):
            altered = copy.deepcopy(plan)
            altered["placements"][0][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                scenes.validate_plan(altered)

    def test_invalid_or_ambiguous_lod_does_not_select(self):
        row = placement()
        for value in (True,-1,128,"0"):
            row.update(flags=["lod"],lod=[dict(group_path_id="6",enabled=True,level=value)])
            self.assertFalse(scenes.can_project(row,0))
        row["lod"] = [dict(group_path_id="6",enabled=True,level=0)]*2
        self.assertFalse(scenes.can_project(row,0))

    def test_typed_multi_slot_order_and_missing_slot(self):
        row = placement()
        row.update(material_ids=[aid(-6),aid(21)], material_file_ids=[0,0], material_path_ids=["-6","21"],
                   shader_sha256=[scenes.DIFFUSE,scenes.CORE],submeshes=2,flags=["multiple_materials"])
        self.assertFalse(scenes.can_project(row,0))
        self.assertTrue(scenes.can_project(row,0,typed=True))
        self.assertFalse(scenes.can_project(dict(row,material_ids=[aid(-6)]),0,typed=True))
        packet = {"manifest":{"mesh_id":row["mesh_id"],"build":row["build_id"]},
                  "authored":{"slots":[{"slot":n,"material_id":m,"shader_id":aid(7+n)}
                                      for n,m in enumerate(row["material_ids"])]},
                  "selection":{"linked":[{"id":aid(7+i),"sha256":h}
                                         for i,h in enumerate(row["shader_sha256"])]}}
        self.assertEqual(scenes.packet_variant(packet),scenes.variant(row))
        packet["authored"]["slots"].reverse()
        self.assertRaises(ValueError,scenes.packet_variant,packet)


class BatchCoverage(unittest.TestCase):
    def setUp(self):
        from game_direct_api import scene_complete
        self.api = scene_complete
        self.scene, = decode(fixture())
        self.row = self.scene.placements[0]
        self.row.update(script_context=False,renderer_sha256="e"*64)
        self.case = dict(scene=self.row["member"], source_sha256=self.row["source_sha256"],
                         owner_id=aid(1),renderer_id=aid(4),owner_path_id="1",renderer_path_id="4",
                         mesh_id=aid(5),material_id=aid(-6),transform=self.api._transform(self.scene,self.row),
                         status="PREVIEW",offset=0,slot=0,runtime_verified=False)

    def test_altered_alias_cannot_borrow_another_owner(self):
        self.api.verify_alias(self.scene,self.row,self.case)
        for key,bad in [("renderer_id",aid(19)),("owner_id",aid(99)),("scene","Elsewhere"),
                        ("offset",8),("material_id",aid(73)),("mesh_id",aid(93)),
                        ("transform",dict(self.case["transform"],parents=[]))]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                self.api.verify_alias(self.scene,self.row,dict(self.case,**{key:bad}))

    def test_omissions_require_exact_source_placement(self):
        owner = self.case["owner_id"]
        raw = dict(self.case,status="HOLD",reason="source rejection",
                   member=self.row["member"],path_id=self.row["path_id"])
        for metadata,keys in [(False,("renderer_id","transform","offset")),
                              (True,("source_sha256","path_id","offset"))]:
            result = self.api._omission(raw,metadata=metadata)
            self.assertEqual(self.api._plan(self.scene,{owner:result})["omitted"][0]["status"],"HOLD")
            for key in keys:
                value = {"renderer_id":aid(42),"transform":{},"offset":42,
                         "source_sha256":"e"*64,"path_id":"42"}[key]
                changed = self.api._omission(dict(raw,**{key:value}),metadata=metadata)
                with self.subTest(metadata=metadata,key=key), self.assertRaises(ValueError):
                    self.api._plan(self.scene,{owner:changed})

    def test_renderer_outcome_overrides_other_verified_instances(self):
        key = scenes.variant(self.row)
        for status in ("HOLD","FAILED","NOT_RUN_BUDGET"):
            plan = scenes.project(self.scene,None,0,{key:{}},{},
                                  by_renderer={aid(4):(status,"renderer unverified")})
            self.assertFalse(plan["placements"])
            self.assertEqual(plan["omitted"][0]["status"],status)

    def test_failed_static_packet_has_no_artifact_and_keeps_source_scope(self):
        case = dict(self.case, status="FAILED", reason="Blender failed verification", sha256=None)
        for path, proof in ((None, None), (Path("bad.blend"), None), (None, {})):
            with self.subTest(path=path, proof=proof), patch(
                "game_direct_api.static_packets.verified_static_packets",
                return_value=iter([(case, path, proof)]),
            ), patch("game_direct_api.static_streams.records", return_value=iter([])):
                if path is not None or proof is not None:
                    with self.assertRaisesRegex(ValueError, "unexplained static omission"):
                        self.api._packet_bank(Path("unused"))
                    continue
                roots, aliases = self.api._packet_bank(Path("unused"))
                self.assertEqual(roots, [])
                plan = self.api._plan(self.scene, aliases[case["scene"]])
                self.assertEqual(plan["status"], "HOLD")
                self.assertFalse(plan["placements"])
                omitted, = plan["omitted"]
                self.assertEqual(omitted["status"], "FAILED")
                self.assertEqual(omitted["reason"], case["reason"])
                self.assertEqual(omitted["renderer_id"], case["renderer_id"])

    def test_map_exchange_preserves_failed_renderer_without_presenting_it(self):
        data = fixture()
        data.insert(2, node(9, 8, 2))
        data.insert(-1, dict(placement(), path_id="8", owner_id=aid(8),
                             transform_path_id="9", instance_id=aid(9),
                             renderer_path_id="10", renderer_id=aid(10), offset=1))
        data[-1].update(transforms=3, owners=2, renderer_count=2)
        scene, = decode(data)
        for row in scene.placements:
            row["renderer_sha256"] = "e" * 64
        failed, good = scene.placements
        self.assertEqual(scenes.variant(failed), scenes.variant(good))
        case = dict(self.case, status="FAILED", reason="Blender failed verification")
        good_case = dict(self.case, owner_id=aid(8), owner_path_id="8",
                         renderer_id=aid(10), renderer_path_id="10",
                         transform=self.api._transform(scene, good), offset=good["offset"])
        key = scenes.variant(good)
        packet = dict(sha256="c" * 64)
        aliases = {failed["owner_id"]: self.api._omission(case, metadata=False),
                   good["owner_id"]: (self.api._alias_digest(good_case), key, packet)}
        plan = self.api._plan(scene, aliases)
        checks = dict(checks={"reopen":{"vertices":1},"append":{"vertices":1}},
                      plan_sha256="d" * 64, sha256="c" * 64)
        report = self.api._report(plan, checks)
        self.assertEqual(report["exchange"]["receipt"]["status"], "PREVIEW")
        self.assertEqual(report["omissions"], {"FAILED": 1})
        self.assertFalse(report["ready"])
        self.assertFalse(report["full_scene"])
        self.assertEqual([r["renderer_id"] for r in report["placements"]], [good["renderer_id"]])
        stream = io.BytesIO()
        self.api._emit_ledger(stream, report, set())
        records = [json.loads(line) for line in stream.getvalue().splitlines()]
        self.assertEqual([(r["renderer_id"], r["status"]) for r in records],
                         [(good["renderer_id"], "PREVIEW"), (failed["renderer_id"], "FAILED")])
        self.assertIsNone(records[1]["variant_id"])

    def test_null_mesh_and_empty_slots_are_not_external_failures(self):
        base = dict(self.row, class_id=137, flags=["missing_mesh","rig"],
                    mesh_id=None, mesh_file_id=0, mesh_path_id="0")
        self.assertEqual(self.api.missing(base)["cause"], "null_skinned_mesh")
        self.assertEqual(self.api.missing(dict(base,mesh_file_id=1))["cause"], "unresolved_mesh_reference")
        empty = dict(self.row,flags=["missing_material"],material_ids=[],
                     material_path_ids=[],material_file_ids=[])
        self.assertEqual(self.api.missing(empty)["cause"], "empty_material_array")
        self.assertEqual(self.api.missing(dict(empty,material_ids=[None]))["cause"],
                         "unresolved_material_reference")

    def test_ledger_contains_each_placed_or_omitted_renderer_exactly_once(self):
        for verified in (False, True):
            packets = {scenes.variant(self.row):{"sha256":"b"*64}} if verified else {}
            plan = scenes.project(self.scene,None,0,packets,{})
            checks = dict(checks={"reopen":{},"append":{}},plan_sha256="d"*64,sha256="e"*64) if verified else {}
            report = self.api._report(plan, checks)
            stream, seen = io.BytesIO(), set()
            self.api._emit_ledger(stream,report,seen)
            line, = stream.getvalue().splitlines()
            row = json.loads(line)
            self.assertEqual(seen, {self.row["renderer_id"]})
            self.assertEqual(row["status"],"PREVIEW" if verified else "NOT_RUN_BUDGET")
            self.assertEqual(row["owner_id"],self.row["owner_id"])
            self.assertTrue(row["reason"])
            self.assertRaises(ValueError,self.api._emit_ledger,stream,report,seen)

    def test_receipt_rejects_missing_placement_or_ready_claim(self):
        plan = scenes.project(self.scene,None,0,{scenes.variant(self.row):{"sha256":"c"*64}}, {})
        checks = dict(checks={"reopen":{"vertices":1},"append":{"vertices":1}},
                      plan_sha256="d"*64,sha256="c"*64)
        result = self.api.exchange(plan,checks)
        self.assertEqual(result["receipt"]["status"],"PREVIEW")
        for field,value in (("placements",[]),("ready",True),("scene_total",2),("status","READY"),
                            ("runtime_verified",True),("full_scene",True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.api.exchange(dict(plan,**{field:value}),checks)


class ActorPlacement(unittest.TestCase):
    def setUp(self):
        from game_direct_api import scene_complete
        self.api = scene_complete
        data = fixture()
        data[2].update(class_id=137,flags=["rig"],renderer_sha256="c"*64,script_context=True)
        self.scene, = decode(data)
        self.plan = scenes.project(self.scene, None, 0, {}, {})
        renderer = dict(member=data[2]["member"],source_sha256=data[2]["source_sha256"],
                        path_id="4",class_id=137,id=aid(4),sha256="c"*64)
        surface = dict(owner_id=aid(1),transform_id=aid(3),mesh=dict(id=aid(5)),
                       renderer=renderer,material_id=aid(-6),skinned=True)
        node = dict(data[1],id=aid(3),parent_id=None,active=True)
        outer = {k:data[0][k] for k in ("member","path_id","position","rotation","scale")}
        self.actor = dict(schema="gdatb.rig.v1",scene=True,game_id="wz2",build_id=data[2]["build_id"],
                          owner_id=aid(1),renderer_id=aid(4),transform_id=aid(3),mesh_id=aid(5),
                          renderer=renderer,animator_transform_id=aid(3),joint_ids=[aid(3)],clip_ids=[],
                          root=dict(id=aid(1)),nodes=[node],surfaces=[surface],runtime_verified=False,
                          avatar=dict(id=aid(21)),clip=dict(source=dict(id=aid(22))),
                          additional_clips=[dict(source=dict(id=aid(25)))],
                          materials={aid(-6):dict(shader=dict(id=aid(23)))},
                          controller=dict(source=dict(id=aid(24))),
                          ancestors=dict(active_in_hierarchy=True,parents=[outer]))

    def test_actor_attaches_once_and_keeps_parent_and_takes(self):
        self.api.attach_rig(self.scene,self.plan,self.actor,"f"*64)
        plan = scenes.validate_plan(self.plan)
        self.assertEqual(set(plan["nodes"]), {aid(2)})
        self.assertEqual(set(plan["actor_nodes"]), {aid(3)})
        self.assertEqual(plan["rigs"][0]["clip_ids"], [aid(22),aid(25)])
        self.assertEqual(plan["placements"][0]["parent_id"], aid(2))
        self.assertRaises(ValueError,self.api.attach_rig,self.scene,self.plan,self.actor,"f"*64)
        for key, wrong in [("parent_id",None),("clip_ids",[aid(22)]),("renderer_ids",[aid(98)]),
                           ("shader_ids",[]),("material_ids",[aid(2)])]:
            altered = copy.deepcopy(plan)
            altered["rigs"][0][key] = wrong
            with self.subTest(key=key), self.assertRaises(ValueError):
                scenes.validate_plan(altered)
        plan["nodes"].update(plan["actor_nodes"])
        self.assertRaises(ValueError,scenes.validate_plan,plan)

    def test_actor_precision_compensation_never_moves_a_map(self):
        self.api._join_actor(self.scene,self.plan,self.actor,"f"*64,[1.,2.,3.])
        self.assertFalse(self.plan["placements"])
        omission, = self.plan["omitted"]
        self.assertEqual((omission["renderer_id"], omission["status"]), (aid(4), "HOLD"))
        self.assertIn("precision",omission["reason"])
