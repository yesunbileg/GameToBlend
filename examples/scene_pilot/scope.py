"""Fail-closed, exact authored scene closure; this is not a general converter."""
IDS=((9809,6703,1564,"1730381604083215889"),
     (9591,5925,1788,"-3206908011299381693"),
     (9792,6655,2088,"-3533028257829428325"),
     (9799,6643,2106,"-3533028257829428325"))
PATH="Assets/_Scenes/Locations/CityOfSun/TrainStation.unity"
TITLE="TrainStation | Block6 Power_poles"
MEMBER="BuildPlayer-TrainStation"
MAT_PID="3635747343032837672"
MID="e75c6cd8ea3015f32f8e3b9f"
BASE_IMAGE="62413e2c8cb16d8b130e2da3-packed"
EMIT_IMAGE="dbd4b53b6e62fb8fa33120e5-packed"
def require(value, reason):
    if not value:
        raise ValueError(reason)
def admit(root,owner,rows):
    require((root,owner)==(4866,196),"wrong signed scene subroot")
    keys=("renderer","transform","owner","mesh")
    require(tuple(tuple(r[k] for k in keys) for r in rows)==IDS,
            "source subtree membership, order or bound mesh changed")
    for r in rows:
        require(r["active"] is True and r["enabled"] is True
                and r["lightmap"]==r["dynamic_lightmap"]==65535 and r["shadow"]==1
                and r["extra_stream"] is False and r["static_batch"] is False
                and r["lod"]==[] and r["slots"]==[MAT_PID],
                "renderer is outside the exact static/one-slot contract")
    return tuple(row["renderer"] for row in rows)


LEGACY_PACKAGE="50e40ab6e0b8cf0bb51d51d0e35ce9f9f9a106775703b5d58e9041f0ff13b1af"
def check_legacy(root):
    import hashlib,json
    pkg=root/"gametoblend"
    require(pkg.is_dir() and pkg.resolve(strict=True)==pkg,"explicit trusted GameToBlend checkout")
    rows={}
    for p in sorted(pkg.rglob("*")):
        rel=p.relative_to(pkg)
        if "__pycache__" in rel.parts:
            continue
        require(not p.is_symlink(),"no linked legacy inputs")
        if p.is_dir():
            continue
        require(p.is_file() and 0<p.stat().st_size<=8<<20 and len(rows)<512,"bounded legacy source")
        rows[rel.as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    key=hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    require(key==LEGACY_PACKAGE,"wrong exact audited legacy GameToBlend")
