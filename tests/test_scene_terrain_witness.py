"""Exact ordered PPtrs for two RoadCityOfSun terrain recipes."""
import copy
import unittest
from game_direct_api import scene_terrain_witness as terrain


def material(key="road"):
    cab, path, scale = terrain.MATERIALS[key]
    slots = []
    for role, i, factor in (("_MainTex", terrain.MAIN, 1.), ("_SecondTex", path, scale)):
        slots.append((role, dict(m_Texture={"cab":terrain.TEXTURE_CAB, "path":i},
                                 m_Scale={"x":factor,"y":factor}, m_Offset={"x":0.,"y":0.})))
    slots.append(("_texcoord",dict(m_Texture={"cab":cab,"path":0})))
    return dict(m_Shader={"cab":terrain.SHADER[0],"path":terrain.SHADER[1]},
                m_SavedProperties=dict(m_TexEnvs=slots))


def ref(ptr):
    return ptr["cab"], ptr["path"]


class TerrainWitness(unittest.TestCase):
    def test_two_texture_roles_are_ordered_and_terrain_tiling_is_not_lost(self):
        for key, factor in (("road",1.),("terrain",100.)):
            links=terrain.roles(material(key),key,ref)
            self.assertEqual([x["role"] for x in links],["_MainTex","_SecondTex"])
            self.assertEqual(links[1]["scale"],[factor,factor])
            self.assertNotEqual(links[0]["source"],links[1]["source"])

    def test_null_or_wrong_texture_ptr_fails(self):
        for bad in (0,terrain.MATERIALS["terrain"][1]):
            d=material()
            d["m_SavedProperties"]["m_TexEnvs"][1][1]["m_Texture"]["path"]=bad
            self.assertRaises(ValueError,terrain.roles,d,"road",ref)

    def test_extra_or_duplicate_nonnull_role_is_rejected(self):
        d=material()
        src=copy.deepcopy(d["m_SavedProperties"]["m_TexEnvs"][0][1])
        for name in ("_ThirdTex","_MainTex"):
            changed=copy.deepcopy(d)
            changed["m_SavedProperties"]["m_TexEnvs"].append((name,src))
            self.assertRaises(ValueError,terrain.roles,changed,"road",ref)

    def test_modified_scale_or_shader_fails(self):
        d=material("terrain")
        d["m_SavedProperties"]["m_TexEnvs"][1][1]["m_Scale"]["x"]=1
        self.assertRaises(ValueError,terrain.roles,d,"terrain",ref)
        d=material()
        d["m_Shader"]["path"]+=1
        self.assertRaises(ValueError,terrain.roles,d,"road",ref)
