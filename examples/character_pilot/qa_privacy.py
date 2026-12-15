"""Guard against personal/local absolute path fragments in a deliverable .blend.
Only a bounded, read-only metadata witness, not a trust or executable check.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import argparse, gzip, json, re, subprocess

MAX_BYTES=64<<20
ROOTS=rb"/(?:home|users|tmp|private|var/tmp|workspace|mnt|run/user|root|opt|media|volumes)/[a-z0-9_.-]"
WIN=rb"(?:[a-z]:[\\/][A-Za-z0-9_ .-]{3,80}[\\/]|\\\\[a-z0-9_.-]{2,64}\\[A-Za-z0-9_.$-]{2,64}\\)[A-Za-z0-9_ .-]+"
FILE_URI=rb"file:/+[^\x00\x01-\x1f]"
ZSTD=b"\x28\xb5\x2f\xfd"


def plaintext(path):
    with path.open("rb") as f:
        head=f.read(4)
        f.seek(0)
        if head.startswith(b"BLEN"):
            data=f.read(MAX_BYTES+1)
        elif head.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=f) as gz:
                data=gz.read(MAX_BYTES+1)
        elif head == ZSTD:
            with subprocess.Popen(["/usr/bin/zstd","-d","-q","-c","--",path], stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
                data=proc.stdout.read(MAX_BYTES+1)
                if len(data)>MAX_BYTES:
                    proc.kill()
                if proc.wait(timeout=5)!=0 and len(data)<=MAX_BYTES:
                    raise ValueError("could not decode Blender compression")
        else:
            raise ValueError("unknown Blender header")
    if not (7<len(data)<=MAX_BYTES and data.startswith(b"BLENDER")):
        raise ValueError("invalid or oversized uncompressed Blender file")
    return data


def matches(doc):
    clean=doc.replace(b"\\/",b"/")
    # Do not treat Blender-relative //textures/name.png as absolute.
    return dict(linux=len(re.findall(rb"(?<![a-z0-9/])"+ROOTS,clean,re.I)),
                desktop=len(re.findall(rb"(?<![a-z0-9])"+WIN,clean,re.I)),
                file_uri=len(re.findall(FILE_URI,clean,re.I)))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    a=p.parse_args()
    if not a.source.is_file() or a.source.is_symlink() or not (0<a.source.stat().st_size<=MAX_BYTES):
        p.error("expected a bounded regular file")
    before=sha256(a.source.read_bytes()).hexdigest()
    body=plaintext(a.source); result=matches(body)
    print(json.dumps(dict(blend_sha256=before,uncompressed_bytes=len(body),path_evidence=result),sort_keys=True))
    if any(result.values()):
        raise SystemExit(2)
    if sha256(a.source.read_bytes()).hexdigest()!=before:
        raise SystemExit(3)


if __name__=="__main__":
    main()
