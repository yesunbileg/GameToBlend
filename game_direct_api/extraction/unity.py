"""Extract Wwise banks from typed CBundleFileConfig objects; no source mutation."""
import hashlib
import json
import struct
from pathlib import Path

from .banks import inspect_bank


def sha(data):
    return hashlib.sha256(data).hexdigest()


def custom_bank(raw):
    if len(raw) < 36:
        return None
    n = struct.unpack_from("<I", raw, 28)[0]
    pos = (32 + n + 3) & ~3
    if not 0 < n <= 256 or pos + 4 > len(raw):
        return None
    try:
        name = raw[32:32+n].decode("utf-8")
    except UnicodeError:
        return None
    size = struct.unpack_from("<I", raw, pos)[0]
    if size > len(raw) - pos - 4:
        return None
    bank = raw[pos+4:pos+4+size]
    if bank[:4] != b"BKHD":
        return None
    return name, pos+4, bank


def extract_unity_audio(source, output, pattern="*"):
    import UnityPy
    source, output = Path(source).resolve(strict=True), Path(output).resolve()
    if not source.is_dir() or output.is_relative_to(source):
        raise ValueError("source must be a directory; output must be outside it")
    output.mkdir(parents=True, exist_ok=False)
    (output/"banks").mkdir()
    (output/"media").mkdir()
    rows, banks, errors = [], [], []
    containers = objects = 0
    for path in sorted(source.rglob(pattern)):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            with path.open("rb") as f:
                if not f.read(8).startswith(b"UnityFS"):
                    continue
            source_bytes = path.read_bytes()
            env = UnityPy.load(source_bytes)
            containers += 1
            scripts = set()
            for obj in env.objects:
                if obj.type.name == "MonoScript":
                    if obj.read().m_ClassName == "CBundleFileConfig":
                        scripts.add((id(obj.assets_file), obj.path_id))
            for obj in env.objects:
                objects += 1
                if obj.type.name != "MonoBehaviour" or not scripts:
                    continue
                raw = obj.get_raw_data()
                if len(raw) < 28:
                    continue
                fid, sid = struct.unpack_from("<iq", raw, 16)
                if fid or (id(obj.assets_file), sid) not in scripts:
                    continue
                found = custom_bank(raw)
                if found is None:
                    continue
                name, offset, bank = found
                info = inspect_bank(bank)
                if info["status"] != "embedded_media":
                    errors.append({"source":str(path),"path_id":obj.path_id,"status":info["status"]})
                    continue
                prov = {"source":path.relative_to(source).as_posix(),
                        "source_sha256":sha(source_bytes), "container":str(obj.assets_file.name),
                        "path_id":obj.path_id,"object_name":name,"object_offset":offset}
                bankhash = sha(bank)
                bankfile = "banks/" + bankhash + ".bnk"
                dest = output / bankfile
                if not dest.exists():
                    with dest.open("xb") as f:
                        f.write(bank)
                banks.append(dict(prov, file=bankfile, sha256=bankhash, media_count=len(info["media"])))
                for m in info["media"]:
                    data = bank[m["offset"]:m["offset"]+m["length"]]
                    digest = sha(data)
                    file = f'media/{m["id"]}-{digest}.wem'
                    dest = output / file
                    if not dest.exists():
                        with dest.open("xb") as f:
                            f.write(data)
                    rows.append(dict(prov, **m, file=file, sha256=digest, bank_sha256=bankhash))
        except Exception as exc:
            errors.append({"source":str(path),"error":str(exc)})
    report = {"pattern":pattern,"containers":containers,"objects":objects,"banks":banks,"media":rows,"errors":errors}
    (output/"manifest.json").write_text(json.dumps(report,indent=2)+"\n")
    return report
