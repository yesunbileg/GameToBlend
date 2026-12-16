"""Deterministic GDATB batch: one pinned index, bounded isolated Blender, one publisher."""
import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time

from parallel_limits import Audit, PACKET_BYTES, allocation, bounded_command, live_slots

ADAPTERS = Path(__file__).resolve().parents[2] / "adapters" / "blender"
PRIVACY = Path(__file__).resolve().parents[1] / "worm_pilot"
HEX = re.compile("[0-9a-f]{64}")
IDS = ("owner_id", "renderer_id", "mesh_id", "material_id", "texture_id")
VISUAL = IDS[2:]
DOTS_IDS = ("source_sha256", "dependency_sha256", "shader_id", "shader_sha256", "slot")
ROOT = ADAPTERS.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from game_direct_api import dots, static_streams
LIMIT_BYTES = 1 << 20



class LedgerWriteError(RuntimeError):
    """A short/failed durable outcome append poisons the whole run ledger."""


def require(yes, label):
    if not yes:
        raise ValueError(label)


def hash_id(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def _variant(row, build):
    if "dependency_sha256" not in row:
        require(not ({"emission_texture_id", "shader_id", "dependencies", "slot"} & row.keys()),
                "legacy variant cannot declare a second material profile")
        return IDS, ["gdatb-static-object-local-v1", build, *(row[k] for k in VISUAL)]
    ids = IDS + DOTS_IDS
    roles = ["mesh_id", "material_id", "shader_id", "texture_id"]
    if "emission_texture_id" in row:
        ids += ("emission_texture_id",)
        roles.append("emission_texture_id")
        require(row["emission_texture_id"] != row["texture_id"], "aliased emission")
    if row.get("typed_slots") is True:
        require(row.get("cohort") == "supplemental" and "emission_texture_id" in row, "typed profile")
        ids += ("typed_slots","cohort")
        if "ao_texture_id" in row:
            require(row["ao_texture_id"] not in (row["texture_id"],row["emission_texture_id"]), "aliased AO")
            ids += ("ao_texture_id",)
            roles.append("ao_texture_id")
        if "supplemental_tint" in row:
            require(row["supplemental_tint"] is True and "ao_texture_id" not in row, "tint profile")
            ids += ("supplemental_tint",)
    else:
        require(not {"cohort","typed_slots","supplemental_tint","ao_texture_id"}.intersection(row),
                "unexpected typed claims")
    require(type(row["slot"]) is int and row["slot"] == 0, "single slot required")
    refs = row["dependencies"]
    require([ref[0] for ref in refs] == roles and all(
            len(ref) == 4 and ref[1] == row[ref[0]] and all(map(hash_id, ref[1:])) for ref in refs)
            and refs[2][3] == row["shader_sha256"]
            and sha256(encode(["gdatb-slot-v1", 0, refs])[:-1]).hexdigest() == row["dependency_sha256"],
            "dependency changed")
    scope = dict(game_id="wz2", build_id=build, source_sha256=row["source_sha256"], member=row["scene"])
    for item in ("owner", "renderer"):
        require(dots.asset_id(dict(scope, path_id=row[item+"_path_id"])) == row[item+"_id"],
                "placement source mismatch")
    return ids, ["gdatb-static-object-local-v2", build, row["dependency_sha256"]]


def plan(rows, expected, build, require_claims=False):
    """Validate exactly one census row per position and group exact local variants."""
    require(type(expected) is int and 0 < expected <= 200_000 and hash_id(build), "expected census count and build")
    seen, owners, variants, sources, claims = set(), set(), {}, {}, {}
    counts, last = Counter(), {}
    for row in rows:
        require(isinstance(row, dict) and row.get("scope") == "scene_instance"
                and isinstance(row.get("scene"), str) and row["scene"]
                and type(row.get("offset")) is int and row["offset"] >= 0, "census row")
        position = row["scene"], row["offset"]
        owner = row.get("owner_id")
        require(position not in seen, "duplicate scene offset")
        seen.add(position)
        counts[position[0]] += 1
        last[position[0]] = max(last.get(position[0], -1), position[1])
        require(hash_id(owner) and owner not in owners, "missing or repeated owner identity")
        owners.add(owner)
        state = row.get("status")
        if state == "HOLD":
            require(isinstance(row.get("reason"), str) and row["reason"], "classified source HOLD")
            continue
        require(state == "CANDIDATE" and all(hash_id(row.get(k)) for k in IDS), "invalid case IDs")
        fields, payload = _variant(row, build)
        variant = sha256(encode(payload)[:-1]).hexdigest()
        key = variant
        if require_claims:
            rep_claim = row.get("representative_owner_id")
            require(row.get("variant_id") == variant and hash_id(rep_claim), "census variant identity")
            claims.setdefault(key, set()).add(rep_claim)
        rep = {k: row[k] for k in fields}
        current = variants.get(key)
        if current is None:
            variants[key] = dict(rep, instances=1, variant_id=variant)
            sources[key] = position
        else:
            current["instances"] += 1
            if position < sources[key]:
                current.update(rep)
                sources[key] = position
    require(len(seen) == expected, "incomplete scene instance census")
    require(all(last[scene] + 1 == n for scene, n in counts.items()), "noncontiguous scene offsets")
    if require_claims:
        require(all(claims[key] == {row["owner_id"]} for key, row in variants.items()),
                "census representative differs from first source position")
    return sorted(variants.values(), key=lambda r: r["variant_id"])


def failure(stage, actual):
    """A result ledger must not leak stderr or private filesystem paths."""
    return f"{stage}:{type(actual).__name__}"


def validate_outcome(case, row):
    state = row.get("status")
    require(row.get("variant_id") == case["variant_id"] and
            state in ("PREVIEW", "HOLD", "ERROR", "NOT_RUN_BUDGET"), "outcome state")
    if state == "PREVIEW":
        require(all(hash_id(row.get(k)) for k in ("artifact_sha256", "receipt_sha256", "rgb_sha256"))
                and row.get("asset_path") == f"PREVIEW/{case['variant_id']}/asset.blend"
                and row.get("ready") is False and row.get("runtime_verified") is False,
                "unverified preview outcome")
    else:
        require(isinstance(row.get("reason"), str) and row["reason"]
                and "artifact_sha256" not in row, "non-preview needs a real reason")
    return row


def rows(path):
    if path.name in static_streams.NAMES:
        yield from static_streams.records(path.parent,path.name)
        return
    require(path.is_file() and not path.is_symlink(), "regular census input")
    with path.open("rb") as src:
        while raw := src.readline(LIMIT_BYTES + 1):
            require(raw.endswith(b"\n") and len(raw) <= LIMIT_BYTES, "bounded census rows")
            yield dots.loads(raw)


def load(path):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= LIMIT_BYTES,
            "bounded regular JSON")
    return dots.loads(path.read_bytes())


def catalog(path, expected):
    categories, seen = Counter(), set()
    for row in rows(path):
        key = row.get("asset_id") or row.get("id")
        kind = row.get("type") or row.get("asset_type")
        require(hash_id(key) and key not in seen and type(kind) is str and kind, "catalog custody")
        seen.add(key)
        categories[kind] += 1
    require(len(seen) == expected and len(seen) > 0, "incomplete indexed asset catalog")
    return dict(sorted(categories.items()))


class NativeWorker:
    def __init__(self, binary, source, packets, log, *, census=False):
        cmd = [binary, "static-worker", source, packets]
        if census:
            cmd.append("--census")
        self.process = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=log, bufsize=0)
        self.buffer = bytearray()
        self.seq = 0

    def page(self, endpoint, query, timeout):
        request = encode(dict(endpoint=endpoint, query=query))
        require(len(request) <= 8192 and self.process.stdin.write(request) == len(request),
                "short or oversized native page request")
        reply = self.line(timeout, (32 << 20) + 1024)
        require(type(reply.get("code")) is int and set(reply) == {"code", "data"},
                "invalid native page")
        if reply["code"] in (400, 404, 422) and reply["data"] is None:
            from adapters.blender.batch_census import PageUnavailable
            raise PageUnavailable()
        require(reply["code"] == 200 and type(reply["data"]) in (dict, list), "native census failed")
        return reply["data"]

    def finish_census(self):
        request = encode(dict(finish=True))
        require(self.process.stdin.write(request) == len(request), "native census termination failed")

    def line(self, timeout, limit=1 << 17):
        fd = self.process.stdout.fileno()
        deadline = time.monotonic() + timeout
        offset = 0
        while self.buffer.find(b"\n", offset) < 0:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                raise TimeoutError("native worker timed out")
            data = os.read(fd, 16384)
            if not data:
                raise EOFError("native worker ended")
            offset = len(self.buffer)
            self.buffer.extend(data)
            require(len(self.buffer) <= limit, "oversized native response")
        line, self.buffer = self.buffer.split(b"\n", 1)
        reply = dots.loads(line)
        require(isinstance(reply, dict), "native response object")
        return reply

    def job(self, case, timeout):
        fields = {k: case[k] for k in IDS[:2]}
        if case.get("typed_slots") is True:
            fields["slots"] = True
        request = encode(fields)
        require(self.process.stdin.write(request) == len(request), "short native request")
        seq = self.seq
        self.seq += 1
        result = self.line(timeout)
        require(type(result.get("seq")) is int and result["seq"] == seq
                and result.get("status") in ("STATIC_INPUT", "HOLD"),
                "native response order")
        return seq, result

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.process.stdout.close()


@contextmanager
def native(binary, source, packets, log):
    worker = NativeWorker(binary, source, packets, log)
    try:
        yield worker
    finally:
        worker.close()


def blender_call(blender, script, args, temp, log, deadline, observe=None):
    # Keep user settings disabled and every writable child scratch path private.
    scratch = temp/"blender-tmp"
    scratch.mkdir(mode=0o700, exist_ok=True)
    env = dict(os.environ, HOME="/", XDG_CONFIG_HOME="/.config",
               XDG_CACHE_HOME=str(scratch/"cache"), XDG_DATA_HOME="/.local/share",
               TMPDIR=str(scratch), PYTHONDONTWRITEBYTECODE="1",
               OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
               BLIS_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("wall-time cap during verification")
    cmd = bounded_command([blender, "-b", "--factory-startup", "--disable-autoexec",
                           "-t", "1", "--python-exit-code", "91", "--python",
                           ADAPTERS / script, "--", *args])
    stage = args[0] if script == "preview_static.py" else "rgb"
    # A file, not an unbounded stdout pipe, lets RLIMIT_FSIZE also cap child logs.
    with tempfile.TemporaryFile(dir=scratch) as captured:
        with subprocess.Popen(cmd, env=env, cwd=temp, stdin=subprocess.DEVNULL,
                              stdout=captured, stderr=subprocess.STDOUT) as proc:
            try:
                with (observe(stage, proc) if observe is not None else nullcontext()):
                    try:
                        proc.wait(timeout=min(90, remaining))
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
                        raise
            finally:
                captured.seek(0)
                data = captured.read(LIMIT_BYTES + 1)
                log.write(data[:LIMIT_BYTES])
                log.flush()
            require(len(data) <= LIMIT_BYTES, "Blender diagnostic log exceeded safe capture")
            if proc.returncode:
                raise subprocess.CalledProcessError(proc.returncode, cmd, data)
            return data


def verify_build(blender, case, native_reply, packet, final, temp, log, deadline, observe=None,
                 *, cache=None):
    if str(ADAPTERS) not in sys.path:
        sys.path.insert(0, str(ADAPTERS))
    if str(PRIVACY) not in sys.path:
        sys.path.insert(0, str(PRIVACY))
    from export_static import check_shader_proof, digest
    from proof_static import check_packet
    from qa_privacy import matches as privacy_matches, plaintext
    checked = check_packet(packet)
    doc = checked["manifest"]
    h = digest(packet / "manifest.json")
    typed = case.get("typed_slots") is True
    dual = "emission_texture_id" in case
    require(typed == (doc.get("profile") == "gdatb.static.slots.v1"),"wrong material packet profile")
    if typed:
        ordered = [case[k] for k in ("texture_id","emission_texture_id","ao_texture_id") if k in case]
        require(len(doc["slots"]) == 1 and doc["material_ids"] == [case["material_id"]]
                and doc["texture_ids"] == ordered, "wrong ordered material or texture roles")
        ids = ("owner_id","renderer_id","mesh_id","material_ids","texture_ids")
        slot = doc["slots"][0]
        texture = doc["files"][slot["texture_file"]]
    else:
        ids = tuple(k for k in IDS if k != "material_id")
        require(("emission_texture_id" in doc) == dual == ("emission_texture_id" in native_reply),
                "wrong texture profile in native packet")
        if dual:
            ids += ("emission_texture_id",)
        texture = doc["files"]["texture.png"]
    if "dependency_sha256" in case:
        from game_direct_api.static_packets import binding
        binding(checked,case)
    require(native_reply["runtime_verified"] is False and native_reply["manifest_sha256"] == h
            and all(doc[k] == native_reply[k] and (k not in case or case[k] == doc[k]) for k in ids)
            and checked["authored"]["slots"][0]["material_id"] == case["material_id"],
            "packet provenance or exact material identity")
    asset, receipt, color = (final / k for k in ("asset.blend", "receipt.json", "rgb.json"))
    extra = {}
    if cache is not None:
        from resume import cache_key
        require(cache.recipe["build"] == doc["build"], "packet belongs to another build")
        extra.update(cache_key=cache_key(case, h, cache.recipe), cache=cache.restore(case, h, asset))
    # A hit only saves the export. Verification, independent RGB/emission,
    # packed images and privacy proof are mandatory on every fresh copy.
    if extra.get("cache") != "hit":
        blender_call(blender, "preview_static.py", ("export", packet, asset), temp, log, deadline, observe)
    blender_call(blender, "preview_static.py", ("verify", packet, asset, receipt), temp, log, deadline, observe)
    proof = load(receipt)
    saved = digest(asset)
    require(proof["schema"] == "gdatb.static.receipt.v1" and proof["status"] == "STATIC_PREVIEW"
            and proof["ready"] is False and proof["runtime_verified"] is False
            and proof["material_views"] > 0
            and proof["checks"] == ["scripts_off_reopen", "fresh_object_append"]
            and all(proof[k] == doc[k] for k in (*ids, "game", "build"))
            and proof["manifest_sha256"] == h == digest(packet / "manifest.json")
            and proof.get("source_scope") == case.get("source_scope")
            and (proof["material"]["slots"][0] if typed else proof["material"])["packed_sha256"] == texture
            and proof["triangles"] == doc["mesh"]["triangles"] and proof["sha256"] == saved,
            "Blender proof identity")
    check_shader_proof(checked, proof["material"])
    data = blender_call(blender, "verify_swatches.py", (packet, asset), temp, log, deadline, observe)
    matches = [line.split(b" ", 1)[1] for line in data.splitlines() if line.startswith(b"CPU_SWATCH_PASS ")]
    require(len(matches) == 1, "independent CPU color evidence missing")
    from qa_auto_ledger import emission
    rgb = dots.loads(matches[0])
    if typed:
        from export_static import check_color_proof
        from adapters.blender.material_ready import verify_typed_receipt
        extra["packed_emission_sha256"] = doc["files"][slot["emission_file"]]
        if "ao_texture_id" in case:
            extra["packed_ao_sha256"] = doc["files"][slot["ao_file"]]
        check_color_proof(checked,rgb,saved)
        verify_typed_receipt(dict(case,sha256=saved),proof,rgb)
    else:
        if dual:
            extra["packed_emission_sha256"] = doc["files"]["emission.png"]
        emission(dict(case, packed_texture_sha256=texture, **extra), proof, rgb)
    require(rgb.get("blend_sha256") == saved == digest(asset)
            and rgb.get("uv_centroids") == proof["triangles"] and rgb.get("backface_culled") is True
            and type(rgb.get("max_linear_rgb_error")) in (int, float)
            and 0 <= rgb["max_linear_rgb_error"] < 1e-5,
            "unconfirmed source RGB witness")
    private_path_matches = privacy_matches(plaintext(asset))
    require(not any(private_path_matches.values()) and digest(asset) == saved,
            "standalone preview has private path metadata")
    with color.open("xb") as w:
        w.write(encode(rgb))
    require(set(final.iterdir()) == {asset, receipt, color}, "unexpected published item")
    return dict(artifact_sha256=saved, receipt_sha256=digest(receipt), rgb_sha256=digest(color),
                bytes=sum(p.stat().st_size for p in final.iterdir()), vertices=proof["vertices"],
                triangles=proof["triangles"], name=checked["geometry"]["name"],
                native_manifest_sha256=h, packed_texture_sha256=texture,
                private_path_matches=private_path_matches, ready=False, runtime_verified=False, **extra)


def reason(text):
    return text if isinstance(text, str) and re.fullmatch("[A-Za-z0-9_. :,()=-]{1,180}",text) else "native gate rejected"


def isolated_build(blender, case, reply, packet, temp, deadline, observe, cache=None):
    """Workers prepare only; the coordinator is the sole publication owner."""
    final = temp / "result"
    final.mkdir(mode=0o700)
    with (temp / "blender.log").open("xb") as log:
        opts = dict(cache=cache) if cache is not None else {}
        return verify_build(blender, case, reply, packet, final, temp, log, deadline, observe, **opts)


def export_all(binary, blender, source, census, output, max_mib, max_jobs, max_seconds,
               blender_workers=3, *, session=None):
    started = session.started if session else time.monotonic()
    deadline = started + max_seconds
    source = source.resolve(strict=True)
    census = census.resolve(strict=True)
    output = output.parent.resolve(strict=True) / output.name
    require(source.is_dir() and not output.is_relative_to(source)
            and not output.is_relative_to(census), "new private run output")
    if session:
        require(output == session.output and not output.is_symlink()
                and set(output.iterdir()) == {output / "packets", output / "concurrency.jsonl"}
                and not (output / "packets").is_symlink() and not any((output / "packets").iterdir()),
                "unexpected pre-existing session contents")
    else:
        require(not os.path.lexists(output), "new private run output")
    status = load(census / "status.json")
    summary = load(census / "summary.json")
    require(status["game"] == "wz2" and hash_id(status["build"])
            and summary.get("schema") == "gdatb.census.v1" and summary.get("coverage_complete") is True
            and summary.get("build") == status["build"] and summary.get("ready") is False
            and summary.get("runtime_verified") is False
            and type(status.get("verified_sources")) is int and status["verified_sources"] > 0,
            "complete pinned census required")
    for name in static_streams.names(census):
        full = census / name
        require(full.is_file() and not full.is_symlink(), "census file custody")
        with full.open("rb") as stream:
            require(file_digest(stream, "sha256").hexdigest() == summary["files"][name],
                    "census file digest changed")
    assets = catalog(census / "assets.jsonl", status["assets"])
    require(assets == status["counts"] == summary["catalog"]["by_type"], "catalog type denominator")
    cases = plan(rows(census / "instances.jsonl"), status["instances"], status["build"], require_claims=True)
    require(sum(c["instances"] for c in cases) == summary["instances"]["candidates"]
            and len(cases) == summary["instances"]["unique_object_local_variants"],
            "exact census candidate denominator")
    # Admission is measured *before* opening the (large) native index.
    limits = session.limits if session else allocation(blender_workers)
    slots = limits["workers_effective"]
    packets, published = output / "packets", output / "PREVIEW"
    if not session:
        output.mkdir(mode=0o700)
        packets.mkdir(mode=0o700)
    published.mkdir(mode=0o700)
    used, attempted, tallies, errors = 0, 0, Counter(), Counter()
    interrupted_packets = set()
    cleanup_warnings = 0
    ledger_broken = False
    max_bytes = max_mib << 20
    # Resolve these shared modules before entering the thread pool. Each
    # Blender process imports the unchanged recipe independently.
    for directory in (ADAPTERS, PRIVACY):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    from export_static import digest as final_digest, publish
    from proof_static import check_packet as _preload_packet
    from qa_privacy import plaintext as _preload_privacy

    with (output / "outcome.jsonl").open("xb") as ledger, \
            (output / "private-run.log").open("xb") as log, \
            (nullcontext() if session else (output / "concurrency.jsonl").open("xb")) as trace:
        def journal(case, ordinal, row):
            nonlocal ledger_broken
            require(ordinal == sum(tallies.values()), "publication order changed")
            result = validate_outcome(case, dict(case, ordinal=ordinal, **row))
            data = encode(result)
            try:
                if ledger_broken or ledger.write(data) != len(data):
                    raise OSError("short outcome ledger write")
                ledger.flush()
            except OSError as exc:
                ledger_broken = True
                raise LedgerWriteError("outcome ledger append failed; run cannot be sealed") from exc
            if session:
                session.progress.record(result, len(cases),
                                        previous_attempt=(result["attempted"] and session.cache.retrying(case)))
            tallies[result["status"]] += 1
            if "reason" in result:
                errors[result["reason"]] += 1

        def rejected(state, why, was_attempted=False):
            return {"status":state, "reason":why, "attempted":was_attempted}

        def collect(entry):
            nonlocal used, cleanup_warnings, ledger_broken
            case, ordinal, result, future, temp, packet = entry
            if future is None:
                journal(case, ordinal, result)
                return
            log.write(f"\n[variant {ordinal} {case['variant_id']}]\n".encode())
            private = published / case["variant_id"]
            leaf = temp / "result"
            committed = False
            retained = getattr(session,"store",None)
            try:
                evidence = future.result()
                if used + evidence["bytes"] > max_bytes:
                    result = rejected("NOT_RUN_BUDGET", "retained size cap after QA", True)
                else:
                    result = validate_outcome(case, dict(case, **evidence, status="PREVIEW",
                                              asset_path=f"PREVIEW/{case['variant_id']}/asset.blend",
                                              attempted=True))
                    files = {"asset.blend":"artifact_sha256", "receipt.json":"receipt_sha256", "rgb.json":"rgb_sha256"}
                    require(leaf.is_dir() and not leaf.is_symlink() and
                            {f.name for f in leaf.iterdir()} == set(files)
                            and all(final_digest(leaf/f) == result[k] for f,k in files.items())
                            and sum((leaf/f).stat().st_size for f in files) == result["bytes"],
                            "finished child proof changed before publication")
                    if retained is not None:
                        result.update(retained.keep(packet,case,result))
                    # The ordered row adds exact identity and ordinal itself.
                    result = {k: v for k,v in result.items() if k not in case}
            except Exception as exc:
                log.write((repr(exc)+"\n").encode("utf-8","replace"))
                if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)) and time.monotonic() >= deadline:
                    result = rejected("NOT_RUN_BUDGET", "wall-time cap during verification", True)
                else:
                    result = rejected("ERROR", failure("packet/Blender gate",exc), True)
            try:
                # Finish all fallible raw packet/diagnostic custody before
                # the candidate can become visible as a verified artifact.
                child_log = temp/"blender.log"
                if child_log.is_file():
                    with child_log.open("rb") as child:
                        shutil.copyfileobj(child,log)
                log.flush()
                require(packet.is_dir() and not packet.is_symlink(), "invalid owned packet for cleanup")
                shutil.rmtree(packet)
            except (OSError, ValueError) as exc:
                interrupted_packets.add(packet)
                result = rejected("ERROR", failure("private packet cleanup",exc), True)
            if result["status"] == "PREVIEW":
                try:
                    publish(leaf, private)
                    committed = True
                except (OSError, ValueError) as exc:
                    result = rejected("ERROR", failure("preview publication",exc), True)
            if not committed and retained is not None:
                retained.discard(case)
            try:
                journal(case, ordinal, result)
            except LedgerWriteError:
                # Publication and its row must not silently diverge. A
                # non-writable fundamental run ledger cannot be sealed.
                if committed:
                    publish(private, leaf)
                    if retained is not None:
                        retained.discard(case)
                raise
            finally:
                try:
                    shutil.rmtree(temp)
                except OSError:
                    # This stage is separate from the tracked artifact.
                    # A cleanup failure cannot retroactively mark a valid,
                    # committed preview as an ERROR with a hidden artifact.
                    cleanup_warnings += 1
            if committed:
                # Keep the byte cap on original output even if stored compactly.
                used += result["bytes"]
                if getattr(session,"compact_workers",False):
                    from game_direct_api.static_archive import compact_worker
                    row = dict(case, status="PREVIEW",sha256=result["artifact_sha256"],
                               asset_path="batch/"+result["asset_path"])
                    try:
                        # A torn archive still has a durable row referencing the
                        # original verified loose file. Never unpublish that row.
                        os.fsync(ledger.fileno())
                        compact_worker(batch=output.parent,row=row)
                    except (OSError,ValueError,subprocess.SubprocessError) as exc:
                        ledger_broken = True
                        raise LedgerWriteError("archive interrupted; journal preserved") from exc

        def run_cases(worker, audit, pool):
            nonlocal attempted
            first = worker.line(min(180, deadline-time.monotonic()))
            require(first.get("status") == "INDEX_READY" and first.get("build") == status["build"]
                    and first.get("verified_sources") == status["verified_sources"], "native index drift")
            audit.native_ready(first)
            stopped, pending = None, deque()
            try:
                for ordinal, case in enumerate(cases):
                    if len(pending) >= slots:
                        collect(pending.popleft())
                    # Existing workers finish before the live budget shrinks.
                    capacity = slots
                    if session and audit.native_pid and not stopped and attempted < max_jobs:
                        capacity = live_slots(slots)
                        while pending and len(pending) >= capacity:
                            collect(pending.popleft())
                            capacity = live_slots(slots)
                    def ready_row(state, why, was_attempted=False):
                        pending.append((case, ordinal, rejected(state, why, was_attempted), None, None, None))
                    left = shutil.disk_usage(output).free
                    budget = ("job cap" if attempted >= max_jobs else
                              "wall-time cap" if time.monotonic() >= deadline else
                              "disk reserve" if left < limits["disk_reserve_bytes"] else
                              "RAM reserve" if not capacity else
                              "retained size cap" if used >= max_bytes else None)
                    if stopped:
                        ready_row("ERROR", stopped)
                        continue
                    if budget:
                        ready_row("NOT_RUN_BUDGET", budget)
                        continue
                    attempted += 1
                    packet = packets / f"{worker.seq:06d}"
                    try:
                        _, reply = worker.job(case, min(120, deadline-time.monotonic()))
                        if reply["status"] == "HOLD":
                            require(not os.path.lexists(packet), "native HOLD left a packet")
                            ready_row("HOLD", reason(reply.get("reason")), True)
                            continue
                        require(packet.is_dir() and not packet.is_symlink(), "native packet directory")
                    except (OSError, ValueError, EOFError) as exc:
                        stopped = failure("native protocol", exc)
                        interrupted_packets.add(packet)
                        ready_row("ERROR", stopped, True)
                        continue
                    try:
                        if sum(p.stat().st_size for p in packet.iterdir()) > PACKET_BYTES:
                            shutil.rmtree(packet)
                            ready_row("HOLD", "packet byte budget", True)
                            continue
                        temp = Path(tempfile.mkdtemp(dir=output, prefix=f".verify-{ordinal:06d}-"))
                    except OSError as exc:
                        interrupted_packets.add(packet)
                        ready_row("ERROR", failure("staging",exc), True)
                        continue
                    kwargs = dict(cache=session.cache) if session else {}
                    future = pool.submit(isolated_build, blender, case, reply, packet, temp, deadline,
                                         audit.observer(ordinal), **kwargs)
                    pending.append((case, ordinal, None, future, temp, packet))
                    audit.pending(len(pending))
            finally:
                # Valid alpha/mesh/material/receipt work already in flight is
                # independent of a later bad native acknowledgement.
                while pending and not ledger_broken:
                    collect(pending.popleft())

        with (nullcontext(session.audit) if session else Audit(trace, limits)) as audit:
            try:
                with ThreadPoolExecutor(max_workers=slots, thread_name_prefix="gdatb-blender") as pool:
                    named = False
                    try:
                        context = closing(session.worker) if session else native(binary, source, packets, log)
                        with context as worker:
                            if not session:
                                audit.native_start(worker)
                            named = True
                            run_cases(worker, audit, pool)
                    finally:
                        if named:
                            audit.native_end()
            except (OSError, ValueError, EOFError) as exc:
                log.write((repr(exc)+"\n").encode("utf-8","replace"))
                ended = sum(tallies.values())
                for ordinal, case in enumerate(cases[ended:], start=ended):
                    journal(case, ordinal, rejected("ERROR",failure("native worker",exc)))
        parallel = dict(audit.summary(), private_cleanup_warnings=cleanup_warnings)
    # The native process has stopped; a dead pipe may have left just its
    # exact unresolved packet. Never delete any unexplained or linked path.
    for abandoned in interrupted_packets:
        require(abandoned.parent == packets and not abandoned.is_symlink(),
                "unexpected interrupted packet provenance")
        if abandoned.is_dir():
            shutil.rmtree(abandoned)
    require(not any(packets.iterdir()), "unexpected unpublished packet remains")
    require(sum(tallies.values()) == len(cases), "every unique candidate was classified")
    report = dict(schema="gdatb.static-auto.v1", build=status["build"],
                  verified_sources=status["verified_sources"], full_index_rows=status["instances"],
                  catalog_assets=status["assets"], catalog_types=assets,
                  metadata_candidate_placements=sum(c["instances"] for c in cases),
                  independent_static_variants=len(cases), attempted=attempted,
                  statuses=dict(tallies), reasons=dict(errors), author_scope="OBJECT_LOCAL_ONLY",
                  ready=0, native_action_verified=False, runtime_verified=False, retained_bytes=used,
                  limits=dict(max_mib=max_mib,max_jobs=max_jobs,max_seconds=max_seconds),
                  elapsed_seconds=round(time.monotonic()-started,3), parallel=parallel)
    with (output/"summary.json").open("xb") as f:
        f.write(encode(report))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--blender", type=Path, required=True)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--census", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--max-mib", type=int, default=250)
    p.add_argument("--max-jobs", type=int, default=100_000)
    p.add_argument("--max-seconds", type=int, default=1200)
    p.add_argument("--blender-workers", type=int, choices=(1,2,3,4), default=3,
                   help="maximum isolated Blender workers (default 3)")
    a = p.parse_args()
    require(min(a.max_mib, a.max_jobs, a.max_seconds) > 0, "positive caps required")
    a.binary = a.binary.resolve(strict=True)
    a.blender = a.blender.resolve(strict=True)
    print(encode(export_all(**vars(a))).decode(), end="")


if __name__ == "__main__":
    main()
