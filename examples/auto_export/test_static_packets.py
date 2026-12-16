"""Only owned, one-triangle synthetic fixtures. No READY or proprietary files."""
from pathlib import Path
import os
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import auto_export as worker
import test_dots_batch as fixture
from game_direct_api import dots_v2 as envelope, library_gate as gate, static_packets as packets
from test_static_proof import make_packet, make_emission_packet, key


class Packets(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.recipe=dict(build="b"*64,toolchain_sha256="f"*64,encoding="PNG",
                         blender_version="Blender 5.3.1",recipe_version="object-local-material.2",
                         retain_packets=True)
        self.store=packets.PacketStore(self.root,self.recipe)
        self.previews=[]

    def prepare(self, producer):
        source=self.root/producer.__name__
        doc,graph,_=producer(source)
        item=fixture.census.instance_row(doc,"test",0,graph,profile="expanded")
        case=worker.plan([item],1,self.recipe["build"])[0]
        vid=case["variant_id"]
        out=dict(case,status="PREVIEW",attempted=True,runtime_verified=False,
                 artifact_sha256=key(10),receipt_sha256=key(11),rgb_sha256=key(12),
                 native_manifest_sha256=gate.file_hash(source/"manifest.json"))
        return source,case,out

    def keep(self, producer=make_emission_packet):
        source,case,out=self.prepare(producer)
        out.update(self.store.keep(source,case,out))
        shutil.rmtree(source)
        path=self.root/"static-packets"/case["variant_id"]
        return path,case,out

    def test_exact_exchange_rechecked_signed_path_and_every_role(self):
        path,case,out=self.keep()
        proof=packets.packet_proof(path,case,out,self.recipe)
        job=proof["job"]
        self.assertEqual(out["packet_job_sha256"],envelope.validate_job(job,"wz2","b"*64))
        self.assertEqual(job["dependencies"][0]["source"]["path_id"],"-9007199254740993")
        self.assertEqual([q["role"] for q in job["dependencies"]],
                         ["mesh","material","shader","texture","emission_texture"])
        self.assertEqual(proof["receipt"]["sha256"],out["artifact_sha256"])
        envelope.validate(**proof,game_id="wz2",build_id="b"*64)
        self.assertTrue(all(not p.stat().st_mode & 0o222 for p in path.iterdir()))
        for k in ("shader_id","mesh_id","material_id","owner_id","renderer_id","texture_id",
                  "variant_id","dependency_sha256","emission_texture_id"):
            with self.subTest(k=k),self.assertRaises(ValueError):
                packets.packet_proof(path,dict(case,**{k:key(99)}),out,self.recipe)
        with self.assertRaises(ValueError):
            packets.packet_proof(path,case,out,dict(self.recipe,blender_version="Blender 0.0"))
        with self.assertRaises(ValueError):
            packets.packet_proof(path,case,dict(out,texture_roles=[{}]),self.recipe)
        extra=path/"shadow"
        extra.touch()
        with self.assertRaises(ValueError):
            packets.packet_proof(path,case,out,self.recipe)
        extra.unlink()
        leaf=path/"mesh.obj"
        leaf.chmod(0o600)
        leaf.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            packets.packet_proof(path,case,out,self.recipe)

    def test_reuse_mesh_only_when_both_identity_and_payload_match(self):
        a,case,out=self.keep(make_packet)
        b,other,extra=self.keep()
        self.assertNotEqual(a,b)
        self.assertTrue((a/"mesh.obj").samefile(b/"mesh.obj"))
        self.assertFalse((a/"texture.png").samefile(b/"texture.png")) # different format
        self.assertFalse((a/"authored.json").samefile(b/"authored.json"))
        self.store.discard(case)
        self.assertFalse(a.exists())
        packets.packet_proof(b,other,extra,self.recipe)

    def test_abort_cross_run_linked_input_or_bad_manifest(self):
        source,case,out=self.prepare(make_emission_packet)
        os.link(source/"mesh.obj",self.root/"foreign")
        with self.assertRaises(ValueError):
            self.store.keep(source,case,out)
        self.assertFalse(any((self.root/"static-packets").iterdir()))
        (self.root/"foreign").unlink()
        with self.assertRaises(ValueError):
            self.store.keep(source,case,dict(out,native_manifest_sha256=key(75)))
        self.assertFalse(any((self.root/"static-packets").iterdir()))

    def test_scope_and_admission(self):
        import export_batch as batch
        parse=batch.parser().parse_args
        for opts in (["--supplemental"],["--profile","expanded","--supplemental-tint"],
                     ["--texture-report","elsewhere.json"]):
            with self.assertRaises(ValueError):
                batch.options(parse(opts))
        args=parse(["--profile","expanded","--supplemental","--supplemental-tint","--retain-packets"])
        self.assertTrue(batch.options(args)["supplemental_tint"])

    def test_typed_only_when_both_reviewed_and_explicit(self):
        from adapters.blender import proof_static as shaders
        import qa_auto_ledger as qa
        doc,graph,_=make_emission_packet(self.root/"example")
        def row(profile="expanded", enabled=True):
            return fixture.census.instance_row(doc,"test",0,graph,profile=profile,supplemental=enabled)
        self.assertNotIn("typed_slots",row())
        linked={x["type"]:x for x in graph["linked"]}
        linked["material"]["sha256"]=shaders.NOFOG_MATERIAL
        linked["shader"]["sha256"]=shaders.NOFOG_SHADER
        metadata=graph["objects"][5]["metadata"]
        metadata["keywords"]=shaders._NOFOG_KEYWORDS
        metadata["floats"]["_EmissiveIntensity"]=6.0
        self.assertEqual(row(enabled=False)["status"],"HOLD")
        self.assertEqual(row(profile="all")["status"],"HOLD")
        extra=row()
        self.assertEqual(extra["cohort"],"supplemental")
        self.assertIs(extra["typed_slots"],True)
        self.assertNotIn("supplemental_tint",extra)
        planned=worker.plan([extra],1,doc["build"])[0]
        fields,vid=qa._object_local(doc,extra,"expanded")
        self.assertEqual(dict({k:extra[k] for k in fields},instances=1,variant_id=vid),planned)
        for attack in (dict(typed_slots=False),dict(supplemental_tint=True),
                       dict(cohort="base"),dict(ao_texture_id=key(42))):
            bad=dict(extra,**attack)
            with self.assertRaises(ValueError):
                qa._object_local(doc,bad,"expanded")
        linked["material"]["sha256"]=key(78)
        self.assertEqual(row()["status"],"HOLD")

    def test_all_aliases_preserved_resealing_cannot_claim_wrong_source(self):
        from batch_seal import _exchange
        from game_direct_api.static_streams import writer
        from test_batch_census import new_owner
        from adapters.blender.proof_static import check_packet
        path,case,out=self.keep()
        batch=self.root/"batch"
        leaf=batch/"PREVIEW"/case["variant_id"]
        leaf.mkdir(parents=True)
        for file,field in (("asset.blend","artifact_sha256"),("receipt.json","receipt_sha256"),("rgb.json","rgb_sha256")):
            (leaf/file).write_bytes(file.encode())
            out[field]=gate.file_hash(leaf/file)
        out.update(ordinal=0,asset_path="PREVIEW/"+case["variant_id"]+"/asset.blend",cache_key=key(1),
                   name="mesh",cache="miss",packed_texture_sha256=key(13),packed_emission_sha256=key(14))
        out["packet_receipt_sha256"]=envelope.digest(dict(schema="gdatb.receipt.v2",
            job_sha256=out["packet_job_sha256"],status="PREVIEW",runtime_verified=False,
            reason="Object-local representative; no runtime or scene-placement claim",
            sha256=out["artifact_sha256"],evidence=dict(packet=out["native_manifest_sha256"],
                blender=out["receipt_sha256"],rgb=out["rgb_sha256"])))
        checked=check_packet(path)
        meta,g=checked["manifest"],checked["selection"]
        alias=new_owner(g,17)
        alias["objects"][1]["metadata"]["position"]=[1.,2.,3.]
        items=[dict(fixture.census.instance_row(meta,"test",i,graph,profile="expanded"),
                   variant_id=case["variant_id"],representative_owner_id=case["owner_id"])
               for i,graph in enumerate((g,alias))]
        case["instances"]=out["instances"]=2
        _,public,_=_exchange(case,out,self.recipe)
        (batch/"outcome.jsonl").write_bytes(gate.encode(out))
        (self.root/"records.jsonl").write_bytes(gate.encode(public))
        census=self.root/"census";census.mkdir()
        def seal():
            placement=[dict({k:row[k] for k in packets.PLACEMENT},status=public["status"],sha256=public["sha256"],
                            runtime_verified=False,scope=packets.SCOPE) for row in items]
            (self.root/"placements.jsonl").write_bytes(b"".join(map(gate.encode,placement)))
            raw=census/"instances.jsonl.gz"
            raw.unlink(missing_ok=True)
            with writer(census/"instances.jsonl",compact=True) as w: w.write(b"".join(map(gate.encode,items)))
            (census/"summary.json").write_bytes(gate.encode(dict(schema="gdatb.census.v1",profile="expanded",
                 coverage_complete=True,runtime_verified=False,build=meta["build"],files={raw.name:gate.file_hash(raw)})))
            files={n:gate.file_hash(self.root/n) for n in ("census/summary.json","batch/outcome.jsonl",
                                                           "records.jsonl","placements.jsonl")}
            (self.root/"summary.json").write_bytes(gate.encode(dict(schema="gdatb.batch.v1",
                 recipe=self.recipe,profile="expanded",build_id=meta["build"],scene_placements=2,
                 candidate_placements=2,verified_sources=77,unique_variants=1,runtime_verified=False,
                 ready=0,files=files,statuses={"PREVIEW":1},files_verified=1)))
        def read():
            with patch.object(gate,"BUILD",meta["build"]):
                return list(packets.verified_static_packets(self.root))
        seal()
        a,b=read()
        self.assertEqual(a[1:],b[1:])
        self.assertNotEqual(a[0]["transform"],b[0]["transform"])
        self.assertNotEqual(a[0]["owner_id"],b[0]["owner_id"])
        self.assertEqual(a[0]["owner_id"],b[0]["representative_owner_id"])
        items[1]["renderer_id"]=key(98)
        seal()
        with self.assertRaises(ValueError): read()

    def test_v1_receipt_includes_v2_binding_but_never_ready(self):
        from batch_seal import _exchange
        path,case,out=self.keep()
        out.update(ordinal=0,asset_path="PREVIEW/"+case["variant_id"]+"/asset.blend",cache_key=key(1),
                   name="mesh",cache="miss",packed_texture_sha256=key(13),packed_emission_sha256=key(14))
        _,row,receipt=_exchange(case,out,self.recipe)
        self.assertEqual(row["status"],"PREVIEW")
        self.assertEqual(receipt["checks"]["packet_job_sha256"],out["packet_job_sha256"])
        self.assertEqual(receipt["checks"]["packet_receipt_sha256"],out["packet_receipt_sha256"])

    def test_prefab_refuses_scene_workers_shared_path_or_nonempty_scratch(self):
        from game_direct_api import prefab_worker as prefab
        from adapters.blender.proof_static import check_packet
        path,case,out=self.keep()
        with self.assertRaises(ValueError): prefab.prefab_case(check_packet(path))
        private=self.root/"scratch"
        private.mkdir(mode=0o755)
        private.chmod(0o755)
        with self.assertRaises(ValueError): prefab._private(private,self.root/"source")
        private.chmod(0o700)
        self.assertEqual(prefab._private(private,self.root/"source"),private)
        with self.assertRaises(ValueError): prefab._private(private,self.root)
        (private/"keep").write_text("previous")
        with self.assertRaises(ValueError): prefab._private(private,self.root/"source")
        self.assertEqual((private/"keep").read_text(),"previous")
