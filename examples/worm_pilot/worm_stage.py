"""Seal the pinned private source stage consumed by Blender. Not a signature."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import re
import stat
import sys
from worm_source import ASSET, CLIP, DATA_FILES, LEGACY_DIGEST, require, source_stage

def stable(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def sha(blob):
    return sha256(blob).hexdigest()

def exact_file(path, limit):
    info=path.lstat()
    require(path.resolve(strict=True)==path and stat.S_ISREG(info.st_mode)
            and 0<info.st_size<=limit,"wrong or oversized file: "+path.name)
    with path.open("rb") as f:
        content=f.read(limit+1)
    after=path.lstat()
    fields=lambda st: (st.st_ino,st.st_size,st.st_dev,st.st_mtime_ns,st.st_ctime_ns)
    require(fields(info)==fields(after) and len(content)==info.st_size,"file changed during read")
    return content

def package_sha(legacy):
    pkg=legacy/"gametoblend"
    require(pkg.resolve(strict=True)==pkg and pkg.is_dir(),"wrong legacy worker root")
    rows={}
    for p in sorted(pkg.rglob("*")):
        rel=p.relative_to(pkg)
        if "__pycache__" in rel.parts:
            continue
        require(not p.is_symlink(),"legacy worker symlink")
        if p.is_dir():
            continue
        require(len(rows)<512,"Oversized package")
        rows[rel.as_posix()]=sha(exact_file(p,8<<20))
    require("blender_worker.py" in rows,"no Blender entrypoint")
    return sha(stable(rows))

def checked_stage(stage,legacy):
    require(package_sha(legacy)==LEGACY_DIGEST and stage.resolve(strict=True)==stage
            and not stage.is_relative_to(legacy),"wrong pinned package or stage")
    raw={n:exact_file(stage/n,16<<20) for n in DATA_FILES}
    spec,oracle,proof,native=[json.loads(raw[n]) for n in DATA_FILES]
    require(spec["asset"]["id"]==oracle["asset_id"]==proof["action"]["prefab"]["id"]==native["asset_id"]==ASSET
            and len(spec["images"])==3 and len(spec["materials"])==len(spec["actions"])==1
            and spec["actions"][0]["id"]==oracle["clip_id"]==CLIP and proof["ready"] is False
            and proof["runtime_verified"] is False,"private stage scope")
    files={n:sha(raw[n]) for n in DATA_FILES}
    for item in spec["images"].values():
        name=item["path"]
        require(re.fullmatch(r"images/[a-f0-9]{24}\.png",name) and name not in files,"unexpected PNG path")
        files[name]=sha(exact_file(stage/name,16<<20))
        require(files[name]==item["sha256"],"source PNG differs from reviewed decoding")
    doc=dict(schema="gdatb.worm.source-stage.v1",asset_id=ASSET,files=files,legacy_package_sha256=LEGACY_DIGEST)
    return doc,spec,oracle,proof,native

def reopen_gate(stage,legacy):
    doc,*data=checked_stage(stage,legacy)
    require(exact_file(stage/"stage-manifest.json",16<<10)==stable(doc),"private stage digest mismatch")
    return data

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("legacy",type=Path)
    p.add_argument("new_stage",type=Path)
    a=p.parse_args()
    source,legacy=a.source.resolve(strict=True),a.legacy.resolve(strict=True)
    stage=a.new_stage.parent.resolve(strict=True)/a.new_stage.name
    require(not stage.is_relative_to(source) and not stage.is_relative_to(legacy)
            and package_sha(legacy)==LEGACY_DIGEST,"not an isolated stage / wrong legacy package")
    sys.path.insert(0,str(legacy))
    source_stage(source,stage)
    doc,*_=checked_stage(stage,legacy)
    with (stage/"stage-manifest.json").open("xb") as f:
        f.write(stable(doc))
    print("SEALED_WORM",sha(stable(doc)))

if __name__=="__main__":
    main()
