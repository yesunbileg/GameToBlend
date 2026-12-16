"""Private one-packet worker. Invoked by game_direct_api.prefab_worker only."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

import auto_export as worker
from batch_seal import _exchange
from export_batch import _identity,_toolchain
from parallel_limits import PACKET_BYTES,Audit,allocation,admit_disk,live_slots
import qa_auto_ledger as qa
from resume import Resume
from adapters.blender.proof_static import check_packet
from game_direct_api import dots,library_gate as gate,static_packets
from game_direct_api.prefab_worker import RECIPE,_witness,checked_case


def _native(binary,source,h,packet,audit):
    cmd = [binary,"prefab-static",source,h["owner_id"],h["renderer_id"],packet]
    with tempfile.TemporaryFile(dir=packet.parent) as log, \
         subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log) as process:
        audit.native_start(SimpleNamespace(process=process))
        deadline = time.monotonic()+240
        try:
            while process.poll() is None:
                if time.monotonic() >= deadline or audit.peak_rss > audit.config["sampled_aggregate_rss_limit_bytes"]:
                    raise TimeoutError("native prefab time or RSS budget")
                try:
                    process.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    continue
            qa.need(process.returncode == 0, "native prefab source gate")
            log.seek(0)
            reply = dots.loads(log.read(qa.MAX_LINE))
            qa.need(not log.read(1) and reply["status"] == "STATIC_INPUT"
                    and reply["runtime_verified"] is False, "not a complete offline packet")
            qa.need(sum(p.stat().st_size for p in qa.dirpath(packet).iterdir()) <= PACKET_BYTES,
                    "prefab packet size cap")
            audit.native_ready(dict(build=gate.BUILD,verified_sources=h["verified_sources"]))
            return reply
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            audit.native_end()


def run(source,binary,blender,witness,texture_report,output):
    from adapters.blender.export_static import publish
    h = qa.doc(witness)
    _witness(h)
    limits = admit_disk(allocation(1),shutil.disk_usage(output.parent).free)
    output.mkdir(mode=0o700)
    worker_root = output/"batch"
    worker_root.mkdir(mode=0o700)
    (worker_root/"PREVIEW").mkdir(mode=0o700)
    recipe = dict(_identity(binary,blender,gate.BUILD),retain_packets=True,
                  texture_census_sha256=qa.fh(texture_report,16<<20))
    recipe["recipe_version"] = RECIPE
    shutil.copyfile(texture_report,output/"texture-census.json")
    store = static_packets.PacketStore(output,recipe,static_packets.texture_catalog(output,recipe))
    with tempfile.TemporaryDirectory(dir=output) as scratch, \
         (worker_root/"concurrency.jsonl").open("xb") as trace,Audit(trace,limits) as audit:
        private = Path(scratch)
        packet,final = private/"native",private/"result"
        reply = _native(binary,source,h,packet,audit)
        case = checked_case(check_packet(packet),h)
        vid = case["variant_id"]
        qa.need(shutil.disk_usage(output).free >= limits["disk_reserve_bytes"] and live_slots(1) == 1,
                "insufficient capacity for isolated prefab")
        final.mkdir(mode=0o700)
        audit.pending(1)
        with (private/"blender.log").open("xb") as log:
            evidence = worker.verify_build(blender,case,reply,packet,final,private,log,time.monotonic()+300,
                                           audit.observer(0),cache=Resume(None,recipe))
        outcome = dict(case,**evidence,attempted=True,ordinal=0,status="PREVIEW",
                       asset_path=f"PREVIEW/{vid}/asset.blend")
        worker.validate_outcome(case,outcome)
        outcome.update(store.keep(packet,case,outcome))
        publish(final,worker_root/"PREVIEW"/vid)
    qa.preview(worker_root,outcome,dict(game=gate.GAME,build=gate.BUILD),True)
    exchange = static_packets.packet_proof(output/"static-packets"/vid,case,outcome,recipe)
    _,row,receipt = _exchange(case,outcome,recipe)
    qa.need(_toolchain(binary,blender) == recipe["toolchain_sha256"] and not audit.killed
            and 0 < audit.peak_rss <= limits["sampled_aggregate_rss_limit_bytes"], "prefab worker changed or over cap")
    result = dict(schema="gdatb.prefab-worker.v2",case=case,worker=row,worker_receipt=receipt,
                  outcome=outcome,recipe=recipe,exchange=exchange,parallel=audit.summary())
    with (output/"prefab.json").open("xb") as out:
        out.write(gate.encode(result))


if __name__ == "__main__":
    run(*map(Path,sys.argv[1:]))
