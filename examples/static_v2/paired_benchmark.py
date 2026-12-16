"""Ten independently cold and immediately warm packet→preview pairs per worker count."""
import argparse
import math
import os
from pathlib import Path
from statistics import median
import sys
import tempfile
import time

from reconcile import reference
from game_direct_api import library_gate as gate,static_packets
from game_direct_api.dots import require
from adapters.blender.proof_static import check_packet
from benchmark_batch import WORKERS,WARM,FIELDS,aggregate,panel_limits,select,reservation,trial
import auto_export as worker
from export_batch import _identity,_toolchain,new_run

ROUNDS = WARM
require(ROUNDS == 10 and WORKERS == (1,3,4),"unexpected benchmark profile")


def sequence():
    pairs = []
    for i in range(ROUNDS):
        offset = i % len(WORKERS)
        pairs.extend((i+1,n) for n in WORKERS[offset:]+WORKERS[:offset])
    return pairs


def validate(rows):
    require(len(rows)==2*len(sequence()),"incomplete pairs")
    for i,(r,n) in enumerate(sequence()):
        for phase,row in enumerate(rows[2*i:2*i+2]):
            require(type(row["round_id"]) is int and row["round_id"] == r and row["workers"] == n
                    and row["pass_id"] == (r if phase else 0),"changed order, scope, or cache pairing")
            for key in ("trace_sha256","outcome_sha256"):
                gate.hex_id(row[key])
    # Reuse unmodified V1 resource/QA validation. It accepts one cold + ten
    # warm runs per size; check *each* distinct cold triplet against that same
    # population of 30 real warm runs. Statistics below never repeat a sample.
    for r in range(1,ROUNDS+1):
        aggregate([q for q in rows if q["pass_id"] or q["round_id"] == r])


def distribution(rows):
    validate(rows)
    result = {}
    for n in WORKERS:
        series = {}
        for warm in (False,True):
            samples = [q for q in rows if q["workers"] == n and bool(q["pass_id"]) == warm]
            metrics = {}
            for name in FIELDS:
                values = sorted(q[name] for q in samples)
                metrics[name] = dict(median=median(values),p95=values[math.ceil(.95*ROUNDS)-1],max=values[-1])
            series["warm" if warm else "cold"] = metrics
        result[str(n)] = series
    return result


def freeze(args, work):
    from parallel_limits import allocation,admit_disk
    import shutil
    admit_disk(allocation(1),shutil.disk_usage(work).free)
    require(len(gate.verify_source(args.source))==77,"source drift")
    original,_,manifests = reference(args.reference)
    base = dict(game=gate.GAME,build=gate.BUILD)
    recipe = _identity(args.binary,args.blender,gate.BUILD)
    packets = []
    root = work/"packets"
    root.mkdir(mode=0o700)
    with (work/"native.log").open("xb") as log,worker.native(args.binary,args.source,root,log) as native:
        index = native.line(240)
        require(index["status"]=="INDEX_READY" and index["build"]==gate.BUILD
                and index["verified_sources"]==77,"wrong native index")
        for vid in select(original):
            old = original[vid]
            require(old["blender_version"] == recipe["blender_version"]
                    and old["encoding"] == recipe["encoding"] and old["recipe_version"] == recipe["recipe_version"],
                    "reference uses a different Blender version, encoding or recipe")
            case = {k:old[k] for k in (*static_packets.FIELDS,*static_packets.PROFILE,"instances") if k in old}
            seq,reply = native.job(case,120)
            path = root/f"{seq:06d}"
            require(reply["status"]=="STATIC_INPUT" and reply["runtime_verified"] is False
                    and sum(p.stat().st_size for p in path.iterdir()) <= worker.PACKET_BYTES
                    and reply["manifest_sha256"] == manifests[vid] == gate.file_hash(path/"manifest.json"),
                    "changed or unsupported panel member")
            static_packets.binding(check_packet(path),case)
            packets.append((case,reply,path))
    require(native.process.poll()==0,"native index not closed")
    return recipe,base,packets


def run(args):
    for name in ("source","binary","blender","reference"):
        setattr(args,name,getattr(args,name).resolve(strict=True))
    root = new_run(args.source,args.output,args.reference)
    rows = []
    for directory in (worker.ADAPTERS,worker.PRIVACY):
        sys.path.insert(0,str(directory))
    with tempfile.TemporaryDirectory(dir=root) as temp, (root/"timings.jsonl").open("xb") as ledger:
        work = Path(temp)
        with reservation(args.lock):
            start = time.monotonic()
            recipe,base,packets = freeze(args,work)
            setup = time.monotonic()-start
        for r,n in sequence():
            with reservation(args.lock),tempfile.TemporaryDirectory(dir=work) as pair:
                panel_limits(n)
                cold = Path(pair)/"cold"
                for phase,dest in ((0,cold),(r,Path(pair)/"warm")):
                    row = trial(dest,packets,args.blender,recipe,base,n,phase,cold)
                    row.update(round_id=r,trace_sha256=gate.file_hash(dest/"trace.jsonl"),
                               outcome_sha256=gate.file_hash(dest/"outcome.jsonl"))
                    require(row["semantics_sha256"] == (rows[0] if rows else row)["semantics_sha256"],
                            "incomparable QA witnesses")
                    rows.append(row)
                    data = gate.encode(row)
                    require(ledger.write(data) == len(data),"short benchmark ledger write")
                    ledger.flush()
                    os.fsync(ledger.fileno())
                    print(f"{len(rows)}/{2*len(sequence())}: {r}/{n} " +
                          ("warm" if phase else "cold") + f" {row['elapsed_seconds']:.3f}s",file=sys.stderr,flush=True)
        with reservation(args.lock):
            require(_toolchain(args.binary,args.blender)==recipe["toolchain_sha256"]
                    and len(gate.verify_source(args.source))==77,"source or toolchain changed")
    require(list(gate.records(root,"timings.jsonl"))==rows,"timing ledger changed")
    result = dict(schema="gdatb.paired-static.v2",workers=distribution(rows),recipe=recipe,measured_runs=len(rows),
                  scope="packet to preview + reopen + Append + CPU witnesses + privacy; no library or live native index",
                  cold="empty application cache, OS page cache not flushed",warm="immediately preceding cold copy",
                  setup_seconds=setup,inputs=[c["variant_id"] for c,_,_ in packets],
                  packet_sha256=[r["manifest_sha256"] for _,r,_ in packets],
                  timings_sha256=gate.file_hash(root/"timings.jsonl"),runtime_verified=False)
    with (root/"summary.json").open("xb") as out:
        out.write(gate.encode(result))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source","binary","blender","reference","output","lock"):
        p.add_argument("--"+name,type=Path,required=True)
    print(gate.encode(run(p.parse_args())).decode(),end="")
