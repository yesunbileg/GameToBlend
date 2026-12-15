import copy
import unittest
import scope

ROWS=[
 {'renderer':9809,'transform':6703,'owner':1564,'mesh':'1730381604083215889'},
 {'renderer':9591,'transform':5925,'owner':1788,'mesh':'-3206908011299381693'},
 {'renderer':9792,'transform':6655,'owner':2088,'mesh':'-3533028257829428325'},
 {'renderer':9799,'transform':6643,'owner':2106,'mesh':'-3533028257829428325'},
]
for row in ROWS:
    row.update(active=True,enabled=True,lightmap=65535,dynamic_lightmap=65535,
               shadow=1,extra_stream=False,static_batch=False,lod=[],
               slots=['3635747343032837672'])

class StaticMicroScope(unittest.TestCase):
    def test_signed_order_four_distinct_placements_three_meshes(self):
        self.assertEqual(scope.admit(4866,196,ROWS), (9809,9591,9792,9799))
    def test_identity_not_name(self):
        with self.assertRaises(ValueError):
            scope.admit(4716,196,ROWS)
    def test_cannot_blindly_accept_partial_subtree(self):
        with self.assertRaises(ValueError):
            scope.admit(4866,196,ROWS[:3])
    def test_duplicates_refused(self):
        with self.assertRaises(ValueError):
            scope.admit(4866,196,ROWS+[ROWS[2]])
    def test_wrong_order_or_slot_material_refused(self):
        wrong=copy.deepcopy(ROWS)
        wrong[3]['slots']=['0']
        for rows in (wrong, list(reversed(ROWS))):
            with self.assertRaises(ValueError):
                scope.admit(4866,196,rows)
    def test_no_unsupported_lighting_or_geometry_state(self):
        for k,v in [('active',False),('enabled',False),('lightmap',0),('dynamic_lightmap',0),
                    ('shadow',3),('extra_stream',True),('static_batch',True),('lod',[1])]:
            with self.subTest(k=k):
                wrong=copy.deepcopy(ROWS)
                wrong[0][k]=v
                with self.assertRaises(ValueError):
                    scope.admit(4866,196,wrong)
    def test_unicode_name_cannot_substitute_mesh(self):
        wrong=copy.deepcopy(ROWS)
        wrong[1]['mesh'] = '1730381604083215889'
        with self.assertRaises(ValueError):
            scope.admit(4866,196,wrong)
