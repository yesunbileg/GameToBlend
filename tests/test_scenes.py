"""Unit coverage for scene admission, streaming and exact coordinate conversion."""
import json
import unittest

from game_direct_api import dots, scenes

BUILD = 'b' * 64
SCOPE = dict(game_id='wz2', build_id=BUILD, source_sha256='f'*64, member='BuildPlayer-A')


def aid(path):
    return dots.asset_id(dict(SCOPE, path_id=str(path)))


def node(path, owner, parent=0):
    return dict(SCOPE, schema='gdatb.transform.v1', name='Duplicate Label',
                instance_id=aid(path), owner_id=aid(owner), parent_id=aid(parent) if parent else None,
                path_id=str(path), owner_path_id=str(owner), parent_path_id=str(parent),
                active_self=True, position=[1., 2., 3.], scale=[1., -2., .5], rotation=[0., 0., 0., 1.])


def placement():
    return dict(SCOPE, schema='gdatb.scene.v1', scene_id=scenes.scene_id(SCOPE),
                path_id='1', transform_path_id='3', renderer_path_id='4', owner_id=aid(1),
                instance_id=aid(3), parent_id=aid(2), renderer_id=aid(4), class_id=23,
                mesh_id=aid(5), material_ids=[aid(-6)], material_file_ids=[0],
                material_path_ids=['-6'], mesh_path_id='5', mesh_file_id=0, flags=[],
                submeshes=1, shader_sha256=[scenes.DIFFUSE], active=True, enabled=True,
                lod=[], static_batch=[0, 0], lightmap_indexes=[65535, 65535],
                runtime_verified=False, offset=0)


def fixture():
    return [node(2, 7), node(3, 1, 2), placement(),
            dict(SCOPE, schema='gdatb.scene_summary.v1', scene_id=scenes.scene_id(SCOPE),
                 renderer_count=1, owners=1, transforms=2, duplicates=0, externals=[],
                 unowned_renderers=0, runtime_verified=False)]


def decode(data):
    return list(scenes.read_scenes([json.dumps(v).encode()+b"\n" for v in data], BUILD))


class SceneContract(unittest.TestCase):
    def test_stable_signed_links_and_exact_root(self):
        s, = decode(fixture())
        self.assertEqual(len(scenes.select(s, '2')), 1)
        with self.assertRaises(ValueError):
            scenes.select(s, 'Duplicate Label')
        with self.assertRaises(ValueError):
            scenes.select(s, '42')

    def test_duplicate_objects_or_missing_parent(self):
        data = fixture()
        for rows in (data[1:], [data[0]] + data, data[:-1],
                     data[:3]+data[2:]):
            with self.assertRaises(ValueError):
                decode(rows)

    def test_bad_scope_ids_active_transform_and_slot(self):
        for k, bad in [('build_id', 'a'*64), ('renderer_id', aid(9)), ('owner_id', aid(42)),
                       ('scene_id','b'*64), ('member','Another'), ('active',False),
                       ('material_path_ids', [6]), ('material_ids', [aid(6)]),
                       ('material_file_ids', [1]), ('mesh_file_id', -1), ('mesh_id',aid(55)),
                       ('parent_id',None), ('class_id',137), ('runtime_verified',True)]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                rows=fixture()
                rows[2][k]=bad
                decode(rows)
        for k, bad in [('scale', [0, 1]), ('rotation', [0,0,0,0]),
                       ('position',[1, True, 3]), ('parent_id', aid(4))]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                rows=fixture()
                rows[0][k]=bad
                decode(rows)

    def test_cycles_and_bounded_depth(self):
        n = {aid(i):node(i,-i,i-1) for i in range(1,258)}
        with self.assertRaises(ValueError):
            scenes.chain(n,aid(257))
        self.assertEqual(len(scenes.chain(n,aid(256))),256)
        n[aid(1)]=node(1,-1,4)
        with self.assertRaises(ValueError):
            scenes.chain(n,aid(5))

    def test_variants_cannot_collapse_material_changes(self):
        row=placement()
        self.assertNotEqual(scenes.variant(row),scenes.variant(dict(row,material_ids=[aid(9)])))
        self.assertNotEqual(scenes.variant(row),scenes.variant(dict(row,build_id='d'*64)))
        self.assertEqual(scenes.variant(row),scenes.variant(dict(row,owner_id=aid(-23))))

    def test_census_no_duplicate_keys_truncation_or_reordered_scenes(self):
        for bad in [b'{"schema":"bad","schema":"good"}\n', b'{}', b'\0\n', b'[]\n', b' '*1048577 + b'\n']:
            with self.assertRaises(ValueError):
                list(scenes.read_scenes([bad],BUILD))
        with self.assertRaises(ValueError):
            decode(fixture()*2)

    def test_lod_is_not_a_guess(self):
        row=placement()
        missing=dict(row,flags=['lod'],lod=[{'enabled':True,'level':2,'group_path_id':'10'}])
        self.assertFalse(scenes.can_project(missing))
        self.assertFalse(scenes.can_project(missing,1))
        self.assertTrue(scenes.can_project(missing,2))
        self.assertFalse(scenes.can_project(dict(missing,flags=['lod','static_batch']),2))

    def test_coordinate_change_reverses_orientation_not_uv_or_scale_magnitude(self):
        parsed = ([(1,2,3)],[(.2,.7)],[(0,1,0)],[(0,1,2)],[0])
        self.assertEqual(scenes.axes(parsed), ([(1,3,2)],[(.2,.7)],[(0,0,1)],[(2,1,0)],[0]))
        n=node(2,7)
        p, q, s=scenes.local_axes(n)
        self.assertEqual((p,q,s),((1.,3.,2.),(1.,0.,0.,0.),(1.,.5,-2.)))
        n['rotation']=[.1,.2,.3,.9]
        self.assertEqual(scenes.local_axes(n)[1],(.9,-.1,-.3,-.2))


    def test_projection_rechecks_dependencies_and_placement(self):
        s, = decode(fixture())
        key = scenes.variant(placement())
        plan = scenes.project(s, '2', None, {key: {'group': 0, 'leaf': '000005', 'sha256':'d'*64}}, {})
        self.assertEqual(scenes.validate_plan(plan)['selected'], 1)
        self.assertFalse(plan['runtime_verified'])
        for k, bad in (('root','99'),('selected',2),('packets',{}),('status','READY'),
                       ('nodes',{aid(3):node(3,1,2)}),('runtime_verified',True)):
            with self.subTest(k=k), self.assertRaises(ValueError):
                scenes.validate_plan(dict(plan,**{k:bad}))
        for k, bad in (('variant_id','a'*64),('material_ids',[aid(3)]),('mesh_id',aid(6)),
                       ('active',False), ('enabled',False), ('category','Props'),('owner_id',aid(9))):
            with self.subTest(k=k), self.assertRaises(ValueError):
                scenes.validate_plan(dict(plan,placements=[dict(plan["placements"][0],**{k:bad})]))

    def test_budget_and_hold_remain_distinct(self):
        s, = decode(fixture())
        hold = scenes.project(s,None,None,{}, {scenes.variant(placement()): ("HOLD","bad material")})
        self.assertEqual(hold['status'],'HOLD')
        self.assertEqual(hold['omitted'][0]['reason'],'bad material')
        self.assertEqual(scenes.project(s,None,None,{}, {})['omitted'][0]['status'],'NOT_RUN_BUDGET')

    def test_secondary_uv_preserves_unwrapped_values_and_custody(self):
        rows = fixture()
        uv = dict(SCOPE,schema="gdatb.uv.v1",layer=1,mesh_id=aid(5),
                  payload_sha256='c'*64,vertices=1,uv=[[-2.,4.5]])
        rows.insert(-1,uv)
        rows[-1]["uv1_meshes"] = 1
        scene, = decode(rows)
        self.assertEqual(scene.secondary[aid(5)]["uv"],[[-2., 4.5]])
        for k,bad in [('layer',0),('mesh_id',aid(7)),('vertices',2),('payload_sha256','wrong'),
                      ('uv',[[1,True]]),('uv',[[1.,2.,3.]]),('build_id','a'*64)]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                copy = list(rows)
                copy[-2] = dict(uv,**{k:bad})
                decode(copy)
        with self.assertRaises(ValueError):
            decode(rows[:-1] + [uv, rows[-1]])
        with self.assertRaises(ValueError):
            decode(rows[:-2] + [rows[-1]])


    def test_inspection_never_calls_metadata_a_ready_export(self):
        from game_direct_api.scene_audit import inspect
        s, = decode(fixture())
        s.summary.update(resolved=1, missing=0, unsupported=0, inactive=0, flags={},
                         environment=dict(classes={}, lightmaps=[], skyboxes=[], enabled_lights=0))
        packet = scenes.variant(placement())
        data = inspect(s, {packet}, {})
        self.assertEqual((data["renderer_count"], data["strict_candidates"], data["strict_packet_rows"]),
                         (1,1,1))
        self.assertEqual(data['status'], 'HOLD')
        self.assertFalse(data['runtime_verified'])
        self.assertFalse(data['ready'])
        s.summary['missing'] = 1
        with self.assertRaises(ValueError):
            inspect(s, {packet}, {})

    def test_scene_rigs_only_join_by_exact_refs(self):
        from game_direct_api.scene_audit import rig_matches
        ref = {"schema":"gdatb.rig.v1", "owner_id":aid(1), "renderer_id":aid(4), "transform_id":aid(3),
               "mesh_id":aid(5), "build_id":BUILD, "game_id":"wz2", "scene":True,
               "renderer": {"member":SCOPE["member"], "source_sha256":SCOPE["source_sha256"],
                            "id":aid(4), "path_id":"4","class_id":137},
               "joint_ids":[aid(3)], "clip_ids":[], "runtime_verified":False}
        r = dict(placement(),class_id=137,flags=['rig'])
        self.assertTrue(rig_matches(r,ref))
        for key, value in (('owner_id',aid(9)), ('scene',False), ('transform_id',aid(8)),
                           ('mesh_id',aid(6)), ('build_id','2'*64), ('runtime_verified',True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rig_matches(r, dict(ref, **{key:value}))

    def test_scene_rig_rejects_wrong_surface_and_outer_parent(self):
        from game_direct_api.scene_audit import rig_surfaces
        f = fixture()
        f[2].update(class_id=137, flags=["rig"])
        scene, = decode(f)
        renderer = {"member": SCOPE["member"], "source_sha256": SCOPE["source_sha256"],
                    "id": aid(4), "path_id": "4", "class_id": 137}
        part = {"renderer": renderer, "mesh": {"id": aid(5)}, "material_id": aid(-6),
                "skinned": True, "owner_id": aid(1), "transform_id": aid(3)}
        node = dict(f[1], id=aid(3), parent_id=None, active=True)
        outer = {k: f[0][k] for k in ("member", "path_id", "position", "rotation", "scale")}
        ref = {"schema": "gdatb.rig.v1", "owner_id": aid(1), "renderer_id": aid(4),
               "transform_id": aid(3), "mesh_id": aid(5), "build_id": BUILD, "game_id": "wz2",
               "scene": True, "renderer": renderer, "joint_ids": [aid(3)], "clip_ids": [],
               "runtime_verified": False, "animator_transform_id": aid(3), "root": {"id": aid(1)},
               "nodes": [node], "surfaces": [part],
               "ancestors": {"active_in_hierarchy": True, "parents": [outer]}}
        self.assertEqual(rig_surfaces(scene, ref)["renderer_ids"], [aid(4)])
        cases = [
            {"surfaces": [part, part]}, {"surfaces": []},
            {"surfaces": [dict(part, material_id=aid(-5))]},
            {"surfaces": [dict(part, skinned=False)]},
            {"nodes": [dict(node, scale=[1., 2., .5])]},
            {"ancestors": {"active_in_hierarchy": True, "parents": []}},
        ]
        for case in cases:
            with self.subTest(key=next(iter(case))), self.assertRaises(ValueError):
                rig_surfaces(scene, dict(ref, **case))

    def test_incomplete_references_are_counted_never_projected(self):
        from game_direct_api.scene_audit import inspect
        for flag, changes in [
            ("missing_mesh", dict(mesh_file_id=0, mesh_path_id="0", mesh_id=None)),
            ("missing_material", dict(material_path_ids=["0"], material_ids=[None],
                                      shader_sha256=[None])),
            ("missing_material", dict(material_file_ids=[], material_path_ids=[],
                                      material_ids=[], shader_sha256=[])),
        ]:
            with self.subTest(flag=flag, fields=changes):
                rows = fixture()
                rows[2].update(changes, flags=[flag])
                s, = decode(rows)
                s.summary.update(resolved=0, missing=1, unsupported=0, inactive=0, flags={flag: 1},
                                 environment=dict(classes={}, lightmaps=[], skyboxes=[], enabled_lights=0))
                data = inspect(s, {scenes.variant(placement())}, {})
                self.assertEqual((data["missing"], data["strict_candidates"], data["lod0_candidates"]),
                                 (1, 0, 0))
                plan = scenes.project(s, None, 0, {scenes.variant(placement()): {}}, {})
                self.assertEqual(plan["status"], "HOLD")
                self.assertEqual(plan["omitted"][0]["reason"], flag)
                self.assertFalse(plan["placements"])

    def test_external_reference_never_falls_back_to_same_local_path(self):
        member = {"member": "CAB-b", "source_sha256": "a" * 64}
        rows = fixture()
        rows[2]["mesh_file_id"] = 1
        rows[3]["externals"] = [dict(member, file_id=1)]
        with self.assertRaises(ValueError):
            decode(rows)
        rows[2]["mesh_id"] = dots.asset_id(dict(SCOPE, **member, path_id="5"))
        scene, = decode(rows)
        self.assertNotEqual(scene.placements[0]["mesh_id"], aid(5))
        rows[3]["externals"] = [{"file_id": 1, "error": "not_resolved"}]
        with self.assertRaises(ValueError):
            decode(rows)
        rows[2].update(mesh_id=None, flags=["missing_mesh"])
        scene, = decode(rows)
        self.assertFalse(scenes.can_project(scene.placements[0]))
