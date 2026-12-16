"""Independent QA of actual GDATB parallel traces and sealed result semantics. No build/export."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import json, math, re, sys

from qa_auto_ledger import census, doc, fh, h, js, lines, nat, need, run, IDS

SCOPE="batch-local authored static profiles only; no rig/Action or runtime claim"

def event_rows(f):
    need(f.is_file() and not f.is_symlink() and 0<f.stat().st_size<=32<<20,
         "missing/oversized controller trace")
    before=fh(f,32<<20)
    with f.open("rb") as stream:
        for i,row in enumerate(stream):
            need(i<40000 and row.endswith(b"\n") and len(row)<=1<<16, "unfinished or oversized trace row")
            yield js(row)
    need(fh(f,32<<20)==before,"trace changed while verifying")

def tag(e):
    return e.lower().replace("-","_")

def intervals(events,build,sources,known):
    starts={}; stops={}; index=[]; counts=Counter()
    for e in events:
        key=tag(e["event"]); counts[key]+=1
        t=e["time_ns"]
        need(nat(t,24*3600*10**9),"invalid monotonic relative time")
        if key=="index_ready":
            need(e["build"]==build and type(e["verified_sources"]) is int and e["verified_sources"]==sources
                 and nat(e["pid"],1<<31) and e["pid"]>0, "wrong native resident index")
            index.append((t,e["pid"]))
        if key not in {"start","end","blender_start","blender_end","process_start","process_end"}:continue
        pid,ord,stage=e["pid"],e["ordinal"],e["stage"]
        need(nat(pid,1<<31) and pid>0 and type(ord) is int and ord in known
             and type(stage) is str and 0<len(stage)<=120,"bad child PID/stage/variant identity")
        k=(ord,pid,stage)
        if key=="start" or key.endswith("_start"):
            need(k not in starts,"duplicate child start")
            starts[k]=t
        else:
            need(k not in stops and type(e["returncode"]) is int,"duplicate child end or missing return code")
            stops[k]=(t,e["returncode"])
    need(len(index)==1,"resident source index did not come up exactly once")
    need(starts.keys()==stops.keys(),"unpaired Blender subprocess observation")
    spans=[]
    for (ord,pid,stage), start in starts.items():
        end,code=stops[ord,pid,stage]
        need(start>=index[0][0] and end>start and pid!=index[0][1],"child before index, invalid elapsed time or native PID reused")
        spans.append(dict(ordinal=ord,pid=pid,stage=stage,start=start,end=end,exit=code))
    by_pid=defaultdict(list); by_job=defaultdict(list)
    for a in spans: by_pid[a["pid"]].append(a); by_job[a["ordinal"]].append(a)
    for table in (by_pid,by_job):
        for rows in table.values():
            a=sorted(rows,key=lambda x:x["start"])
            need(all(x["end"]<=y["start"] for x,y in zip(a,a[1:])),"same child or variant overlapping its own live process")
    return starts,spans,index[0],dict(counts)

def verify_lifetime(events,index,spans):
    by=defaultdict(list)
    for e in events:by[tag(e["event"])].append(e)
    need(len(by["index_start"])==len(by["index_ready"])==len(by["index_end"])==1,
         "expected one matched native index lifetime")
    a=by["index_start"][0]; b=by["index_end"][0]
    need(a["pid"]==index[1]==b["pid"] and a["time_ns"]<=index[0]<=b["time_ns"] and
         all(index[0]<=p["start"]<p["end"]<=b["time_ns"] for p in spans),
         "native lifetime does not enclose Blender work")
    need(all(type(e["threads"]) is int and e["threads"]==1 for e in by["blender_start"]),
         "observed Blender renderer threads exceeded per-process cap")
    return b["time_ns"]


def verify_runtime_limits(a,observed,events):
    mib=1<<20
    for k in ("verified_native_indexes","peak_pending_items","affinity_cpus","available_mib_at_start",
              "disk_reserve_bytes","max_packet_bytes","blender_as_limit_bytes","blender_file_limit_bytes",
              "sampled_aggregate_rss_limit_bytes","sampled_child_rss_limit_bytes","rss_poll_interval_ms",
              "rss_samples","sampled_peak_rss_bytes","resource_limit_kills"):
        need(nat(a[k],1<<54),"missing or noninteger recorded runtime limit "+k)
    reserve = 2048
    capacity = 4
    if "disk_free_at_admission" in a or "native_rss_at_admission" in a:
        need(nat(a.get("disk_free_at_admission"),1<<60) and nat(a.get("native_rss_at_admission"),1<<60),
             "incomplete resident index or storage observation")
        reserve = max(reserve,(a["native_rss_at_admission"]+mib-1)//mib)
        capacity = (a["disk_free_at_admission"] - 512*mib)//(128*mib)
    need(a["verified_native_indexes"]==1 and 0<a["peak_pending_items"]<=a["workers_effective"] and
         a["workers_effective"]==min(a["workers_requested"],a["affinity_cpus"],capacity,
                                       (a["available_mib_at_start"]-reserve)//768),
         "pending/native/CPU-affinity/resource admission ceiling")
    need(a["max_packet_bytes"]==a["blender_file_limit_bytes"]==64*mib and a["blender_as_limit_bytes"]==4096*mib
         and a["disk_reserve_bytes"]==(512+128*a["workers_effective"])*mib and a["rss_poll_interval_ms"]==50 and
         a["sampled_child_rss_limit_bytes"]==1280*mib and 0<a["sampled_aggregate_rss_limit_bytes"]<=5120*mib and
         a["rss_samples"]>0 and a["sampled_peak_rss_bytes"]>0 and
         a["resource_limit_kills"]==sum(tag(e["event"])=="rss_cap_kill" for e in events),
         "Linux address/file/RSS reserve or sample evidence")
    live=a["sampled_peak_live_blender_children"]
    multi=a["rss_samples_with_multiple_live"]
    need(nat(live,observed["peak_blender_children"]) and live>0 and nat(multi,a["rss_samples"]),
         "sampled live count missing or exceeds actual child interval cap")
    need(bool(multi)==(live>1),"live-count metrics contradict each other")
    if a["resource_limit_kills"]==0:
        need(a["sampled_peak_rss_bytes"]<=a["sampled_aggregate_rss_limit_bytes"],
             "sampled aggregate threshold was exceeded without acknowledged mitigation")

def overlap(spans):
    """Payload subprocess lifespans, half-open intervals. Never counts queue time."""
    changes=[]
    for r in spans:
        changes.extend(((r["start"],1,r["pid"]),(r["end"],-1,r["pid"])))
    active=set(); peak=any_ns=overlap_ns=0; last=0
    for t,d,pid in sorted(changes):
        if active:any_ns+=t-last
        if len(active)>1:overlap_ns+=t-last
        if d==1:
            need(pid not in active,"same PID double counted on active set")
            active.add(pid)
        else:
            need(pid in active,"unmatched exit")
            active.remove(pid)
        peak=max(peak,len(active));last=t
    need(not active,"live children left unaccounted")
    return dict(peak_blender_children=peak,observed_overlapping_blender_ns=overlap_ns,
                observed_nonidle_blender_ns=any_ns,blender_children=len(spans),
                blender_child_lifetime_sum_ns=sum(x["end"]-x["start"] for x in spans))

def resource(par,observed):
    need(par["threads_per_child"]==1 and type(par["threads_per_child"]) is int and
         nat(par["workers_requested"],64) and nat(par["workers_effective"],64) and
         0<observed["peak_blender_children"]<=par["workers_effective"]<=par["workers_requested"],
         "actual observed child concurrency failed caps")
    # Numeric sampler fields are recorded as observed measurements, not hard OS quotas.
    scalar={k:v for k,v in par.items() if (("rss" in k or "ram" in k or "mem" in k or "cpu" in k
                 or "peak" in k or "time" in k or "buffer" in k or "packet" in k or "kill" in k or "affinity" in k or "limit" in k) and type(v) in (int,float,bool))}
    need(all(type(v) is bool or (math.isfinite(v) and v>=0) for v in scalar.values()),"invalid resource telemetry")
    for k in ("peak_blender_children","peak_children","max_active_blender"):
        if k in par:need(par[k]==observed["peak_blender_children"],"reported and independently swept peak differ")
    return scalar

def verify_one(path,base,groups,meta,*,report=None):
    if report is None:
        report=run(path,base,groups,meta)
    need(not list(path.glob(".verify-*")), "private per-job stage left after run")
    rows={r["variant_id"]:r for _,r in lines(path/"outcome.jsonl",len(groups))}
    ordinals=[q["ordinal"] for q in rows.values()]
    need(ordinals and ordinals[0] in (0,1) and ordinals==list(range(ordinals[0],ordinals[0]+len(ordinals)))
         and all(type(k) is int for k in ordinals),"not deterministic ordinal-ranked output")
    byord={r["ordinal"]:r for r in rows.values()}
    trace=path/"concurrency.jsonl"
    entries=list(event_rows(trace))
    _,spans,index,counts=intervals(entries,base["build"],base["verified_sources"],byord)
    observed=overlap(spans)
    native_end=verify_lifetime(entries,index,spans)
    per=defaultdict(list)
    for x in spans:per[x["ordinal"]].append(x)
    for ord,q in byord.items():
        hist=sorted(per[ord],key=lambda x:x["start"])
        if q["status"]=="PREVIEW":
            expected = ["verify","rgb"] if q.get("cache") == "hit" else ["export","verify","rgb"]
            need(q["attempted"] and [x["stage"] for x in hist]==expected and all(x["exit"]==0 for x in hist),
                 "preview absent from authored export/verify/RGB subprocess evidence")
        if not q["attempted"]:
            need(not hist,"nonattempted variant launched actual Blender")
    args=doc(path/"summary.json")["parallel"]
    res=resource(args,observed)
    verify_runtime_limits(args,observed,entries)
    t=report["elapsed_seconds"]
    if spans:
        end=max(p["end"] for p in spans)
        need(t*10**9+.01*10**9>=native_end,"subprocess observed outside claimed wall clock")
        w0=min(p["start"] for p in spans)
        need(abs(args["observed_blender_window_seconds"]-(end-w0)/10**9)<=.001,"child window report differs from trace")
        first_time=(index[0]-min(x["time_ns"] for x in entries))/10**9
        need(first_time>=0,"startup trace timing")
        # Absolute since common run start is meaningful even when INDEX_READY
        # is the first event (time_ns is explicitly run-relative).
        index_s=index[0]/10**9
        need(index_s<=t,"native index ready after claimed run end")
    else:index_s=None
    return rows,dict({k:report[k] for k in ("elapsed_seconds","staged_attempts","preview_verified","preview_chromatic","retained_bytes",
                                           "typed_state_counts","outcome_sha256","budget_denied")},
                     index_ready_events=1,native_index_pid=index[1],index_ready_seconds=index_s,
                     post_index_seconds=None if index_s is None else (native_end-index[0])/10**9,trace_sha256=fh(trace,32<<20),
                     trace_events=counts,workers_requested=args["workers_requested"],workers_effective=args["workers_effective"],
                     threads_per_child=args["threads_per_child"],resource_metrics=res,**observed),spans

def semantic_receipt(path,q):
    d=path/"PREVIEW"/q["variant_id"]; r=doc(d/"receipt.json"); c=doc(d/"rgb.json")
    # Blender saves need not be byte-identical. The sealed custody cross-checks
    # each artifact/receipt earlier. Compare same paths + actual graph evidence.
    return (
        {k:r[k] for k in ("build","owner_id","renderer_id","mesh_id","texture_id","texture_ids",
                         "material_ids","emission_texture_id","vertices","triangles","material","checks",
                         "manifest_sha256","source_scope","prefab_root") if k in r},
        {k:c[k] for k in ("sampling","tint","uv_centroids","chromatic","backface_culled","emission","slots") if k in c},
        c["max_linear_rgb_error"],
    )

def compare(path0,rows0,path1,rows1):
    need(rows0.keys()==rows1.keys(),"benchmark different cohort")
    reason_change=0; bits=0; n=0; same_hashes=0; max_rgb_delta=0
    for vid,base in rows0.items():
        alt=rows1[vid]
        need(all(base[k]==alt[k] for k in IDS+("ordinal","instances","status","attempted")),
             "serial/parallel changed ordering, status, attempted boundaries or source identity")
        if base["status"]!="PREVIEW":
            need(base["reason"]==alt["reason"],"non-preview reason changed across concurrency")
            continue
        need(all(base[k]==alt[k] for k in ("native_manifest_sha256","packed_texture_sha256","vertices","triangles")),
             "parallel changed exact native inputs or geometry")
        need(all(base.get(k)==alt.get(k) for k in ("dependency_sha256","shader_sha256","shader_id","slot",
                 "typed_slots","cohort","supplemental_tint","ao_texture_id","emission_texture_id",
                 "packed_emission_sha256","packed_ao_sha256","texture_roles")),
             "parallel changed source recipe or packed roles")
        pa,ca,ea=semantic_receipt(path0,base);pb,cb,eb=semantic_receipt(path1,alt)
        need(pa==pb and ca==cb,"parallel changed actual material, color or verified geometry semantics")
        bits+=base["artifact_sha256"]==alt["artifact_sha256"]
        same_hashes+=base["native_manifest_sha256"]==alt["native_manifest_sha256"]
        max_rgb_delta=max(max_rgb_delta,abs(ea-eb));n+=1
    return dict(cohort=len(rows0),semantic_equal_previews=n,exact_same_native_manifests=same_hashes,bitwise_equal_blends=bits,
                distinct_blend_bytes_accepted=n-bits,maximum_rgb_residual_difference=max_rgb_delta,
                scope=SCOPE)

def failure_isolation(spans,outcomes):
    by={r["ordinal"]:r for r in outcomes.values()}
    successors=[]
    for fail in spans:
        if fail["exit"]==0 or by[fail["ordinal"]]["status"]!="ERROR":continue
        end=fail["end"]
        later={q["ordinal"] for q in spans if q["start"]>=end and q["ordinal"]!=fail["ordinal"]
               and q["exit"]==0 and by[q["ordinal"]]["status"]=="PREVIEW"}
        for o in later:
            # Require the first actual child of a genuinely later successful
            # variant, not a later verification child of already-started work.
            first=min(q["start"] for q in spans if q["ordinal"]==o)
            if first>=end:successors.append((fail["ordinal"],o))
    need(successors,"no observed failed child followed by entirely later successful variant")
    return sorted(set(successors))

def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("census",type=Path);p.add_argument("runs",type=Path,nargs="+")
    a=p.parse_args()
    ss, g, c=census(a.census,true_wz2=True)
    runs=[]
    for path in a.runs:
        rows, stats,spans=verify_one(path,ss,g,c)
        runs.append((path,rows,stats))
    path,base,b=runs[0]
    need(b["workers_effective"]==1 and b["peak_blender_children"]==1 and
         b["observed_overlapping_blender_ns"]==0,"serial baseline is not serial")
    if len(runs)==1:
        print(json.dumps(dict(serial=b,scope=SCOPE),sort_keys=True,allow_nan=False))
    for path1,rows,s in runs[1:]:
        if s["workers_effective"]>1:
            need(s["peak_blender_children"]>1 and s["observed_overlapping_blender_ns"]>0 and
                 s["resource_metrics"]["sampled_peak_live_blender_children"]>1 and
                 s["resource_metrics"]["rss_samples_with_multiple_live"]>0,
                 "parallel did not actually overlap living subprocesses")
        parity=compare(path,base,path1,rows)
        speed=b["elapsed_seconds"]/s["elapsed_seconds"]
        after=b["post_index_seconds"]/s["post_index_seconds"]
        print(json.dumps(dict(serial=b,parallel=s,semantic_parity=parity,wall_speedup=speed,after_index_speedup=after),
                         sort_keys=True,allow_nan=False))

if __name__=="__main__":
    try:main()
    except (ValueError,KeyError,TypeError,OSError,IndexError) as e:
        raise SystemExit("Parallel QA failed: "+str(e))
