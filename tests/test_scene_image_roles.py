"""Detached map checks must not collapse two uses of the same texture ID."""
from hashlib import sha256
from types import SimpleNamespace as Attr
import unittest

from adapters.blender import scene_rig


class Image(dict):
    __hash__ = object.__hash__
    __eq__ = object.__eq__

    def __init__(self, alpha, raw=b"same"):
        super().__init__(gdatb_texture_id="a"*64)
        self.packed_file = Attr(data=raw)
        self.packed_files = [self.packed_file]
        self.alpha_mode = alpha
        self.source = "FILE"
        self.is_dirty = False
        self.colorspace_settings = Attr(name="sRGB")


class Mesh(dict):
    type = "MESH"

    def __init__(self, image, actor=False):
        super().__init__(gdatb_actor_root="b"*64 if actor else None)
        node = Attr(type="TEX_IMAGE", image=image, mute=False)
        self.material_slots = [Attr(material=Attr(node_tree=Attr(nodes=[node]), as_pointer=lambda: id(self)))]


class RoleWitness(unittest.TestCase):
    def setUp(self):
        self.static, self.actor = Image("NONE"), Image("CHANNEL_PACKED")
        self.objects = [Mesh(self.static), Mesh(self.actor, True)]
        self.images = [self.static, self.actor]
        packed = {"a"*64:sha256(b"same").hexdigest()}
        self.proof = dict(images=1, image_datablocks=2, packed_sha256=packed,
                          rig_check=dict(packed=packed))

    def roles(self):
        return scene_rig.image_roles(self.images, self.objects)

    def test_same_pixels_two_roles(self):
        roles = self.roles()
        self.assertEqual(len(roles),2)
        self.assertEqual([r["alpha_mode"] for r in roles], ["CHANNEL_PACKED","NONE"])
        self.images.reverse()
        self.assertEqual(self.roles(),roles)
        scene_rig.check_roles(dict(self.proof,image_roles=roles),self.roles())

    def test_wrong_or_unused_role(self):
        self.objects[0] = Mesh(self.actor)
        self.assertRaises(ValueError,self.roles)
        self.objects[0] = Mesh(self.static)
        self.images.append(Image("NONE"))
        self.assertRaises(ValueError,self.roles)
        self.images.pop()
        self.objects.pop()
        self.assertRaises(ValueError,self.roles)

    def test_mismatched_packed_bytes_or_color_space(self):
        proof = dict(self.proof,image_roles=self.roles())
        self.static.colorspace_settings.name = "Non-Color"
        self.assertRaises(ValueError,scene_rig.check_roles,proof,self.roles())
        self.static.packed_file.data = b"tampered"
        self.assertRaises(ValueError,self.roles)

    def test_forged_counts_or_manifest(self):
        roles = self.roles()
        proof = dict(self.proof,image_roles=roles)
        for key,value in (("image_roles",roles[:1]),("images",2),("image_datablocks",1),
                          ("packed_sha256",{}),("rig_check",dict(packed={}))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                scene_rig.check_roles(dict(proof,**{key:value}),roles)
