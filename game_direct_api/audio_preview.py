"""Two reviewed authored Wwise Play leaves, not a general audio or runtime exporter."""
from array import array
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from adapters.blender.export_static import publish
from examples.worm_pilot.qa_privacy import matches

from .dots import require
from .extraction.banks import _iter_chunks
from .extraction.unity import custom_bank
from .library import locations, tool
from .library_gate import confined, file_hash

HERE = Path(__file__).resolve().parent
HEADER = "mognol/StreamingAssets/Audio/GeneratedSoundBanks/Wwise_IDs.h"
HEADER_SHA = "63b214787b5c6f97b87170279c5602d14c0be08a42ee01a3da93322b71ed972f"
DECODER_SHA = "e736da315053bf91796d01eca18b54cbcc2d5b328eecdaf15786e7838251f581"
# Independently reviewed single Event -> Play -> Sound -> embedded WEM
# chains in these exact immutable bank bytes, not a HIRC parser.
EVENTS = (
    dict(event="CS_CARDOOR_CLOSE_01", event_id=2839063557, play_id=81463042,
         sound_id=671608904, member="base", source_size=64061143,
         source_sha256="77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
         container="CAB-402b8a2afe05cda8cb99607455efc87b",
         path_id=2681706343333191404, bank_name="WwiseMain", bank_offset=48, bank_size=7259094,
         bank_sha256="acfd8653068debc032a6fa50ba78de73bab20cd1d4509c058c4ecfd821d6f418",
         media_id=423347303, offset=3064112, length=3484,
         wem_sha256="9677cf70ca5d647aaed86fc397b15d00b0db8fbd3fc00c56349b4bb1dc217fbe",
         pcm_sha256="c1e2d2a224ba173d021f6c4429f56807ebdc56823a6b8f11b1aaadd3afe065f6",
         rate=12000, samples=6080, format=1, bits=16, fps=75, frames=38),
    dict(event="PLAY_CLUBMUSIC", event_id=439171131, play_id=956458848,
         sound_id=940913000, member="basecityofsun", source_size=23483563,
         source_sha256="d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf",
         container="CAB-6c8ca290717211f4e29460929bba8cb9",
         path_id=-2280607995893206049, bank_name="WwiseCityOfSun", bank_offset=52, bank_size=437652,
         bank_sha256="aaf965aa1d4adaf59d499c4e85c52607ba01ec5a2617f22ae5c584e62d3b3100",
         media_id=73713816, offset=5280, length=74632,
         wem_sha256="7c43b2836b9c5ff9e71b708fc6856a7d69989c8e13b1d1d42dec5a0b4490501a",
         pcm_sha256="a91dbc30ff11702641239a4754fdc09e7447506ee5cf94f69f4dc40fc51d1c05",
         rate=24000, samples=269894, format=3, bits=32, fps=60, frames=675),
)
SCRIPT_ID = -2298738449211190472


def sha(raw):
    return sha256(raw).hexdigest()


def pcm(data):
    """Extract bounded mono integer/float samples used by these two exact previews."""
    require(len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
            and struct.unpack_from("<I", data, 4)[0] == len(data) - 8, "bad WAV header")
    pos, chunks = 12, {}
    while pos < len(data):
        require(pos + 8 <= len(data), "truncated WAV chunk")
        tag, size = struct.unpack_from("<4sI", data, pos)
        end = pos + 8 + size
        require(end + (size & 1) <= len(data), "truncated WAV data")
        if tag in (b"fmt ", b"data"):
            require(tag not in chunks, "duplicate WAV chunk")
            chunks[tag] = data[pos+8:end]
        pos = end + (size & 1)
    fmt, samples = chunks.get(b"fmt ", b""), chunks.get(b"data", b"")
    require(len(fmt) >= 16 and samples, "missing WAV format/data")
    kind, channels, rate, avg, align, bits = struct.unpack_from("<HHIIHH", fmt)
    require(((kind, bits) in ((1, 16), (3, 32)) and channels == 1 and rate > 0
             and align == bits // 8 and avg == rate * align and len(samples) % align == 0),
            "unexpected WAV format")
    return (kind, rate, bits), samples


def checked_file(path, limit):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= limit,
            f"expected bounded regular file: {path.name}")
    with path.open('rb') as handle:
        raw = handle.read(limit + 1)
    require(0 < len(raw) <= limit, f'size changed: {path.name}')
    return raw


def require_portable_blend(path, known_paths):
    # Save uncompressed: the read-only portable gate adds no Zstd dependency.
    raw = checked_file(path, 4 << 20)
    require(raw.startswith(b"BLENDER"), "invalid portable Blender header")
    flags = matches(raw)
    require(not any(flags.values()) and
            not any(os.fsencode(p) in raw or os.fsencode(p.as_posix()) in raw for p in known_paths),
            "private path in audio preview")
    return flags


def run(args, work, *, blender=False):
    env = {k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH", "SYSTEMROOT", "WINDIR")
           if k in os.environ}
    env.update(HOME=str(work), XDG_CACHE_HOME=str(work), TMPDIR=str(work), OMP_NUM_THREADS="1")
    if blender:
        env.update(HOME="/", XDG_CONFIG_HOME="/.config", XDG_DATA_HOME="/.local/share")
    result = subprocess.run([str(a) for a in args], cwd=work, env=env, capture_output=True,
                            text=True, timeout=60, check=False)
    require(result.returncode == 0,
            f"{Path(args[0]).name} failed: {(result.stderr or result.stdout).strip()[-600:]}")
    return result.stdout


def select_wem(source, event, binary, work):
    path = "mognol/StreamingAssets/Standalone/Bundles/" + event["member"]
    raw = checked_file(confined(source, path), event["source_size"])
    require(len(raw) == event["source_size"] and sha(raw) == event["source_sha256"],
            f"source SHA-256 mismatch: {event['member']}")
    import UnityPy

    env = UnityPy.load(raw)
    objects = [o for o in env.objects if str(o.assets_file.name) == event["container"]]
    scripts = [o.read() for o in objects if o.type.name == "MonoScript" and o.path_id == SCRIPT_ID]
    pairs = [o for o in objects if o.type.name == "MonoBehaviour" and o.path_id == event["path_id"]]
    require(len(scripts) == len(pairs) == 1 and
            (scripts[0].m_ClassName, scripts[0].m_Namespace, scripts[0].m_AssemblyName)
            == ("CBundleFileConfig", "WalkingZombie", "WalkingZombie.dll"), "ambiguous soundbank owner")
    obj = pairs[0].get_raw_data()
    require(len(obj) >= 28 and struct.unpack_from("<iq", obj, 16) == (0, SCRIPT_ID),
            "unbound soundbank")
    name, offset, bank = custom_bank(obj) or (None, None, b"")
    require(len(bank) == event["bank_size"] and (name, offset, sha(bank)) ==
            (event["bank_name"], event["bank_offset"], event["bank_sha256"]), "soundbank pin mismatch")
    bankfile = work / "selected.bnk"
    bankfile.write_bytes(bank)
    index = json.loads(run([binary, "bank", bankfile], work))
    bankfile.unlink()
    matches = [m for m in index["media"] if m["id"] == event["media_id"]]
    require(index.get("version") == 135 and matches ==
            [{"id": event["media_id"], "offset": event["offset"], "length": event["length"]}],
            "missing or ambiguous native DIDX entry")
    offset, length = event["offset"], event["length"]
    wem = bank[offset:offset+length]
    require(len(wem) == length and sha(wem) == event["wem_sha256"], "WEM pin mismatch")
    # Cross-check the required chunks covered by the immutable event-banking proof.
    chunks, error = _iter_chunks(bank)
    require(not error and all(c in chunks for c in (b"HIRC", b"DIDX", b"DATA")), "incomplete bank")
    result = work / "selected.wem"
    result.write_bytes(wem)
    return result


def compare(wav, original, event):
    width = event["bits"] // 8
    format, payload = pcm(checked_file(wav, 2 << 20))
    rate, samples = event["rate"], event["samples"]
    finish = event["frames"] * rate // event["fps"]
    require(format == (event["format"], rate, event["bits"]) and len(payload) >= finish * width,
            "unexpected Blender mix format")
    x, y = array("f" if event["format"] == 3 else "h"), array("f" if event["format"] == 3 else "h")
    x.frombytes(original)
    y.frombytes(payload)
    if sys.byteorder != "little":
        x.byteswap()
        y.byteswap()
    clipped = 0
    for src, got in zip(x, y[:samples], strict=True):
        expected = src
        if event["format"] == 3:
            require(math.isfinite(src), "nonfinite source sample")
            expected = max(-1.0, min(1.0, src))
            clipped += expected != src
        require(got == expected, "Blender changed an in-range source sample")
    require(not any(y[samples:finish]), "nonzero padding within timeline")
    return dict(samples=samples, output_clipped_samples=clipped,
                timeline_padding_samples=finish-samples, post_timeline_samples=len(y)-finish,
                post_timeline_peak=max(map(abs, y[finish:]), default=0), mixdown_pcm_sha256=sha(payload))


def build(source, output, *, binary=None, decoder, blender=None):
    source, output = locations(source, output)
    require(not output.exists(), "choose a new audio-preview directory")
    decoder = Path(decoder)
    require(decoder.is_file() and os.access(decoder, os.X_OK) and not decoder.is_symlink()
            and file_hash(decoder) == DECODER_SHA, "decoder SHA-256 mismatch (vgmstream r2168 Linux x64)")
    decoder = decoder.resolve(strict=True)
    binary = tool(binary, "GDATB_BINARY", "game-direct-api")
    blender = tool(blender, "BLENDER", "blender")
    header = checked_file(confined(source, HEADER), 1 << 20)
    require(sha(header) == HEADER_SHA, "audio event header SHA-256 mismatch")
    require(shutil.disk_usage(output.parent).free >= 12 << 20, "audio-preview needs 12 MiB free")
    rows = []
    with tempfile.TemporaryDirectory(prefix=".audio-preview-", dir=output.parent) as temp:
        stage = Path(temp) / "publish"
        stage.mkdir()
        for e in EVENTS:
            with tempfile.TemporaryDirectory(prefix="asset-", dir=temp) as private:
                work = Path(private)
                marker = f"{e['event']} = {e['event_id']}U;".encode()
                require(header.count(marker) == 1, "missing or ambiguous source event")
                wem = select_wem(source, e, binary, work)
                wave = work / "source.wav"
                run([decoder, "-i", "-w", "-o", wave, wem], work)
                require(file_hash(decoder) == DECODER_SHA, "decoder changed")
                raw = checked_file(wave, 2 << 20)
                expected, samples = pcm(raw)
                require(expected == (e["format"], e["rate"], e["bits"])
                        and len(samples) == e["samples"] * (e["bits"] // 8)
                        and sha(samples) == e["pcm_sha256"], "decoded native sample pin mismatch")
                spec = dict(e, wav_sha256=sha(raw))
                packet = work / "spec.json"
                packet.write_text(json.dumps(spec))
                blend = stage / (e["event"] + ".blend")
                command = [blender, "-b", "--factory-startup", "--disable-autoexec",
                           "-t", "1", "--python-exit-code", "91",
                           "--python", HERE / "_audio_preview_blender.py", "--"]
                # Save beside the transient WAV so Blender remaps the VSE
                # Strip.dir itself to a plain relative directory as well.
                local_blend = work / blend.name
                run(command + ["make", packet, wave, local_blend], work, blender=True)
                privacy = require_portable_blend(local_blend, [source, output, work, stage])
                shutil.copyfile(local_blend, blend)
                blend_sha = file_hash(blend)
                moved = work / "relocated"
                moved.mkdir()
                copy = moved / "audio.blend"
                shutil.copyfile(blend, copy)
                wave.rename(work / "private-source.wav")
                checks = {}
                for mode in ("reopen", "append"):
                    mixed = moved / (mode + ".wav")
                    run(command + [mode, packet, copy, mixed], moved, blender=True)
                    checks[mode] = compare(mixed, samples, e)
                    mixed.unlink()
                require(file_hash(blend) == file_hash(copy) == blend_sha, "audio preview changed")
                rows.append(dict(spec, file=blend.name, sha256=blend_sha, checks=checks,
                                 portability_path_evidence=privacy))
        report = dict(schema="gdatb.audio_preview.v1", status="PREVIEW",
                      source_header_sha256=HEADER_SHA, decoder_sha256=DECODER_SHA,
                      runtime_verified=False, cataloged=False, rows=rows)
        (stage / "receipt.json").write_text(json.dumps(report, indent=2) + "\n")
        publish(stage, output)
    return report
