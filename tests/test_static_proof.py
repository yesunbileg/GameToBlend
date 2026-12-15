"""Owned one-triangle fixture for the native-packet-to-Blender boundary."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zlib


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(i, build="b"*64):
    identity = dict(game_id="wz2", build_id=build, source_sha256="a"*64,
                    serialized_file="test", path_id=i)
    return sha(json.dumps([identity, None], separators=(",", ":")).encode())


def png():
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    data = b"\0\xff\0\0\xff\0\xff\0\xff\0\0\0\xff\xff\xff\xff\0\xff"
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(data)) + chunk(b"IEND", b""))


def make_packet(directory):
    root = Path(directory)
    root.mkdir(exist_ok=True)
    mesh = -9007199254740993
    nodes, assets, links = [], {}, []

    def node(i, cls, kind=None, **meta):
        data = dict(id=key(i), source_sha256="a"*64, member="test", path_id=str(i))
        if kind:
            assets[i] = dict(data, name=kind, type=kind, size=1, media_id=None,
                             sha256=sha(bytes([cls])), authored_paths=[])
        record = dict(data, class_id=cls)
        if meta:
            record["metadata"] = meta
        nodes.append(record)
        return record

    def ref(i, relation=None):
        ptr = dict(file_id=0, path_id=str(i))
        if relation:
            ptr["relation"] = relation
        return ptr

    def link(i, relation, j):
        links.append(dict(relation=relation, **{"from": key(i), "to": key(j)}))

    node(1, 1, "instance", active_self=True, name="instance",
         refs=[ref(i, "m_Component") for i in (2, 3, 4)])
    for i in (2, 3, 4):
        link(1, "m_Component", i)
    transform = node(2, 4, game_object=ref(1), position=[0, 0, 0], rotation=[0, 0, 0, 1],
                     scale=[1, 1, 1], father=ref(0))
    transform["initial_hierarchy"] = dict(active_in_hierarchy=True, parents=[])
    link(2, "game_object", 1)
    node(3, 33, refs=[ref(1, "m_GameObject"), ref(mesh, "m_Mesh")])
    link(3, "m_Mesh", mesh)
    node(4, 23, class_id=23, game_object=ref(1), flags=[1, 1, 0, 1, 0, 0, 0, 0],
         materials=[ref(5)], static_batch_fields=[0, 0], static_batch_root=ref(0),
         additional_vertex_streams=ref(0))
    link(4, "materials[0]", 5)
    node(mesh, 43, "mesh")
    tint = [0.75, 0.5, 0.375, 1.]
    node(5, 21, "material", shader=ref(6), colors={"_Color": [1., 1., 1., 1.],
         "_StandaloneColor": tint}, floats={}, render_queue=-1, keywords="", disabled_passes=[],
         tags=[], double_sided_gi=False, instancing=False, lightmap_flags=4,
         textures=[dict(property="_MainTex", texture=ref(7), scale=[1, 1], offset=[0, 0]),
                   dict(property="_texcoord", texture=ref(0), scale=[1, 1], offset=[0, 0])])
    link(5, "shader", 6)
    link(5, "textures[0].texture", 7)
    node(6, 48, "shader")
    # Only a test double for the reviewed shader metadata; no game bytes.
    assets[6]["sha256"] = "75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"
    node(7, 28, "texture")
    selection = dict(root=assets.pop(1), evidence="SERIALIZED_REFERENCES",
                     linked=list(assets.values()), objects=nodes, links=links,
                     unresolved=[], truncated=False, unexpanded_classes={"48":1})
    slot = dict(slot=0, material_id=key(5), shader_id=key(6),
                colors=[dict(property="_Color", rgba=[1., 1., 1., 1.]),
                        dict(property="_StandaloneColor", rgba=list(tint))], floats=[],
                textures=[dict(property="_MainTex", texture_id=key(7)),
                          dict(property="_texcoord", texture_id="unbound")])
    authored = dict(game="wz2", build="b"*64, renderer_id=key(4), slots=[slot])
    manifest = dict(schema="gdatb.static.v1", game="wz2", build="b"*64,
                    owner_id=key(1), renderer_id=key(4), mesh_id=key(mesh), texture_id=key(7),
                    main_property="_MainTex", files={},
                    mesh=dict(source="mognol/test", vertices=3, triangles=1,
                              submeshes=1, normals=True, uv0=True, payload_sha256="9"*64),
                    texture=dict(source="mognol/test", width=2, height=2, format=4,
                                 color_space=1, payload_sha256="8"*64))
    (root/"mesh.obj").write_bytes(
        b"v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\n"
        b"vn 0 0 1\nvn 0 0 1\nvn 0 0 1\ng submesh_0\nf 1/1/1 2/2/2 3/3/3\n")
    (root/"texture.png").write_bytes(png())
    pack(root, manifest, selection, authored)
    return manifest, selection, authored


def pack(root, manifest, selection, authored):
    for name, obj in (("selection.json", selection), ("authored.json", authored)):
        (root/name).write_text(json.dumps(obj), encoding="utf-8")
    manifest["files"] = {name: sha((root/name).read_bytes()) for name in
                         ("selection.json", "authored.json", "mesh.obj", "texture.png")}
    (root/"manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class StaticProof(unittest.TestCase):
    def setUp(self):
        from adapters.blender.proof_static import check_packet
        self.check = check_packet
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.m, self.s, self.a = make_packet(self.root)

    def rejected(self):
        pack(self.root, self.m, self.s, self.a)
        with self.assertRaises(ValueError):
            self.check(self.root)

    def test_exact_signed_identity(self):
        row = self.check(self.root)["geometry"]
        self.assertEqual(str(row["path_id"]), "-9007199254740993")
        self.assertEqual(row["result"]["sha256"], sha((self.root/"mesh.obj").read_bytes()))

    def test_member_cannot_change(self):
        self.s["objects"][4]["member"] = "other"
        self.rejected()

    def test_wrong_mesh_target(self):
        self.s["objects"][2]["metadata"]["refs"][1]["path_id"] = "7"
        self.rejected()

    def test_multiplicity_matters(self):
        self.s["links"].append(self.s["links"][-1])
        self.rejected()

    def test_material_cannot_cross_link(self):
        self.a["slots"][0]["textures"][0]["texture_id"] = key(6)
        self.rejected()

    def test_changed_tint_cannot_pass(self):
        self.a["slots"][0]["colors"][0]["rgba"][2] = 0
        self.rejected()

    def test_unsupported_uv_transform(self):
        self.s["objects"][5]["metadata"]["textures"][0]["offset"][0] = 0.25
        self.rejected()

    def test_hash_and_symlink(self):
        tex = self.root/"texture.png"
        tex.write_bytes(b"not a PNG")
        with self.assertRaises(ValueError):
            self.check(self.root)
        tex.unlink()
        (self.root/"real.png").write_bytes(png())
        tex.symlink_to("real.png")
        with self.assertRaises(ValueError):
            self.check(self.root)

    def test_no_geometry_without_uv(self):
        self.m["mesh"]["uv0"] = False
        self.rejected()

    def test_renderer_disabled(self):
        self.s["objects"][3]["metadata"]["flags"][0] = 0
        self.rejected()

    def test_unresolved_and_truncated(self):
        self.s["truncated"] = True
        self.rejected()
        self.s["truncated"] = False
        self.s["unresolved"].append({})
        self.rejected()

    def test_accept_native_bc7_base_map(self):
        self.m["texture"]["format"] = 25
        pack(self.root, self.m, self.s, self.a)
        self.assertEqual(self.check(self.root)["manifest"]["texture"]["format"], 25)

    def test_reject_non_native_rgb_format(self):
        for fmt in (1, 24, 26, 27, 25.0, "25"):
            with self.subTest(fmt=fmt):
                self.m["texture"]["format"] = fmt
                self.rejected()

    def test_reject_second_bound_map(self):
        tex = self.s["objects"][5]["metadata"]["textures"]
        tex.append(dict(tex[0], property="_AO"))
        self.a["slots"][0]["textures"].append(dict(property="_AO", texture_id=key(7)))
        self.s["links"].append(dict(self.s["links"][-1], relation="textures[2].texture"))
        self.rejected()

    def test_extra_node_not_silently_dropped(self):
        self.s["objects"].append(dict(self.s["objects"][7], path_id="999", id=key(999)))
        self.rejected()

    def test_duplicate_json_key_rejected(self):
        path = self.root/"manifest.json"
        path.write_bytes(b'{"schema":"shadow",' + path.read_bytes()[1:])
        with self.assertRaises(ValueError):
            self.check(self.root)

    def test_reviewed_shader_requires_identity_texcoord(self):
        mat = self.s["objects"][5]["metadata"]
        mat["textures"][1]["scale"][1] = -1
        self.rejected()
        mat["textures"].pop()
        self.a["slots"][0]["textures"].pop()
        self.rejected()

    def test_different_shader_bytes_fail_closed(self):
        shader = next(row for row in self.s["linked"] if row["type"] == "shader")
        shader["sha256"] = "0"*64
        self.rejected()

    def test_reject_missing_tint_even_if_white_color_exists(self):
        del self.s["objects"][5]["metadata"]["colors"]["_StandaloneColor"]
        self.a["slots"][0]["colors"].pop()
        self.rejected()
