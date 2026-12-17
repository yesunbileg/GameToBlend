"""Independent, read-only verifier for a sealed GDATB offline census and bounded run."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256, file_digest
from pathlib import Path
import json, math, re, sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from game_direct_api import static_streams
from game_direct_api.static_archive import materialized

MAX_LINE=1<<20
IDS=("owner_id","renderer_id","mesh_id","material_id","texture_id")
LEAVES=IDS[-3:]
FILE_NAMES=("status.json","instances.jsonl","assets.jsonl")
RUN_STATES={"PREVIEW","HOLD","ERROR","NOT_RUN_BUDGET"}
DEPS={"builtin_mesh","builtin_shader","controller","cubemap","material","mesh","rig","shader","texture"}
IGNORED={"audio","bank"}
KNOWN_BUILD="938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549"
COLOR_PROFILE="wzdiffuse-v1"
SHADER="75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143"

def need(t, reason):
    if not t: raise ValueError(reason)
def nat(v, n=1_000_000):
    return type(v) is int and 0<=v<=n
def h(v):
    return type(v) is str and re.fullmatch(r"[a-f0-9]{64}",v) is not None
def hid(seq):
    return sha256(json.dumps(seq,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def dirpath(path):
    need(path.is_dir() and not path.is_symlink(),"expected regular directory")
    return path
def file(path,limit):
    need(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=limit,"expected bounded regular file")
    return path
def fh(path, limit=1<<30):
    with file(path,limit).open("rb") as f: return file_digest(f,"sha256").hexdigest()
def js(raw):
    def once(pairs):
        d={}
        for k,v in pairs:
            need(k not in d,"duplicate JSON key")
            d[k]=v
        return d
    def finite(s):
        raise ValueError("nonfinite JSON")
    def number(s):
        value=float(s)
        need(math.isfinite(value),"overflowed JSON number")
        return value
    q=json.loads(raw,object_pairs_hook=once,parse_constant=finite,parse_float=number)
    need(type(q) is dict,"expected JSON object")
    return q
def doc(p):
    return js(file(p,MAX_LINE).read_bytes())
def lines(p,limit):
    if p.name in static_streams.NAMES:
        count = 0
        for raw in static_streams.raw_lines(p):
            need(count < limit,"surplus rows")
            yield count,js(raw)
            count += 1
        need(count == limit,"missing rows")
        return
    with file(p,1<<30).open("rb") as f:
        i=0
        while row:=f.readline(MAX_LINE+1):
            need(row.endswith(b"\n") and len(row)<=MAX_LINE,"incomplete/oversized JSONL row")
            need(i<limit,"surplus rows")
            yield i,js(row)
            i+=1
        need(i==limit,"missing rows")
def count_map(got, expected):
    return type(got) is dict and all(nat(i) for i in got.values()) and got==dict(expected)
def reason(s):
    return type(s) is str and 1<=len(s)<=220 and not re.search(r"[\x00-\x1f]|(?:^|\s)(?:/[a-z]|[a-z]:[\\/])",s,re.I)

CORE_SHA = "16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a"
CORE_MATERIAL_SHA = "f963d05d9a240204b6af50234fffb15111f291fa88dd3a9ec327008169658473"


def _source_id(base, row, path):
    need(type(path) is str and re.fullmatch(r"-?[1-9][0-9]{0,18}", path)
         and -(1 << 63) <= int(path) < (1 << 63), "invalid PathID text")
    return hid([dict(game_id=base["game"], build_id=base["build"], source_sha256=row["source_sha256"],
                     serialized_file=row["scene"], path_id=int(path)), None])


def _object_local(base, q, profile):
    """Independent reconstruction of each typed variant and placement."""
    if profile is None:
        need(not {"dependency_sha256", "shader_id", "slot", "emission_texture_id"}.intersection(q),
             "extended claim under legacy census")
        return IDS, hid(["gdatb-static-object-local-v1", base["build"], *(q[k] for k in LEAVES)])
    dual = "emission_texture_id" in q
    need(profile in ("all", "diffuse", "trainstation", "expanded")
         and (profile != "all" or not dual or q["scene"] == "BuildPlayer-TrainStation")
         and (profile != "diffuse" or not dual)
         and (profile != "trainstation" or (dual and q["scene"] == "BuildPlayer-TrainStation")),
         "wrong candidate profile")
    need(type(q["slot"]) is int and q["slot"] == 0 and h(q["source_sha256"])
         and q["owner_id"] == _source_id(base, q, q["owner_path_id"])
         and q["renderer_id"] == _source_id(base, q, q["renderer_path_id"]), "source placement identity")
    tr = q["transform"]
    need(tr["id"] == _source_id(base, q, tr["path_id"]) and type(tr["parents"]) is list,
         "source transform identity")
    for item in (tr, *tr["parents"]):
        _source_id(base, q, item["path_id"])
        for prop, count in (("position", 3), ("rotation", 4), ("scale", 3)):
            values = item[prop]
            need(type(values) is list and len(values) == count
                 and all(type(x) in (int, float) and math.isfinite(x) for x in values), "source transform")
    keys = ["mesh_id", "material_id", "shader_id", "texture_id"]
    fields = IDS + ("source_sha256", "dependency_sha256", "shader_id", "shader_sha256", "slot")
    if dual:
        keys.append("emission_texture_id")
        fields += ("emission_texture_id",)
        need(q["emission_texture_id"] != q["texture_id"], "emission texture alias")
    typed = q.get("typed_slots") is True
    if typed:
        need(dual and profile == "expanded" and q.get("cohort") == "supplemental", "typed scope")
        fields += ("typed_slots","cohort")
        if "ao_texture_id" in q:
            keys.append("ao_texture_id")
            fields += ("ao_texture_id",)
        if "supplemental_tint" in q:
            need(q["supplemental_tint"] is True and "ao_texture_id" not in q, "wrong tint profile")
            fields += ("supplemental_tint",)
    else:
        need(not {"typed_slots","cohort","ao_texture_id","supplemental_tint"}.intersection(q), "mixed recipes")
    refs = q["dependencies"]
    need(len(refs) == len(keys) and all(type(ref) is list and len(ref) == 4 and ref[0] == name
         and all(h(v) for v in ref[1:]) and ref[1] == q[name] for name, ref in zip(keys, refs)),
         "dependency role, hash or identity mismatch")
    sha = q["shader_sha256"]
    need(refs[2][3] == sha and q["dependency_sha256"] == hid(["gdatb-slot-v1", 0, refs]),
         "unverified shader/variant")
    if typed:
        from adapters.blender import proof_static as shaders
        material = refs[1][3]
        if "ao_texture_id" in q:
            need(sha == shaders.AO_SHADER and material in shaders.AO_RECIPES
                 and q["texture_id"] == shaders.AO_BASE and q["emission_texture_id"] == shaders.AO_GLOW
                 and q["ao_texture_id"] == shaders.AO_RECIPES[material][1], "unknown AO recipe")
        elif "supplemental_tint" in q:
            need(sha == CORE_SHA and material == shaders.TINT_MATERIAL and q["material_id"] == shaders.TINT_ID
                 and q["texture_id"] == shaders.TINT_MAIN and q["emission_texture_id"] == shaders.AO_GLOW,
                 "unknown Core tint recipe")
        else:
            need(sha == shaders.NOFOG_SHADER and material == shaders.NOFOG_MATERIAL, "unknown NoFog recipe")
    else:
        need(sha == (CORE_SHA if dual else SHADER) and (not dual or refs[1][3] == CORE_MATERIAL_SHA),
             "wrong legacy shader")
    return fields, hid(["gdatb-static-object-local-v2", base["build"], q["dependency_sha256"]])


def _source_record(base, row, owner=False):
    path = row["path_id"]
    media = None if owner else row["media_id"]
    need(h(row["source_sha256"]) and h(row["sha256"]) and type(row["name"]) is str
         and type(row["member"]) is str and row["member"] and (not owner or row["member"] == row["scene"])
         and type(path) is str and re.fullmatch(r"0|-?[1-9][0-9]{0,18}", path)
         and -(1 << 63) <= int(path) < (1 << 63)
         and (media is None or nat(media, 2**32-1)), "untyped source record")
    source = dict(game_id=base["game"], build_id=base["build"], source_sha256=row["source_sha256"],
                  serialized_file=row["member"], path_id=int(path))
    need(hid([source, media]) == row["owner_id" if owner else "id"], "source identity mismatch")


def census(p, build=None, true_wz2=False):
    p=dirpath(Path(p)); base=doc(p/"status.json"); s=doc(p/"summary.json")
    need(base["game"]=="wz2" and h(base["build"]) and (build is None or base["build"]==build)
         and nat(base["verified_sources"],10_000) and base["verified_sources"]>0,"source pin/build namespace")
    need(s["schema"]=="gdatb.census.v1" and s["scope"]=="LOCAL_SERIALIZED_METADATA"
         and s["coverage_complete"] is True and s["ready"] is False and s["runtime_verified"] is False
         and type(s["blender_outputs_verified"]) is int and s["blender_outputs_verified"]==0
         and all(s[k]==base[k] for k in ("game","build","verified_sources")),
         "census incomplete, foreign or advertising artifacts")
    need(all(nat(base[k]) and base[k]>0 for k in ("scenes","instances","assets")),"nonzero bounded census totals")
    if true_wz2:
        need(base["build"]==KNOWN_BUILD and tuple(base[k] for k in ("scenes","instances","assets","verified_sources"))==(50,117268,16275,77),
             "not the authoritative whole 50-scene pinned build")
    pins={k:fh(p/k) for k in static_streams.names(p)}
    need(s["files"]==pins,"census sealed file hashes differ")
    scenes={}
    for x in s["scenes"]:
        name=x["scene"]
        need(isinstance(name,str) and 0<len(name)<=255 and name not in scenes and nat(x["expected"])
             and nat(x["candidates"]) and x["missing_identity"]==0,
             "invalid or duplicate declared scene")
        scenes[name]=x
    need(list(scenes)==sorted(scenes) and len(scenes)==base["scenes"] and sum(x["expected"] for x in scenes.values())==base["instances"],
         "scene denominator not exact")
    scene_order=[(s,i) for s,c in scenes.items() for i in range(c["expected"])]
    owners=set(); groups={}; first={}; held=Counter(); each=Counter()
    linked={}; catalog_hashes={}
    for i,q in lines(p/"instances.jsonl",base["instances"]):
        need(q["scope"]=="scene_instance" and (q["scene"],q["offset"])==scene_order[i] and type(q["offset"]) is int,
             "wrong declared scene/slot order or duplicate position")
        oid=q["owner_id"]
        need(h(oid) and oid not in owners and reason(q["reason"]),"missing or duplicate source owner")
        owners.add(oid)
        if "profile" in s:
            _source_record(base, q, True)
        if q["status"]=="HOLD":
            need(not any(k in q for k in ("variant_id","asset_path","artifact_sha256")),"unsupported owner advertised as artifact")
            held[q["reason"]]+=1;continue
        need(q["status"]=="CANDIDATE" and all(h(q[k]) for k in IDS),"invalid metadata-only candidate")
        key=tuple(q[k] for k in LEAVES)
        fields,vid=_object_local(base,q,s.get("profile"))
        if "profile" in s:
            for _, ident, source_hash, record_hash in q["dependencies"]:
                witness = (source_hash, record_hash)
                need(linked.setdefault(ident, witness) == witness, "conflicting shared dependency evidence")
        rep=first.setdefault(vid,dict(**{k:q[k] for k in fields},variant_id=vid))
        need(tuple(rep[k] for k in LEAVES)==key and q["variant_id"]==vid and q["representative_owner_id"]==rep["owner_id"],
             "wrong versioned object-local variant or false representative")
        groups[vid]=groups.get(vid,0)+1;each[q["scene"]]+=1
    need(all(each[name]==q["candidates"] for name,q in scenes.items()),"per-scene candidate claim differs")
    by_type=Counter(); categories={}; states=Counter()
    for i,q in lines(p/"assets.jsonl",base["assets"]):
        need(q["scope"]=="catalog_asset" and q["offset"]==i and type(q["offset"]) is int and h(q["id"])
             and q["id"] not in categories and q["id"] not in owners and re.fullmatch(r"[a-z_]{1,64}",q["type"]) and reason(q["reason"]),
             "bad catalog identity/offset or duplicate owner join")
        if "profile" in s:
            _source_record(base, q)
            if q["id"] in linked:
                catalog_hashes[q["id"]] = (q["source_sha256"], q["sha256"])
        accepted="DEPENDENCY" if q["type"] in DEPS else "EXCLUDED" if q["type"] in IGNORED else "HOLD"
        need(q["status"]==accepted,"unsupported catalog artifact promoted")
        categories[q["id"]]=q["type"]; by_type[q["type"]]+=1;states[accepted]+=1
    need(linked==catalog_hashes, "missing or conflicting serialized dependency bytes")
    need(dict(by_type)==base["counts"] and all(nat(v) for v in base["counts"].values()),"catalog type counts differ")
    for rep in first.values():
        for k, want in zip(LEAVES,("mesh","material","texture"),strict=True):
            need(categories.get(rep[k])==want,"candidate does not join exact typed catalog")
        for k,want in (("shader_id","shader"),("emission_texture_id","texture"),("ao_texture_id","texture")):
            if k in rep:
                need(categories.get(rep[k])==want,"candidate does not join exact typed catalog")
    for label,flag in (("supplemental","typed_slots"),("supplemental_tint","supplemental_tint")):
        subset=[vid for vid,q in first.items() if q.get(flag) is True]
        if label in s:
            need(s.get("profile")=="expanded" and "supplemental" in s and
                 s[label]==dict(variants=len(subset),placements=sum(groups[vid] for vid in subset)),
                 "wrong supplemental denominator")
        else:
            need(not subset,"hidden supplemental claim")
    placements=sum(groups.values())
    need(s["instances"]==dict(expected=base["instances"],routed=base["instances"],mapped=base["instances"],
             missing_identity=0,duplicates=0,candidates=placements,held=sum(held.values()),unique_object_local_variants=len(groups),
             variant_aliases=placements-len(groups),hold_reasons=dict(held)), "instance summary claimed differing denominator")
    need(s["catalog"]==dict(expected=base["assets"],routed=base["assets"],mapped=base["assets"],missing_identity=0,duplicates=0,
                           statuses=dict(states),by_type=dict(by_type)), "catalog summary differs")
    need(pins=={k:fh(p/k) for k in static_streams.names(p)},"census changed while verifying")
    return base,{k:dict(rep,instances=groups[k]) for k,rep in first.items()},dict(census_complete=True,build=base["build"],
           sources=base["verified_sources"],scenes=len(scenes),scene_placements=len(owners),catalog_assets=len(categories),
           catalog_types=dict(by_type),metadata_candidates=placements,metadata_holds=sum(held.values()),unique_variants=len(groups),
           alias_count=placements-len(groups),hold_reasons=dict(held),census_summary_sha256=fh(p/"summary.json"),census_inputs=pins,
           ready=0,runtime_verified=False)

def emission(q, proof, color):
    """Require both distinct authored maps and a bright positive control.

    Zero actual emitting faces is legal: the explicit control must still work.
    """
    dual = "emission_texture_id" in q
    material = proof["material"]
    need(all(present == dual for present in (
        "emission_texture_id" in proof, "emission" in material,
        "emission" in color, "packed_emission_sha256" in q)), "missing or unexpected emission evidence")
    from adapters.blender.swatch_precision import verify_raster_witness

    verify_raster_witness(color, proof["triangles"], dual)
    if not dual:
        return
    light = material["emission"]
    cpu = color["emission"]
    verify_raster_witness(cpu, proof["triangles"], True)
    need(h(q["emission_texture_id"]) and proof["emission_texture_id"] == q["emission_texture_id"]
         and q["emission_texture_id"] != q["texture_id"] and h(q["packed_emission_sha256"])
         and q["packed_emission_sha256"] != q["packed_texture_sha256"]
         and light == dict(texture_id=q["emission_texture_id"], packed_sha256=q["packed_emission_sha256"],
                           property="_EmissivieTexture", color_space="sRGB", strength=1.7999999523162842),
         "wrong emission map, property or strength")
    need(type(cpu.get("control_peak")) in (int, float) and math.isfinite(cpu["control_peak"])
         and cpu["control_peak"] > 1e-5 and nat(cpu.get("nonzero_centroids"), proof["triangles"])
         and type(cpu.get("max_linear_rgb_error")) in (int, float)
         and 0 <= cpu["max_linear_rgb_error"] < 1e-5, "independent emission swatch failed")


def base_color(mat, color):
    """Cross-check the independently emitted color receipts for the two static profiles."""
    sampling = {"sRGB": "bilinear_repeat_then_srgb_decode", "Non-Color": "bilinear_repeat_linear"}
    space = mat.get("color_space")
    need(type(space) is str and space in sampling and mat.get("sampler", "repeat") == "repeat"
         and color.get("sampling") == sampling[space], "unverified color space or sampler")
    rgba, rgb = mat.get("tint"), color.get("tint")
    need(type(rgba) is list and len(rgba) == 4 and type(rgb) is list and len(rgb) == 3
         and all(type(x) in (int, float) and 0 <= x <= 1 for x in rgba + rgb)
         and rgba[3] == 1 and rgb == rgba[:3], "invalid, nonopaque or inconsistent preview tint")


def preview(p,q,base,scan):
    with materialized(p,q["variant_id"],q["artifact_sha256"],case=q) as asset:
        return _preview(p,q,base,scan,asset)

def _preview(p,q,base,scan,asset):
    vid=q["variant_id"]; a="PREVIEW/"+vid+"/asset.blend"
    need(q["asset_path"]==a and q["ready"] is False and q["runtime_verified"] is False and
         all(h(q[k]) for k in ("artifact_sha256","receipt_sha256","rgb_sha256")),
         "unverified preview ledger row")
    leaf=dirpath(p/"PREVIEW"/vid)
    expected={"receipt.json","rgb.json"}
    if asset==leaf/"asset.blend":
        expected.add("asset.blend")
    need({x.name for x in leaf.iterdir()}==expected,"preview includes sidecars, extra payload or missing receipt")
    actual=fh(asset,64<<20)
    need(actual==q["artifact_sha256"] and fh(leaf/"receipt.json",MAX_LINE)==q["receipt_sha256"] and
         fh(leaf/"rgb.json",MAX_LINE)==q["rgb_sha256"],"preview artifacts not bound to sealed outcome")
    proof=doc(leaf/"receipt.json"); color=doc(leaf/"rgb.json")
    need(proof["schema"]=="gdatb.static.receipt.v1" and proof["status"]=="STATIC_PREVIEW" and proof["ready"] is False and
         proof["runtime_verified"] is False and proof["game"]==base["game"] and proof["build"]==base["build"] and
         all(q[i]==proof[i] for i in IDS[:3]) and proof.get("source_scope")==q.get("source_scope"),
         "Blender proof belongs to a different build/source/mat variant")
    mat=proof["material"]; faces=proof["triangles"]; verts=proof["vertices"]
    need(proof["sha256"]==actual and h(proof["manifest_sha256"]) and q["native_manifest_sha256"]==proof["manifest_sha256"] and
         proof["checks"]==["scripts_off_reopen","fresh_object_append"] and nat(proof["material_views"]) and
         proof["material_views"]>0 and nat(verts) and verts>0 and nat(faces) and faces>0 and
         nat(q["vertices"]) and nat(q["triangles"]) and (q["vertices"],q["triangles"])==(verts,faces),
         "incomplete portability/geometry receipt")
    if q.get("typed_slots") is True:
        from adapters.blender.export_static import check_shader_proof,check_color_proof
        from adapters.blender.proof_static import check_packet
        from adapters.blender.material_ready import verify_typed_receipt
        from game_direct_api.static_packets import binding
        directory=dirpath(dirpath(p.parent/"static-packets")/vid)
        checked=check_packet(directory)
        binding(checked,q)
        need(fh(directory/"manifest.json")==q["native_manifest_sha256"],"wrong typed native packet")
        check_shader_proof(checked,mat)
        check_color_proof(checked,color,actual)
        verify_typed_receipt(dict(q,sha256=actual),proof,color)
        layer=mat["slots"][0]
        need(q["packed_texture_sha256"]==layer["packed_sha256"]
             and q["packed_emission_sha256"]==layer["emission"]["packed_sha256"]
             and ("packed_ao_sha256" in q)==("ao" in layer)
             and ("ao" not in layer or q["packed_ao_sha256"]==layer["ao"]["packed_sha256"]),
             "typed packed role mismatch")
    else:
        need(proof["texture_id"]==q["texture_id"] and mat["material_id"]==q["material_id"],
             "Blender proof belongs to a different build/source/mat variant")
        emission(q, proof, color)
        base_color(mat, color)
        dual = "emission_texture_id" in q
        need(mat["texture_id"]==q["texture_id"] and mat["mapping"]==("wzcorewar-forward-v1" if dual else COLOR_PROFILE)
             and mat["shader_sha256"]==(CORE_SHA if dual else SHADER) and
             mat["property"]=="_MainTex" and mat["tint_property"]=="_StandaloneColor" and mat["cull"]=="Back"
             and h(mat["packed_sha256"]) and q["packed_texture_sha256"]==mat["packed_sha256"] and all(nat(mat[i],4096) and mat[i]>0 for i in ("width","height"))
             and nat(mat["centroid_samples"], 1024) and mat["centroid_samples"]==math.ceil(faces/max(1,math.ceil(faces/1024)))
             and nat(mat["chromatic_samples"],mat["centroid_samples"]),
             "wrong or unverified packed source material")
    need(color["blend_sha256"]==actual and nat(color["uv_centroids"]) and color["uv_centroids"]==faces and color["backface_culled"] is True and
         type(color["max_linear_rgb_error"]) in (int,float)
         and 0<=color["max_linear_rgb_error"]<1e-5 and nat(color["chromatic"],faces),
         "unverified/foreign exact CPU source color receipt")
    if scan:
        # Local helper only. No external Blender instance needed for this byte check.
        privacy = str(Path(__file__).resolve().parents[1] / "worm_pilot")
        if privacy not in sys.path:
            sys.path.insert(0, privacy)
        from qa_privacy import matches, plaintext
        b=plaintext(asset)
        findings=matches(b)
        need(q["private_path_matches"]==findings and not any(findings.values()) and b.count(b"ENDB", max(0,len(b)-256))>0,
             "embedded private absolute paths or invalid Blender end block")
    size=sum(x.stat().st_size for x in (asset,leaf/"receipt.json",leaf/"rgb.json"))
    need(q["bytes"]==size,"preview retained byte count wrong")
    return size,color["chromatic"]

def run(p,base,groups,c,scan=True):
    p=dirpath(Path(p)); a=doc(p/"summary.json")
    need(a["schema"]=="gdatb.static-auto.v1" and a["build"]==base["build"] and a["verified_sources"]==base["verified_sources"]
         and a["full_index_rows"]==base["instances"] and a["catalog_assets"]==base["assets"] and
         a["catalog_types"]==base["counts"] and a["metadata_candidate_placements"]==c["metadata_candidates"] and
         a["independent_static_variants"]==len(groups) and a["author_scope"]=="OBJECT_LOCAL_ONLY" and
         type(a["ready"]) is int and a["ready"]==0 and a["runtime_verified"] is False and a["native_action_verified"] is False,
         "batch claims wrong scope, source or denominator")
    limits=a["limits"]
    need(all(nat(limits[k],1<<30) and limits[k]>0 for k in ("max_mib","max_jobs","max_seconds")) and
         nat(a["attempted"],min(len(groups),limits["max_jobs"])) and type(a["elapsed_seconds"]) in (float,int) and
         math.isfinite(a["elapsed_seconds"]) and a["elapsed_seconds"]>=0, "missing effective resource bounds")
    ids=sorted(groups);states=Counter();reasons=Counter();artifacts=set();total=0;chromatic=0;attempted=0;attempted_budget=0
    ledger=p/"outcome.jsonl"
    before=fh(ledger) if ids else None
    if not ids:
        need(ledger.is_file() and not ledger.is_symlink() and ledger.stat().st_size==0,"surplus work for empty preview cohort")
    for i,row in (lines(ledger,len(ids)) if ids else []):
        vid=ids[i]; want=groups[vid]
        need(all(row[k]==v for k,v in want.items()) and type(row["instances"]) is int
             and row["status"] in RUN_STATES,"missing, duplicate, reordered or aliased wrong variant outcome")
        state=row["status"]
        need(type(row["attempted"]) is bool and (state not in {"PREVIEW","HOLD"} or row["attempted"]),
             "wrong per-variant execution state")
        attempted+=row["attempted"]
        attempted_budget+=state=="NOT_RUN_BUDGET" and row["attempted"]
        states[state]+=1
        if state=="PREVIEW":
            need("reason" not in row,"preview row mixed terminal reason")
            size,cnt=preview(p,row,base,scan);total+=size;chromatic+=bool(cnt);artifacts.add(vid)
        else:
            need(reason(row["reason"]) and not any(k in row for k in ("asset_path","artifact_sha256","receipt_sha256","rgb_sha256","ready","runtime_verified")),
                 "non-preview row advertises unverified Blender output or no reason")
            reasons[row["reason"]]+=1
    need({x.name for x in dirpath(p/"PREVIEW").iterdir()}==artifacts,"undeclared artifact or preview missing")
    need(not list(dirpath(p/"packets").iterdir()),"source payload left in final run packets")
    need(a["statuses"]==dict(states) and a["reasons"]==dict(reasons) and a["retained_bytes"]==total and
         len(artifacts)<=attempted==a["attempted"] and total<=limits["max_mib"]*(1<<20), "outcomes, caps or retained file counts differ")
    if ids: need(fh(ledger)==before,"outcome changed while verifying")
    scope = ("object-local original UV0/packed Base Color and reviewed emission"
             if any("emission_texture_id" in row for row in groups.values())
             else "object-local original UV0/packed Base Color only")
    return dict(c,full_auto_accounted=True,outcome_sha256=before,typed_state_counts=dict(states),
                preview_verified=len(artifacts),preview_chromatic=chromatic,staged_attempts=a["attempted"],retained_bytes=total,
                limits=limits,budget_denied=states["NOT_RUN_BUDGET"],already_attempted_not_retained=attempted_budget,elapsed_seconds=a["elapsed_seconds"],
                material_scope=scope,receipt_binding_verified=True,private_path_byte_scan=scan)

def main(argv=None):
    x=ArgumentParser(description=__doc__);x.add_argument("census",type=Path);x.add_argument("run",type=Path,nargs="?")
    x.add_argument("--build",default=KNOWN_BUILD);x.add_argument("--entire-wz2",action="store_true")
    a=x.parse_args(argv)
    base,groups,c=census(a.census,a.build,a.entire_wz2)
    report=run(a.run,base,groups,c) if a.run else c
    print(json.dumps(report,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0
if __name__=="__main__":
    try: raise SystemExit(main())
    except (ValueError,KeyError,OSError,TypeError,IndexError,RecursionError) as e:
        raise SystemExit("GDATB batch QA rejected: "+str(e))
