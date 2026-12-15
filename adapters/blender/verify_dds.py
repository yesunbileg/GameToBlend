"""DDS container load check, not source pixel/color parity."""
import bpy, sys, json, hashlib, math
from pathlib import Path
root=Path(sys.argv[sys.argv.index("--")+1]).resolve()
rows=json.loads((root/"manifest.json").read_text())
results=[]
for r in rows:
    v=r["result"]
    if v["status"]!="DDS_SOURCE_PAYLOAD": continue
    item={"name":r["name"],"file":v["file"],"format":v["source_format"]}
    im=None
    try:
        p=root/v["file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest()==v["sha256"],"hash mismatch"
        im=bpy.data.images.load(str(p),check_existing=False)
        assert tuple(im.size)==(v["width"],v["height"]),f"size mismatch {tuple(im.size)}"
        assert im.has_data and len(im.pixels)>0,"no pixel data"
        # Sample only; HDR values are not clamped to SDR.
        indices=[0,max(0,len(im.pixels)//2),len(im.pixels)-1]
        assert all(math.isfinite(im.pixels[i]) for i in indices),"nonfinite sampled pixel"
        item.update(status="LOAD_PASS",size=list(im.size),channels=im.channels,is_float=im.is_float)
    except Exception as ex:item.update(status="LOAD_HOLD",reason=str(ex)[:250])
    finally:
        if im is not None:bpy.data.images.remove(im)
    results.append(item)
    if len(results)%20==0:print("DDS",len(results),flush=True)
from collections import Counter
report={"counts":dict(Counter(r["status"] for r in results)),"by_format":{str(f):dict(Counter(r["status"] for r in results if r["format"]==f)) for f in sorted({r["format"] for r in results})},"results":results,"scope":"Blender load, dimensions and sampled finite pixels only; no rendered or source pixel parity"}
with (root/"blender-load-verification.json").open("x") as f:json.dump(report,f,indent=2)
print(json.dumps({k:v for k,v in report.items() if k!="results"}),flush=True)
