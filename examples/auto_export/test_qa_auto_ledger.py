"""Fixture-only regressions for the independent GDATB QA reader. Not new exports."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json, os, shutil, unittest
from qa_auto_ledger import census,fh,hid,run

ROOT=os.environ.get("GDATB_WHEEL_FIXTURE")
N=lambda x: format(x,"064x")
IDS=("owner_id","renderer_id","mesh_id","material_id","texture_id")
def text(obj): return json.dumps(obj,separators=(",",":"),sort_keys=True,allow_nan=False)+"\n"
def doc(path,obj): path.write_text(text(obj))
def jsonl(path, objs): path.write_text("".join(map(text,objs)))

@unittest.skipUnless(ROOT, "set GDATB_WHEEL_FIXTURE to the verified wheel with its receipts")
class LedgerQA(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory(prefix="qa-offline-ledger-test-"); self.addCleanup(d.cleanup)
        self.a=Path(d.name)/"census"; self.z=Path(d.name)/"run"; self.a.mkdir(); self.z.mkdir()
        (self.z/"PREVIEW").mkdir();(self.z/"packets").mkdir()
        self.p=json.loads((Path(ROOT)/"wheel-receipt.json").read_bytes())
        self.rgb=json.loads(next(x.split(" ",1)[1] for x in (Path(ROOT)/"wheel-swatch.log").read_text().splitlines() if x.startswith("CPU_SWATCH_PASS ")))
        self.base=dict(game=self.p["game"],build=self.p["build"],verified_sources=77,scenes=2,instances=4,assets=4,counts={"mesh":1,"material":2,"texture":1})
        self.rep={k:self.p[k] for k in IDS if k!="material_id"}|{"material_id":self.p["material"]["material_id"]}
        self.rep2=dict(self.rep,owner_id=N(21),renderer_id=N(31),material_id=N(400))
        for q in (self.rep,self.rep2):
            q["variant_id"]=hid(["gdatb-static-object-local-v1",self.base["build"],*[q[x] for x in IDS[-3:]]])
        v=self.rep
        a=dict(v,scene="A",offset=0,scope="scene_instance",status="CANDIDATE",reason="metadata only",
               representative_owner_id=v["owner_id"])
        self.placements=[a,dict(scene="A",offset=1,scope="scene_instance",owner_id=N(310),status="HOLD",reason="out of scope"),
            dict(a,scene="B",offset=0,owner_id=N(22),renderer_id=N(32)),
            dict(a,**self.rep2|{"scene":"B","offset":1,"representative_owner_id":self.rep2["owner_id"]})]
        self.catalog=[dict(scope="catalog_asset",offset=i,id=k,type=t,status="DEPENDENCY",reason="dependency only") for i,(t,k) in enumerate(
            ((k.removesuffix("_id"),v[k]) for k in IDS[-3:]))]
        self.catalog.append(dict(self.catalog[1],offset=3,id=N(400)))
        self.cs=dict(schema="gdatb.census.v1",scope="LOCAL_SERIALIZED_METADATA",game=self.p["game"],build=self.p["build"],
                     verified_sources=77,coverage_complete=True,blender_outputs_verified=0,ready=False,runtime_verified=False,
                     scenes=[dict(scene="A",expected=2,missing_identity=0,candidates=1),dict(scene="B",expected=2,missing_identity=0,candidates=2)],
                     instances=dict(expected=4,routed=4,mapped=4,missing_identity=0,duplicates=0,candidates=3,held=1,unique_object_local_variants=2,
                                    variant_aliases=1,hold_reasons={"out of scope":1}),
                     catalog=dict(expected=4,routed=4,mapped=4,missing_identity=0,duplicates=0,statuses={"DEPENDENCY":4},by_type=self.base["counts"]))
        self.cfiles()
        leaf=self.z/"PREVIEW"/v["variant_id"]; leaf.mkdir();self.leaf=leaf
        shutil.copyfile(Path(ROOT)/"WinterForest-Wheel.blend",leaf/"asset.blend")
        doc(leaf/"receipt.json",self.p); doc(leaf/"rgb.json",self.rgb)
        self.y=dict(v,instances=2,status="PREVIEW",asset_path=f"PREVIEW/{v['variant_id']}/asset.blend",vertices=self.p["vertices"],triangles=self.p["triangles"],
             artifact_sha256=fh(leaf/"asset.blend"),receipt_sha256=fh(leaf/"receipt.json"),rgb_sha256=fh(leaf/"rgb.json"),ready=False,runtime_verified=False,
             bytes=sum(x.stat().st_size for x in leaf.iterdir()),attempted=True,
             native_manifest_sha256=self.p["manifest_sha256"],packed_texture_sha256=self.p["material"]["packed_sha256"],
             private_path_matches={"desktop":0,"file_uri":0,"linux":0})
        self.outcomes=sorted([self.y,dict(self.rep2,instances=1,status="NOT_RUN_BUDGET",reason="job cap",attempted=False)],key=lambda x:x["variant_id"])
        self.rs=dict(schema="gdatb.static-auto.v1",build=self.p["build"],verified_sources=77,full_index_rows=4,catalog_assets=4,
                     catalog_types=self.base["counts"],metadata_candidate_placements=3,independent_static_variants=2,attempted=1,
                     statuses={"PREVIEW":1,"NOT_RUN_BUDGET":1},reasons={"job cap":1},author_scope="OBJECT_LOCAL_ONLY",
                     ready=0,native_action_verified=False,runtime_verified=False,retained_bytes=self.y["bytes"],
                     limits={"max_mib":1,"max_jobs":1,"max_seconds":30},elapsed_seconds=0.03)
        self.ro()
    def cfiles(self):
        doc(self.a/"status.json",self.base);jsonl(self.a/"instances.jsonl",self.placements);jsonl(self.a/"assets.jsonl",self.catalog)
        self.cs["files"]={fn:fh(self.a/fn) for fn in ("status.json","instances.jsonl","assets.jsonl")}
        doc(self.a/"summary.json",self.cs)
    def ro(self):
        jsonl(self.z/"outcome.jsonl",self.outcomes);doc(self.z/"summary.json",self.rs)
    def verify(self):
        b,g,c=census(self.a,self.p["build"])
        return run(self.z,b,g,c)
    def test_positive_exact_wheel_fixture_not_new(self):
        a=self.verify()
        self.assertEqual((a["preview_verified"],a["budget_denied"],a["metadata_holds"],a["alias_count"]),(1,1,1,1))
    def test_duplicate_slot_rehashed(self):
        self.placements[1]["offset"]=0;self.cfiles()
        with self.assertRaisesRegex(ValueError,"scene/slot"):self.verify()
    def test_misreported_scene_denominator_rehashed(self):
        self.cs["scenes"][0]["expected"]=3; self.cs["scenes"][1]["expected"]=1; self.cfiles()
        with self.assertRaisesRegex(ValueError,"scene/slot"):self.verify()
    def test_census_positive_claim_with_modified_file(self):
        self.placements[0]["reason"]="different notice"
        jsonl(self.a/"instances.jsonl",self.placements)
        with self.assertRaisesRegex(ValueError,"hashes differ"):self.verify()
    def test_unknown_wrong_catalog_class_rehashed(self):
        self.catalog[2]["type"]="material"
        self.base["counts"]={"mesh":1,"material":3};self.cfiles()
        with self.assertRaisesRegex(ValueError,"exact typed catalog"):self.verify()
    def test_variant_misbinding(self):
        self.placements[2]["material_id"]=N(400);self.cfiles()
        with self.assertRaisesRegex(ValueError,"versioned object-local variant"):self.verify()
    def test_representative_changed(self):
        self.placements[2]["representative_owner_id"]=self.placements[2]["owner_id"]; self.cfiles()
        with self.assertRaisesRegex(ValueError,"false representative"):self.verify()
    def test_unclassified_owner_cannot_fake_preview(self):
        self.outcomes=self.outcomes[:1];self.ro()
        with self.assertRaisesRegex(ValueError,"missing rows|undeclared artifact"):self.verify()
    def test_false_ready(self):
        self.y["ready"]=True;self.ro()
        with self.assertRaisesRegex(ValueError,"unverified preview"):self.verify()
    def test_borrowed_material_receipt_even_if_rehashed(self):
        b=dict(self.p,material=dict(self.p["material"],material_id=N(400)))
        doc(self.leaf/"receipt.json",b);self.y["receipt_sha256"]=fh(self.leaf/"receipt.json");self.ro()
        with self.assertRaisesRegex(ValueError,"different build/source/mat"):self.verify()
    def test_cpu_receipt_wrong_artifact_rehashed(self):
        doc(self.leaf/"rgb.json",dict(self.rgb,blend_sha256=N(777)));self.y["rgb_sha256"]=fh(self.leaf/"rgb.json");self.ro()
        with self.assertRaisesRegex(ValueError,"CPU source color"):self.verify()
    def test_no_leftover_packet_payload(self):
        (self.z/"packets"/"one-byte-fixture").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError,"source payload left"):self.verify()
    def test_not_run_artifact_disallowed(self):
        q=next(x for x in self.outcomes if x["status"]=="NOT_RUN_BUDGET");q["asset_path"]="not-approved";self.ro()
        with self.assertRaisesRegex(ValueError,"non-preview"):self.verify()
    def test_attempted_cannot_be_str(self):
        self.y["attempted"]="yes";self.ro()
        with self.assertRaisesRegex(ValueError,"wrong per-variant execution state"):self.verify()
    def test_native_blender_manifest_mismatch(self):
        self.y["native_manifest_sha256"]=N(626);self.ro()
        with self.assertRaisesRegex(ValueError,"portability/geometry receipt"):self.verify()
    def test_packed_digest_chain_mismatch(self):
        self.y["packed_texture_sha256"]=N(700);self.ro()
        with self.assertRaisesRegex(ValueError,"wrong or unverified packed source material"):self.verify()
    def test_budget_lie(self):
        self.rs["attempted"]=2;self.ro()
        with self.assertRaisesRegex(ValueError,"resource bounds"):self.verify()

if __name__=="__main__": unittest.main(verbosity=2)
