"""Source-only, no Blender: sampling, raw shader identity and ordered slot proof."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from adapters.blender import proof_static as proof
from game_direct_api import dots
if __package__:
    from .test_static_proof import key, make_emission_packet, make_packet, sha, pack
else:
    from test_static_proof import key, make_emission_packet, make_packet, sha, pack


class Sampling(unittest.TestCase):
    # Storage is bottom-up in Blender. The transparent first texel is red, not black.
    pixels = [1., 0., 0., 0., 0., 1., 0., 1., 0., 0., 1., 1., 1., 1., 0., 1.]

    def sample(self, uv, **kw):
        from adapters.blender.material_sampling import expected
        return expected(self.pixels, 2, 2, False, uv, [1, 1, 1], **kw)[0]

    def test_orientation_after_authored_transform_exactly_once(self):
        from adapters.blender.material_sampling import mapped_uv
        # ST before 1-V gives .75, flipping ahead of ST gives 1.25.
        self.assertEqual(mapped_uv((0., .25), (2., 2.), (.25, -.25), "flip_v"), (.25, .75))
        self.assertEqual(self.sample((0., .25), scale=[2., 2.], offset=[.25, -.25],
                                     orientation="flip_v"), (0., 0., 1.))
        self.assertEqual(self.sample((.25, .25)), (1., 0., 0.))

    def test_repeat_clamp_edges_negative_and_zero_alpha(self):
        self.assertEqual(self.sample((-.25, .25)), (0., 1., 0.))
        self.assertEqual(self.sample((-.25, .25), sampler="clamp"), (1., 0., 0.))
        self.assertEqual(self.sample((1., .25)), (.5, .5, 0.))
        self.assertEqual(self.sample((0., .25)), (.5, .5, 0.))
        self.assertEqual(self.sample((1., .25), sampler="clamp"), (0., 1., 0.))
        self.assertEqual(self.sample((.25, -.25), orientation="flip_v"), (1., 0., 0.))

    def test_reject_unconfirmed_modes_or_nonfinite(self):
        for kw in (dict(orientation="flip_u"), dict(sampler="mirror"), dict(scale=[float('nan'), 1])):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.sample((0., .25), **kw)


class MaterialCensus(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest, graph, _ = make_emission_packet(self.root)
        self.selection = dict(graph, root=next(a for a in graph["linked"] if a["type"] == "material"),
                              linked=[a for a in graph["linked"] if a["type"] in ("shader", "texture")],
                              objects=[n for n in graph["objects"] if n["class_id"] in (21, 28, 48)],
                              links=[e for e in graph["links"] if e["from"] == key(5)])

    def classify(self):
        from adapters.blender.material_census import classify
        return classify(self.manifest, self.selection)

    def test_raw_hash_keyword_pass_queue_and_roles(self):
        row = self.classify()
        self.assertEqual(row["recipe"], "wzcorewar-forward-v1")
        self.assertEqual(row["status"], "CANDIDATE")
        self.assertEqual(row["shader_sha256"], proof.CORE_SHADER)
        self.assertEqual(row["textures"][2]["property"], "_EmissivieTexture")
        self.assertEqual(row["textures"][2]["texture_id"], key(8))
        self.assertEqual(row["textures"][1]["texture_id"], None)
        self.assertEqual(row["colors"]["_EmisColor"], [1] * 4)
        self.assertEqual(row["floats"]["_EmissiveIntensity"], 1.7999999523162842)
        saved = deepcopy(self.selection)
        for prop, val in (("keywords", "_CUTOUT"), ("disabled_passes", ["ForwardBase"]), ("render_queue", 2450)):
            self.selection = deepcopy(saved)
            self.selection["objects"][0]["metadata"][prop] = val
            self.assertEqual(self.classify()["status"], "HOLD")
        self.selection = saved
        self.selection["linked"][0]["sha256"] = "0"*64
        self.assertEqual(self.classify()["status"], "HOLD")

    def test_wrong_texture_edge_and_duplicate_external_reference_fail(self):
        self.selection["links"][-1]["to"] = key(7)
        with self.assertRaises(ValueError):
            self.classify()

    def test_no_same_name_material_substitution(self):
        self.selection["root"]["sha256"] = "a"*64
        self.assertEqual(self.classify()["status"], "HOLD")

    def test_repeated_slots_count_per_renderer(self):
        from adapters.blender.material_census import slot_index
        rows = [dict(schema="gdatb.scene.v1", game_id="wz2", build_id="b"*64,
                     renderer_id=key(4), owner_id=key(1), material_ids=[key(5), key(5), None])]
        counts, summary = slot_index(self.manifest, rows, {key(5)})
        self.assertEqual(counts[key(5)], {0: 1, 1: 1})
        self.assertEqual(summary["unresolved"], 1)
        with self.assertRaises(ValueError):
            slot_index(self.manifest, rows * 2, {key(5)})


def make_typed_packet(root, *, emission=False, repeated=False):
    """An owned two-triangle fixture. Distinct slots may share a map or material."""
    m, graph, authored = (make_emission_packet if emission else make_packet)(root)
    scope = dict(game_id=m["game"], build_id=m["build"])
    renderer = graph["objects"][3]["metadata"]
    material = graph["objects"][5]
    if not emission:
        material["metadata"]["textures"][0].update(scale=[2, 2], offset=[.25, -.25])
        second = deepcopy(authored["slots"][0])
        second["slot"] = 1
        other = 5 if repeated else 9
        if not repeated:
            n = deepcopy(material)
            n.update(id=key(other), path_id=str(other))
            n["metadata"]["colors"]["_StandaloneColor"][0] = .125
            graph["objects"].append(n)
            asset = next(a for a in graph["linked"] if a["type"] == "material")
            graph["linked"].append(dict(asset, id=key(other), path_id=str(other), sha256="c"*64))
            graph["links"] += [dict(link, **{"from": key(other)})
                               for link in graph["links"] if link["from"] == material["id"]]
            second["material_id"] = key(other)
            second["colors"][1]["rgba"][0] = .125
        authored["slots"].append(second)
        renderer["materials"].append(dict(file_id=0, path_id=str(other)))
        graph["links"].append({"from": key(4), "relation": "materials[1]", "to": key(other)})
        m["mesh"].update(vertices=4, triangles=2, submeshes=2)
        (root/"mesh.obj").write_bytes(
            b"v 0 0 0\nv 1 0 0\nv 0 1 0\nv 1 1 0\nvt 0 0\nvt 1 0\nvt 0 1\nvt 1 1\n"
            b"vn 0 0 1\nvn 0 0 1\nvn 0 0 1\nvn 0 0 1\ng submesh_0\nf 1/1/1 2/2/2 3/3/3\n"
            b"g submesh_1\nf 2/2/2 4/4/4 3/3/3\n")
    pack(root, m, graph, authored)
    textures, materials = [], []
    for role in ("texture", "emission") if emission else ("texture",):
        t = m[role]
        filename = role + ".png"
        textures.append(dict(schema="gdatb.texture.v1", **scope, texture_id=m["texture_id" if role == "texture" else "emission_texture_id"],
                             source_format=t["format"], payload_sha256=t["payload_sha256"],
                             source=dict(**scope, source_sha256="a"*64, member="test",
                                         path_id="7" if role == "texture" else "8"),
                             source_channels="RGBA", file_mip_count=1,
                             width=2, height=2, mip_count=1, encoding="PNG",
                             color_space="sRGB", alpha="STRAIGHT", orientation="identity",
                             file=filename, sha256=m["files"][filename], wrap_u=1, wrap_v=1, filter_mode=1))
    for slot in authored["slots"]:
        for idx, tex in enumerate(textures):
            prop = proof.EMISSION_PROPERTY if idx else "_MainTex"
            st = next(t for t in material["metadata"]["textures"] if t["property"] == prop)
            materials.append(dict(schema="gdatb.material.v1", **scope, renderer_id=m["renderer_id"],
                                  slot=slot["slot"], material_id=slot["material_id"], property=prop,
                                  shader_sha256=proof.CORE_SHADER if emission else proof._WZ_DIFFUSE,
                                  texture_id=tex["texture_id"], uv_set=0, scale=st["scale"], offset=st["offset"],
                                  sampler="clamp", channel="RGB", node="Emission Color" if idx else "Base Color"))
    typed = dict(schema="gdatb.manifest.v1", profile="gdatb.static.slots.v1", **scope,
                 owner_id=m["owner_id"], renderer_id=m["renderer_id"], mesh_id=m["mesh_id"],
                 mesh=m["mesh"], materials=materials, textures=textures, runtime_verified=False,
                 files=[dict(file=name, type=name.split(".")[-1], sha256=sha) for name, sha in m["files"].items()])
    (root/"manifest.json").write_text(json.dumps(typed))
    return typed


class TypedSlots(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw = make_typed_packet(self.root)

    def reject(self, raw):
        (self.root/"manifest.json").write_text(json.dumps(raw))
        with self.assertRaises(ValueError):
            proof.check_packet(self.root)

    def test_distinct_tints_shared_texture_and_repeated_material(self):
        dots.read_manifest(self.root, "b" * 64)
        packet = proof.check_packet(self.root)
        self.assertEqual(packet["manifest"]["material_ids"], [key(5), key(9)])
        self.assertEqual(packet["manifest"]["texture_ids"], [key(7)])
        self.assertEqual(packet["manifest"]["slots"][0]["texture"]["sampler"], "clamp")
        make_typed_packet(self.root, repeated=True)
        self.assertEqual(proof.check_packet(self.root)["manifest"]["material_ids"], [key(5), key(5)])

    def test_sampler_transform_scope_and_property_must_match(self):
        for table, name, wrong in (
            ("materials", "slot", 1), ("materials", "channel", "R"),
            ("materials", "scale", [1, 1]), ("materials", "offset", [0, 0]),
            ("materials", "property", "_BaseMap"), ("materials", "sampler", "repeat"),
            ("materials", "renderer_id", key(10)), ("materials", "material_id", key(9)),
            ("materials", "uv_set", 1), ("materials", "texture_id", key(5)),
            ("textures", "build_id", "0" * 64), ("textures", "alpha", "PREMUL"),
            ("textures", "color_space", "Display P3"), ("textures", "orientation", "flip_v"),
            ("textures", "filter_mode", 0), ("textures", "wrap_u", 0),
            ("textures", "sha256", "0" * 64), ("textures", "file", "../texture.png"),
            ("textures", "source_format", 1), ("textures", "source_channels", "A"),
            ("textures", "file_mip_count", 2), ("textures", "source", {}),
            ("textures", "sampler", "repeat"),
        ):
            with self.subTest(field=name):
                raw = deepcopy(self.raw)
                raw[table][0][name] = wrong
                self.reject(raw)

    def test_nonlocal_slot_and_extra_nodes_fail(self):
        path = self.root/"selection.json"
        original = json.loads(path.read_text())
        for fault in ("extra", "wrong_material", "duplicate", "dropped"):
            g = deepcopy(original)
            if fault == "extra":
                g["objects"].append(dict(g["objects"][-1], id=key(99), path_id="99"))
            elif fault == "wrong_material":
                g["links"][-1]["to"] = key(5)
            elif fault == "duplicate":
                g["links"].append(g["links"][-1])
            else:
                g["links"].pop(-2)
            path.write_text(json.dumps(g))
            row = next(r for r in self.raw["files"] if r["file"] == "selection.json")
            row["sha256"] = sha(path.read_bytes())
            self.reject(self.raw)

    def test_emission_cannot_become_base(self):
        raw = make_typed_packet(self.root, emission=True)
        self.assertEqual(proof.check_packet(self.root)["manifest"]["texture_ids"], [key(7), key(8)])
        for rows in ("materials", "textures"):
            altered = deepcopy(raw)
            a, b = altered[rows]
            a["texture_id"], b["texture_id"] = b["texture_id"], a["texture_id"]
            self.reject(altered)


class TexturePair(unittest.TestCase):
    def setUp(self):
        import struct
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        row = make_typed_packet(self.root)["textures"][0]
        png = dict(row, source_format=25, file=row["texture_id"]+".png")
        (self.root/png["file"]).write_bytes((self.root/"texture.png").read_bytes())
        # Only descriptor and header integrity are checked here, not DDS pixels.
        raw = bytearray(148 + 16)
        raw[:4] = b"DDS "
        for offset, val in ((4, 124), (12, 2), (16, 2), (28, 1), (76, 32),
                            (128, 98), (132, 3), (140, 1)):
            struct.pack_into("<I", raw, offset, val)
        raw[84:88] = b"DX10"
        dds = dict(png, file=row["texture_id"]+".dds", encoding="DDS",
                   orientation="flip_v", sha256=sha(raw))
        (self.root/dds["file"]).write_bytes(raw)
        self.pair = png, dds

    def load(self, rows):
        from adapters.blender.slot_packet import read_color_pair
        (self.root/"pair.json").write_text(json.dumps(rows))
        return read_color_pair(self.root)

    def test_straight_alpha_reverse_canonical_pair_matches_descriptor(self):
        self.assertEqual(tuple(self.load(self.pair)), self.pair)
        for key, val in (("payload_sha256", "b"*64), ("width", 3), ("color_space", "Non-Color"),
                         ("orientation", "identity"), ("alpha", "PREMULTIPLIED"),
                         ("texture_id", "0"*64), ("file", "../texture.dds"), ("sha256", "3"*64)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load([self.pair[0], dict(self.pair[1], **{key: val})])


class ShaderOracle(unittest.TestCase):
    def test_native_shader_records_are_verified_and_oracle_never_changes_decisions(self):
        from adapters.blender.material_census import read_shaders
        from examples.material_pilot.pass_oracle import join_passes

        with tempfile.TemporaryDirectory() as tmp:
            s, g, _ = make_emission_packet(Path(tmp))
            a = next(a for a in g["linked"] if a["type"] == "shader")
        status = dict(s, counts={"shader": 1})
        def read(_path):
            return {"offset": 0, "total": 1, "items": [a]}
        shaders = list(read_shaders(read, status))
        self.assertEqual(shaders, [a])
        material = dict(shader_kind="shader", shader_id=a["id"], shader_sha256=a["sha256"],
                        recipe=None, reason="unknown", status="HOLD")
        table = {a["id"]: dict(sha256=a["sha256"], passes=[{"name": "FORWARDBASE"}])}
        result = list(join_passes([material], table))[0]
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["passes"], [{"name": "FORWARDBASE"}])
        table[a["id"]]["sha256"] = "a"*64
        with self.assertRaises(ValueError):
            list(join_passes([material], table))
        a["path_id"] = "123"
        with self.assertRaises(ValueError):
            list(read_shaders(read, status))


class TypedSwatches(unittest.TestCase):
    def test_cannot_skip_face_samples_or_hide_emission_error(self):
        from adapters.blender.export_static import check_color_proof
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_typed_packet(root, emission=True)
            packet = proof.check_packet(root)
            view = dict(slot=0, material_id=key(5), uv_centroids=1, backface_culled=True,
                        max_linear_rgb_error=2e-6, chromatic=1,
                        emission=dict(max_linear_rgb_error=0., control_peak=1.8, nonzero_centroids=0))
            report = dict(slots=[view], blend_sha256="4"*64, max_linear_rgb_error=2e-6,
                          uv_centroids=1, chromatic=1, backface_culled=True)
            check_color_proof(packet, report, "4"*64)
            for field, change in (("material_id", key(7)), ("slot", 1), ("uv_centroids", 0),
                                  ("max_linear_rgb_error", 1e-5), ("backface_culled", False)):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    check_color_proof(packet, dict(report, slots=[dict(view, **{field: change})]), "4"*64)
            for field, change in (("control_peak", 0), ("max_linear_rgb_error", float("nan")),
                                  ("max_linear_rgb_error", 1e-5), ("nonzero_centroids", 2)):
                glow = dict(view["emission"], **{field: change})
                with self.subTest(field=field), self.assertRaises(ValueError):
                    check_color_proof(packet, dict(report, slots=[dict(view, emission=glow)]), "4"*64)
            with self.assertRaises(ValueError):
                check_color_proof(packet, report, "a"*64)


class AOProof(unittest.TestCase):
    def test_secondary_uv_requires_digest_source_and_complete_vertex_count(self):
        import struct
        from adapters.blender.slot_packet import check_uv1
        uv = [[0.1, 0.9], [0., 1.], [1., 1.]]
        mesh = dict(id=key(9), member="test", source_sha256="a"*64)
        summary = dict(vertices=3, payload_sha256="e"*64)
        manifest = dict(game="wz2", build="b"*64)
        row = dict(schema="gdatb.uv.v1", game_id="wz2", build_id="b"*64,
                   mesh_id=key(9), source_sha256="a"*64, member="test",
                   payload_sha256="e"*64, vertices=3, layer=1, uv=uv,
                   uv_sha256=sha(b"".join(struct.pack("<ff", *v) for v in uv)))
        self.assertEqual(check_uv1(row, summary, mesh, manifest), uv)
        for field, value in (("layer", 0), ("mesh_id", key(8)), ("source_sha256", "4"*64),
                             ("payload_sha256", "f"*64), ("member", "other"),
                             ("uv", uv[:-1]), ("uv", uv[::-1]), ("uv", [[False, True]] * 3),
                             ("vertices", 2), ("UV", None), ("uv_sha256", "e"*64)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_uv1(dict(row, **{field: value}), summary, mesh, manifest)

    def test_ao_metadata_pins_exponent_red_map_and_secondary_coords(self):
        from adapters.blender.material_census import inspect_rule
        sha, (power, ao) = next(iter(proof.AO_RECIPES.items()))
        mat = dict(keywords="", disabled_passes=[], render_queue=-1,
                   colors={"_StandaloneColor": [1] * 4, "_EmisColor": [1] * 4},
                   floats={"_EmissiveIntensity": 1, "_AOIntensity": power})
        roles = {"_MainTex": proof.AO_BASE, proof.EMISSION_PROPERTY: proof.AO_GLOW,
                 "_AO": ao, "_texcoord": None, "_texcoord2": None}
        textures = [dict(property=k, texture_id=v, type="texture", file_id=0,
                         scale=[1, 1], offset=[0, 0]) for k, v in roles.items()]
        self.assertEqual(inspect_rule(proof.AO_SHADER, sha, mat, textures)[0], "wzcorewar-ao-v1")
        for variant, maps in ((sha, textures[:-1]), ("9" * 64, textures),
                              (sha, [dict(textures[0], texture_id=key(9)), *textures[1:]])):
            self.assertIsNone(inspect_rule(proof.AO_SHADER, variant, mat, maps)[0])
        mat["floats"]["_AOIntensity"] = 0.5
        self.assertIsNone(inspect_rule(proof.AO_SHADER, sha, mat, textures)[0])
