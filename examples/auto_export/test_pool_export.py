"""Real process-backed tests for static export scheduling, not Blender performance."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from hashlib import sha256
import inspect
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import auto_export as batch

def H(i):
    return f"{i:064x}"

ENGINE = '''
import json
import os
from pathlib import Path
import sys
import time

prefix, meta, final, variant, mode = sys.argv[sys.argv.index("--")+1:]
meta=Path(meta)
final=Path(final)
if final.parent.resolve() != Path.cwd().resolve():
    raise SystemExit(39)
raw={"variant":variant,"pid":os.getpid(),"cwd":str(Path.cwd()),"begin":time.monotonic_ns()}
have=final/"asset.blend"
have.write_bytes(b"unverified-partial")
def mark(suffix):
    target=meta/(variant+suffix)
    staged=meta/(variant+suffix+".tmp")
    staged.write_text(json.dumps(raw))
    staged.replace(target)
mark(".begun")
deadline=time.monotonic()+10
def wait(file):
    while not file.exists():
        if time.monotonic()>=deadline:
            raise SystemExit(45)
        time.sleep(.012)

if prefix!="unblocked":
    wait(meta/"go")
    rank,indexes=prefix.split(":")
    if indexes!="-":
        wait(meta/(indexes+".finished"))

if mode=="timeout":
    wait(meta/"never-release")
elif mode=="error":
    raise SystemExit(37)

# Only test artifacts. Production Blender still performs its full checks.
payload=("fake-complete-" + variant).encode()
if mode=="large":
    payload *= 9000
have.write_bytes(payload)
(final/"receipt.json").write_text("checked:"+variant)
(final/"rgb.json").write_text("colors:"+variant)
raw["finish"]=time.monotonic_ns()
mark(".finished")
'''

def sha(data):
    return sha256(data).hexdigest()

def dump(path, obj):
    path.write_bytes(batch.encode(obj))

def jsonl(path, rows):
    path.write_bytes(b"".join(batch.encode(row) for row in rows))

def case_row(index):
    # Distinct material IDs for stable, independent variants.
    return dict(scope="scene_instance",owner_id=H(1+index),renderer_id=H(101+index),
                mesh_id=H(200),material_id=H(301+index),texture_id=H(400),
                status="CANDIDATE",scene="RequestFixture",offset=index)

class PoolFixture:
    def __init__(self, directory, count):
        self.root=Path(directory).resolve()
        self.source=self.root/"source"
        self.census=self.root/"census"
        self.markers=self.root/"events"
        self.output=self.root/"output"
        for p in (self.source,self.census,self.markers):
            p.mkdir()
        self.engine=self.root/"fixture-executable"
        self.engine.write_text("#!"+sys.executable+"\n"+ENGINE)
        self.engine.chmod(0o700)
        rows=[case_row(i) for i in range(count)]
        self.build=H(99)
        self.cases=batch.plan(rows,count,self.build)
        self.ids=[p["variant_id"] for p in self.cases]
        choices={p["owner_id"]:p["variant_id"] for p in self.cases}
        for row in rows:
            row["variant_id"]=choices[row["owner_id"]]
            row["representative_owner_id"]=row["owner_id"]
        kinds={"GameObject":count}
        dump(self.census/"status.json",dict(game="wz2",build=self.build,verified_sources=1,assets=count,
                                          instances=count,counts=kinds))
        jsonl(self.census/"assets.jsonl", [dict(asset_id=row["owner_id"],type="GameObject") for row in rows])
        jsonl(self.census/"instances.jsonl",rows)
        checks={n:sha((self.census/n).read_bytes()) for n in ("status.json","assets.jsonl","instances.jsonl")}
        dump(self.census/"summary.json",dict(schema="gdatb.census.v1",build=self.build,coverage_complete=True,
             ready=False,runtime_verified=False,catalog=dict(by_type=kinds),
             instances=dict(candidates=count,unique_object_local_variants=count),files=checks))
        self.requests=[]
        self.native_started=0

    @contextmanager
    def fake_native(self, binary, source, packets, log):
        fixture=self
        fixture.native_started+=1

        class Index:
            seq=0
            def line(self,timeout):
                return dict(status="INDEX_READY",build=fixture.build,verified_sources=1)

            def job(self,case,timeout):
                n=self.seq
                self.seq+=1
                p=packets/f"{n:06d}"
                p.mkdir()
                (p/"fixture.packet").write_text(case["variant_id"])
                fixture.requests.append(case["variant_id"])
                return n,dict(seq=n,status="STATIC_INPUT",variant_id=case["variant_id"])

        yield Index()

    def fake_verify(self, modes, ordered):
        order=self.ids
        def v(blender, case, reply, packet, final, temp, log, deadline, observe=None):
            uid=case["variant_id"]
            if reply["variant_id"]!=uid or (packet/"fixture.packet").read_text()!=uid:
                raise ValueError("mismatched fixture packet")
            rank=order.index(uid)
            later=order[rank+1] if rank+1<len(order) else "-"
            mode=modes.get(uid,"okay")
            prefix=f"{rank}:{later}" if ordered else "unblocked"
            # A per-job deadline injects a real subprocess termination without
            # burning the entire batch deadline or waiting for the production limit.
            if mode=="timeout":
                deadline=min(deadline,time.monotonic()+1.5)
            params=(prefix,self.markers,final,uid,mode)
            try:
                if "observe" in inspect.signature(batch.blender_call).parameters:
                    batch.blender_call(blender,"preview_static.py",params,temp,log,deadline,observe=observe)
                else:
                    batch.blender_call(blender,"preview_static.py",params,temp,log,deadline)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, TimeoutError) as problem:
                # Timestamp the wrapper's observation of the production child
                # after blender_call handles wait or timeout, not just child's
                # self-declared failure. Keep the sanitized exception class.
                dump(self.markers/(uid+".process-exception"),dict(observed=time.monotonic_ns(),
                     kind=type(problem).__name__))
                raise
            files=(final/"asset.blend",final/"receipt.json",final/"rgb.json")
            evidence=dict(artifact_sha256=sha(files[0].read_bytes()),receipt_sha256=sha(files[1].read_bytes()),
                          rgb_sha256=sha(files[2].read_bytes()),bytes=sum(f.stat().st_size for f in files),
                          ready=False,runtime_verified=False,name="Fixture")
            if mode=="wrong-proof":
                evidence["artifact_sha256"]="not-a-verified-digest"
            return evidence
        return v

    def schedule(self, capacity, modes=None, ordered=False, max_mib=8, budget=None):
        opts=dict(binary=self.engine,blender=self.engine,source=self.source,census=self.census,
                  output=self.output,max_mib=max_mib,max_jobs=budget or len(self.cases),max_seconds=20)
        if "blender_workers" in inspect.signature(batch.export_all).parameters:
            opts["blender_workers"]=capacity
        # The real admission gate is covered separately. These waiting toy
        # subprocesses are not Blender; pin only fixture width so shared CI
        # load cannot make the concurrency test silently revert to serial.
        observed_allocation=getattr(batch,"allocation",None)
        def fixture_admission(workers):
            try:
                limits=observed_allocation(workers)
            except OSError as exc:
                raise unittest.SkipTest("host cannot admit one real Blender slot") from exc
            return limits | {"workers_effective":workers}
        gate=patch.object(batch,"allocation",fixture_admission) if observed_allocation else nullcontext()
        with gate, patch.object(batch,"native",self.fake_native),              patch.object(batch,"verify_build",self.fake_verify(modes or {},ordered)):
            if ordered:
                with ThreadPoolExecutor(max_workers=1) as launcher:
                    task=launcher.submit(batch.export_all,**opts)
                    try:
                        until=time.monotonic()+6
                        while len(list(self.markers.glob("*.begun")))<len(self.cases):
                            if task.done():
                                task.result()
                                raise AssertionError("queue finished without starting all fixture jobs")
                            if time.monotonic()>=until:
                                count=len(list(self.markers.glob("*.begun")))
                                raise AssertionError(f"expected simultaneous {len(self.cases)} children; observed {count}")
                            time.sleep(.01)
                        snapshots=[json.loads((self.markers/(n+".begun")).read_bytes()) for n in self.ids]
                        if len({o["pid"] for o in snapshots})!=len(self.ids):
                            raise AssertionError("fixture subprocesses do not actually overlap")
                        if len({o["cwd"] for o in snapshots})!=len(self.ids):
                            raise AssertionError("parallel workers share a working directory")
                        if list((self.output/"PREVIEW").iterdir()):
                            raise AssertionError("verified publication appeared before any fixture QA completed")
                    finally:
                        (self.markers/"go").touch()
                    report=task.result(timeout=12)
            else:
                report=batch.export_all(**opts)
        trace=self.output/"concurrency.jsonl"
        self.trace=[json.loads(line) for line in trace.read_bytes().splitlines()] if trace.exists() else []
        return report,[json.loads(line) for line in (self.output/"outcome.jsonl").read_bytes().splitlines()]

    def observe_intervals(self):
        active, complete = {}, {}
        peak = 0
        previous = -1
        for event in self.trace:
            at = event["time_ns"]
            assert type(at) is int and at>=previous, "nonmonotonic production trace"
            previous = at
            if event["event"] not in ("BLENDER_START","BLENDER_END"):
                continue
            ordinal = event["ordinal"]
            if event["event"]=="BLENDER_START":
                assert ordinal not in active and ordinal not in complete and event["threads"]==1
                active[ordinal]=(event["pid"],at)
                peak=max(peak,len(active))
            else:
                pid,start=active.pop(ordinal)
                assert pid==event["pid"] and at>start, "unpaired worker termination"
                complete[ordinal]=(pid,start,at,event["returncode"])
        assert not active and len(complete)==len(self.cases), "missing fixture subprocess event"
        assert sum(e["event"]=="INDEX_READY" for e in self.trace)==1, "multiple index acknowledgments"
        return peak,complete

    def verify_paths(self, ledger, require_ordinals=True):
        actual={p.name for p in (self.output/"PREVIEW").iterdir()}
        allowed={p["variant_id"] for p in ledger if p["status"]=="PREVIEW"}
        if actual!=allowed:
            raise AssertionError(f"published items must equal verified PREVIEW ledger: {actual ^ allowed}")
        for row in ledger:
            if row["status"]!="PREVIEW":
                assert "artifact_sha256" not in row and "asset_path" not in row
                continue
            d=self.output/"PREVIEW"/row["variant_id"]
            a,r,c=(d/x for x in ("asset.blend","receipt.json","rgb.json"))
            assert set(d.iterdir())=={a,r,c}, "half-published directory"
            assert a.read_bytes().startswith(b"fake-complete-"), "half-published file"
            assert row["artifact_sha256"]==sha(a.read_bytes())
            assert row["receipt_sha256"]==sha(r.read_bytes())
            assert row["rgb_sha256"]==sha(c.read_bytes())
        if require_ordinals:
            values=[r.get("ordinal") for r in ledger]
            assert all(type(x) is int for x in values) and values==sorted(set(values)), "result order not canonical"
        assert [r["variant_id"] for r in ledger]==self.ids
        assert self.native_started==1 and self.requests==self.ids[:len(self.requests)]
        assert not any((self.output/"packets").iterdir()), "leftover packet"
        assert not list(self.output.glob(".verify-*")), "leftover private worker stage"


class ExportPoolProcessTests(unittest.TestCase):
    def test_reverse_worker_finish_keeps_verified_ledger_order(self):
        with TemporaryDirectory() as x,TemporaryDirectory() as y:
            serial=PoolFixture(x,3)
            _,serial_rows=serial.schedule(capacity=1)
            serial.verify_paths(serial_rows,require_ordinals=False)
            parallel=PoolFixture(y,3)
            report,ledger=parallel.schedule(capacity=3,ordered=True)
            parallel.verify_paths(ledger)
            self.assertEqual(report["statuses"],{"PREVIEW":3})
            clean=lambda row:[(r["variant_id"],r["artifact_sha256"],r["receipt_sha256"],r["rgb_sha256"]) for r in row]
            self.assertEqual(clean(ledger),clean(serial_rows))
            finished=[json.loads((parallel.markers/(i+".finished")).read_text()) for i in parallel.ids]
            self.assertEqual([r["variant"] for r in sorted(finished,key=lambda k:k["finish"])],parallel.ids[::-1])
            self.assertLess(max(r["begin"] for r in finished),min(r["finish"] for r in finished))
            peak,trace=parallel.observe_intervals()
            self.assertEqual((peak,report["parallel"]["peak_blender_children"]),(3,3))
            self.assertEqual({uid:r["pid"] for uid,r in enumerate(finished)},
                             {uid:r[0] for uid,r in trace.items()})
            self.assertLess(max(r[1] for r in trace.values()),min(r[2] for r in trace.values()))

    def test_retained_budget_pick_is_not_who_finishes_first(self):
        with TemporaryDirectory() as d:
            p=PoolFixture(d,4)
            report,rows=p.schedule(4,modes={n:"large" for n in p.ids},ordered=True,max_mib=1)
            p.verify_paths(rows)
            self.assertEqual([r["variant_id"] for r in rows if r["status"]=="PREVIEW"],[p.ids[0]])
            self.assertEqual([r["status"] for r in rows],
                ["PREVIEW","NOT_RUN_BUDGET","NOT_RUN_BUDGET","NOT_RUN_BUDGET"])
            self.assertLessEqual(report["retained_bytes"],1<<20)
            peak,_=p.observe_intervals()
            self.assertEqual((peak,report["parallel"]["peak_blender_children"]),(4,4))

    def test_failed_and_timed_out_subprocesses_do_not_poison_siblings(self):
        with TemporaryDirectory() as d:
            p=PoolFixture(d,4)
            report,rows=p.schedule(2,modes={p.ids[0]:"error",p.ids[1]:"timeout"})
            self.assertEqual([r["status"] for r in rows],["ERROR","ERROR","PREVIEW","PREVIEW"])
            self.assertEqual(report["statuses"],{"PREVIEW":2,"ERROR":2})
            observed=[]
            for n in p.ids[:2]:
                self.assertTrue((p.markers/(n+".begun")).is_file())
                self.assertFalse((p.markers/(n+".finished")).exists())
                observed.append(json.loads((p.markers/(n+".process-exception")).read_bytes()))
            self.assertEqual(observed[0]["kind"],"CalledProcessError")
            self.assertIn(observed[1]["kind"],("TimeoutExpired","TimeoutError"))
            begins=[json.loads((p.markers/(n+".begun")).read_bytes())["begin"] for n in p.ids[2:]]
            later_ns=[t-observed[0]["observed"] for t in begins]
            self.assertTrue(all(ns>0 for ns in later_ns),"successful siblings did not start after the actual process failure")
            peak,trace=p.observe_intervals()
            self.assertLessEqual(peak,2)
            self.assertEqual(trace[0][-1],37)
            self.assertNotEqual(trace[1][-1],0)
            self.assertEqual([trace[k][-1] for k in (2,3)],[0,0])
            trace_later=[trace[k][1]-trace[0][2] for k in (2,3)]
            self.assertTrue(all(ns>0 for ns in trace_later),"production trace did not confirm later successes")
            p.verify_paths(rows)
            self.assertNotIn(str(p.root),(p.output/"outcome.jsonl").read_text())
            print("POOL_PROCESS_FAILURE_ISOLATED",json.dumps(dict(slots=2,
                   statuses=[r["status"] for r in rows],late_success_start_after_failure_ns=later_ns,
                   trace_late_success_start_after_failure_ns=trace_later,
                   exceptions=[r["kind"] for r in observed]),sort_keys=True),flush=True)

    def test_malformed_finished_proof_is_dropped_before_publish(self):
        with TemporaryDirectory() as d:
            p=PoolFixture(d,3)
            report,ledger=p.schedule(3,modes={p.ids[1]:"wrong-proof"})
            # The fixture subprocess itself completed. It is the coordinator's
            # admission gate, not a crashed child, that must prevent promotion.
            self.assertTrue((p.markers/(p.ids[1]+".finished")).is_file())
            self.assertFalse((p.output/"PREVIEW"/p.ids[1]).exists())
            self.assertEqual([r["status"] for r in ledger],["PREVIEW","ERROR","PREVIEW"])
            self.assertEqual(report["statuses"],{"ERROR":1,"PREVIEW":2})
            p.verify_paths(ledger)


if __name__=="__main__":
    unittest.main()
