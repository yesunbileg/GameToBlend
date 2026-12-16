from copy import deepcopy
import unittest

from game_direct_api.offline_preview_index import BUILD, GAME, map_plan, prior_map_plan


def h(n):
    return f"{n:064x}"


def fixture():
    placement = dict(renderer_id=h(1),owner_id=h(2),mesh_id=h(3),material_ids=[h(4)],
                     instance_id=h(5), renderer_sha256=h(6),variant_id=h(7),
                     active=True, enabled=True, lod=[])
    omitted = dict(renderer_id=h(8),status="HOLD",reason="No source-normal export")
    summary = dict(game_id=GAME,build_id=BUILD,scene_id=h(9),collection="Fixture PREVIEW",
                   member="BuildPlayer-Fixture",source_sha256=h(10),source_census_sha256=h(11),
                   source_preview_roster_sha256=h(12),runtime_verified=False,full_scene=False,
                   status="PREVIEW",ready=False,verified_sources=77)
    checks = dict(renderers=1, packed_sha256={h(13):h(14)})
    templates={h(7):dict(sha256=h(15),geometry_sha256=h(16))}
    proof = summary | dict(schema="gdatb.offline.partial-scene-receipt.v1",placed=1,scene_total=2,
         plan_sha256=h(17),sha256=h(18),checks=dict(reopen=checks,append=checks),rigs=[],
         prior_sha256=None,placements=[placement],omitted=[omitted],omissions={"HOLD":1},
         source_templates=templates,source_mesh_sha256={h(3):h(19)})
    plan = summary | dict(schema="gdatb.offline.partial-scene-plan.v1",renderer_count=2,
         private_plan_sha256=h(17),previous_blend_sha256=None,placements=[placement],
         omitted=[omitted],nodes={h(5): {"instance_id":h(5)}},templates={h(7): {}},
         uv={h(3):{"mesh_id":h(3),"vertices":3,"uv":None}})
    witness = dict(sha256=h(18),plan_sha256=h(17),make=checks,source_templates=templates,
                   mesh_geometry={h(3):h(19)},renders={h(1):{}},max_template_normal_error=0.)
    return deepcopy(proof),deepcopy(plan),deepcopy(witness)


class TestOfflineSceneSource(unittest.TestCase):
    def test_binds_original_scene_plan_witness_and_complete_partition(self):
        proof,plan,witness=fixture()
        self.assertEqual(map_plan(proof,plan,witness),plan)

    def test_inherited_collection_marker_requires_exact_predecessor(self):
        proof,_,_=fixture()
        original = deepcopy(proof) | {"sha256":h(20),"plan_sha256":h(21)}
        proof.update(prior_sha256=h(20),previous_placements=1)
        proof["placements"].append(proof["placements"][0] | {"renderer_id":h(22)})
        proof["placed"] = 2
        self.assertEqual(prior_map_plan(proof,original),h(21))
        for patch in ({"sha256":h(24)},{"scene_id":h(24)},{"runtime_verified":True},{"placed":2}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                prior_map_plan(proof,original | patch)

    def test_wrong_map_versions_not_certified(self):
        for changed in ("plan_sha","owner","count","cause","sha","world","mesh","node"):
            with self.subTest(changed=changed):
                proof,plan,witness=fixture()
                if changed=="plan_sha":plan["private_plan_sha256"]=h(25)
                if changed=="owner":plan["placements"][0]["owner_id"]=h(25)
                if changed=="count":proof["scene_total"]=3
                if changed=="cause":plan["omitted"][0]["reason"]=""
                if changed=="sha":witness["sha256"]=h(25)
                if changed=="world":proof["checks"]["append"]=dict(renderers=0)
                if changed=="mesh":witness["mesh_geometry"][h(3)]=h(25)
                if changed=="node":plan["nodes"][h(5)]["instance_id"]=h(25)
                with self.assertRaises(ValueError):map_plan(proof,plan,witness)
