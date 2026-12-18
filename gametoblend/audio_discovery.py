"""Read-only audio discovery; structural validation is not playback validation."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import mmap
import re
import struct
import zlib
from pathlib import Path

LIMIT = 64 * 1024 * 1024
MAGIC = re.compile(rb"RIFF|RIFX|BKHD|AKPK|FSB5|OggS")


def parse_bank(buf):
    invalid = {"status": "invalid_bank", "media": []}
    if len(buf) < 12 or buf[:4] != b"BKHD":
        return invalid
    chunks = {}
    pos = 0
    while pos < len(buf):
        if len(buf) - pos < 8:
            return invalid
        tag, size = struct.unpack_from("<4sI", buf, pos)
        start = pos + 8
        end = start + size
        if end > len(buf) or not re.fullmatch(rb"[A-Z0-9]{4}", tag) or tag in chunks:
            return invalid
        chunks[tag] = start, end
        pos = end
    if chunks[b"BKHD"][1] - chunks[b"BKHD"][0] < 4:
        return invalid
    result = {"status": "bank_no_embedded_media", "media": [],
              "chunks": [k.decode("ascii") for k in chunks]}
    if b"DIDX" not in chunks and b"DATA" not in chunks:
        return result
    result["status"] = "bank_media_unresolved"
    if b"DIDX" not in chunks or b"DATA" not in chunks:
        return result
    a, b = chunks[b"DIDX"]
    start, end = chunks[b"DATA"]
    if (b - a) % 12:
        return invalid
    for pos in range(a, b, 12):
        mid, off, size = struct.unpack_from("<III", buf, pos)
        if not size or off + size > end - start:
            return invalid
        result["media"].append({"id": mid, "offset": start + off, "length": size})
    if result["media"]:
        result["status"] = "bank_embedded_media"
    return result


def _wave_length(buf, start):
    if len(buf) - start < 12 or buf[start+8:start+12] != b"WAVE":
        return None
    endian = ">" if buf[start:start+4] == b"RIFX" else "<"
    end = start + 8 + struct.unpack_from(endian + "I", buf, start+4)[0]
    if end > len(buf) or end < start+12:
        return None
    pos = start+12
    fmt = data = False
    while pos < end:
        if pos+8 > end:
            return None
        tag, size = struct.unpack_from(endian + "4sI", buf, pos)
        pos += 8
        if pos+size > end:
            return None
        fmt |= tag == b"fmt " and size >= 16
        data |= tag == b"data" and size > 0
        pos += size + (size & 1)
    return end-start if fmt and data and pos == end else None


def _inflate(buf):
    if len(buf) > LIMIT:
        return None
    head = buf[:2]
    if head == b"\x1f\x8b":
        label, mode = "gzip", 31
    elif len(head) == 2 and head[0] & 15 == 8 and int.from_bytes(head, "big") % 31 == 0:
        label, mode = "zlib", 15
    else:
        return None
    try:
        obj = zlib.decompressobj(mode)
        out = obj.decompress(buf, LIMIT+1)
        if len(out) <= LIMIT and obj.eof and not obj.unused_data and not obj.unconsumed_tail:
            return label, out
    except zlib.error:
        pass
    return None


def inspect_payload(buf, *, decompress=True, coverage=None):
    hits = []
    if buf[:4] == b"BKHD":
        result = parse_bank(buf)
        hits.append(dict(result, offset=0, length=len(buf), compression=[]))
        if result["status"] != "invalid_bank":
            return hits
    for i, match in enumerate(MAGIC.finditer(buf)):
        if i >= 20000:
            if coverage is not None:
                coverage.append("signature_limit")
            break
        off, tag = match.start(), match.group()
        if tag in (b"RIFF", b"RIFX"):
            n = _wave_length(buf, off)
            if n:
                hits.append({"status": "wave_container", "offset": off, "length": n, "compression": []})
        elif off == 0 and tag in (b"AKPK", b"FSB5", b"OggS"):
            hits.append({"status": "unvalidated_signature", "format": tag.decode(),
                         "offset": off, "length": len(buf), "compression": []})
    if decompress and not hits:
        inflated = _inflate(buf)
        if inflated:
            label, out = inflated
            for hit in inspect_payload(out, decompress=False, coverage=coverage):
                hit["compression"] = [label]
                hits.append(hit)
    return hits


def discover(source, *, unity=True, paths=None):
    source = Path(source).resolve(strict=True)
    if not source.is_dir():
        raise ValueError("source must be a directory")
    report = {"findings": [], "errors": [], "coverage": {"unity_enabled": unity,
              "files": 0, "unity_containers": 0, "unity_objects": 0, "audio_clips": 0}}
    cov = report["coverage"]
    unitypy = None
    if unity:
        try:
            import UnityPy as unitypy
        except ImportError as exc:
            report["errors"].append({"source": ".", "error": str(exc)})
    for path in sorted(source.rglob("*") if paths is None else paths):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(source):
            continue
        rel = path.relative_to(source).as_posix()
        cov["files"] += 1
        hits = []
        limitations = []
        try:
            with path.open("rb") as f:
                head = f.read(16)
                if not head:
                    continue
                with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
                    hits.extend(inspect_payload(buf, coverage=limitations))
            is_unity = head.startswith((b"UnityFS\0", b"UnityRaw\0", b"UnityWeb\0")) or path.suffix == ".assets" or path.name in ("globalgamemanagers", "level0", "level1")
            if unitypy is not None and is_unity:
                cov["unity_containers"] += 1
                env = unitypy.load(path.read_bytes())
                for obj in env.objects:
                    cov["unity_objects"] += 1
                    kind = obj.type.name
                    if kind not in ("AudioClip", "TextAsset"):
                        continue
                    prov = {"object_path_id": obj.path_id, "container": str(obj.assets_file.name), "object_type": kind}
                    try:
                        data = obj.read()
                        prov["object_name"] = data.m_Name
                        if kind == "AudioClip":
                            cov["audio_clips"] += 1
                            hits.append(dict(prov, status="unity_audio_clip_indexed"))
                        else:
                            raw = data.m_Script
                            raw = raw.encode("utf-8", "surrogateescape") if isinstance(raw, str) else bytes(raw)
                            hits.extend(dict(h, **prov) for h in inspect_payload(raw, coverage=limitations))
                    except Exception as exc:
                        report["errors"].append(dict(prov, source=rel, error=str(exc)))
        except Exception as exc:
            report["errors"].append({"source": rel, "error": str(exc)})
        for limit in limitations:
            report["errors"].append({"source": rel, "error": limit})
        if hits:
            try:
                with path.open("rb") as f:
                    digest = hashlib.file_digest(f, "sha256").hexdigest()
                report["findings"].extend(dict(h, source=rel, source_sha256=digest) for h in hits)
            except OSError as exc:
                report["errors"].append({"source": rel, "error": str(exc)})
    cov["findings"] = len(report["findings"])
    cov["error_count"] = len(report["errors"])
    return report


def _discover_job(args):
    source, paths = args
    return discover(source, paths=paths)


def discover_parallel(source, workers):
    source = Path(source).resolve(strict=True)
    if not source.is_dir():
        raise ValueError("source must be a directory")
    paths = sorted((p for p in source.rglob("*") if p.is_file() and not p.is_symlink()),
                   key=lambda p: p.stat().st_size, reverse=True)
    # One-file jobs balance large containers across workers.
    result = {"findings": [], "errors": [], "coverage": {"unity_enabled": True,
              "files": 0, "unity_containers": 0, "unity_objects": 0, "audio_clips": 0,
              "findings": 0, "error_count": 0}}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for report in pool.map(_discover_job, [(source, [p]) for p in paths]):
            for key in ("findings", "errors"):
                result[key].extend(report[key])
            for key in result["coverage"]:
                if key != "unity_enabled":
                    result["coverage"][key] += report["coverage"][key]
    return result


def runtime_paths(log):
    rows = []
    for line in log.splitlines():
        m = re.search(r'\b(?:open|openat|openat2)\([^"]*"((?:\\.|[^"\\])*)".*\)\s*=\s*(-?\d+)', line)
        if m and re.search(r'\.(?:wem|bnk|pck|fsb|wav|ogg|mp3|bank)$|StreamingAssets|SoundBanks', m[1], re.I):
            rows.append({"path": m[1], "opened": int(m[2]) >= 0, "evidence": line})
    return rows


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--no-unity", action="store_true")
    cli.add_argument("--runtime-log", type=Path)
    cli.add_argument("--workers", type=int, default=1)
    args = cli.parse_args(argv)
    if not 1 <= args.workers <= 8:
        cli.error("--workers must be 1–8")
    report = discover_parallel(args.source, args.workers) if args.workers > 1 and not args.no_unity else discover(args.source, unity=not args.no_unity)
    if args.runtime_log:
        report["runtime_paths"] = runtime_paths(args.runtime_log.read_text(errors="replace"))
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 2 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
