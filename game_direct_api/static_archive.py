"""Optional, private, byte-exact compaction of already verified raw worker files.

Only the owner of the current run may elect to retire a loose file after
archive() succeeds. Restoring a cache hint never writes to that run. Neither
the public library nor any receipt depends on a cache path.
"""
from contextlib import contextmanager
import os
import shutil
from pathlib import Path
import stat
import subprocess
import tempfile

from . import library_gate as gate
from .dots import require
from .dots_v2 import digest

MAX_RAW = 64 << 20
MAX_ENCODED = 65 << 20
MAX_DICT = 8 << 20
MAX_DICTIONARIES = 8
DISK_FLOOR = 512 << 20


def _budget(path, overhead):
    if shutil.disk_usage(path).free < DISK_FLOOR + overhead:
        raise OSError(28, "insufficient worker archive space")


def _unpublished(batch):
    require(not os.path.lexists(batch.parent/"sealed.sha256"),
            "never write inside a previously published library run")



def _directory(path):
    require(path.is_dir() and not path.is_symlink() and path.absolute() == path.resolve(strict=True),
            "not a regular private directory")
    return path


def _regular(path, limit):
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ValueError("missing archive member") from exc
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and 0 < st.st_size <= limit,
            "invalid or linked archive member")
    return path


def _group(case):
    if not case or case.get("typed_slots") is not True:
        return "primary"
    family = ("ao" if "ao_texture_id" in case else
              "tint" if case.get("supplemental_tint") is True else "nofog")
    roles = ["texture_id", "emission_texture_id"]
    if family == "ao":
        roles.append("ao_texture_id")
    return digest(["gdatb.worker-dictionary.v1", family,
                   [gate.hex_id(case.get(key)) for key in roles]])


def _codec(source, dest, dictionary, *, decode):
    """Bound time, memory, and output. No paths, flags, threads or commands from hints."""
    limit = MAX_RAW if decode else MAX_ENCODED
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW), "rb") as src, \
         os.fdopen(os.open(dictionary, os.O_RDONLY | os.O_NOFOLLOW), "rb") as ref, \
         dest.open("xb") as out:
        cmd = ["/usr/bin/prlimit", "--as=268435456:268435456", f"--fsize={limit}:{limit}",
               "--cpu=10:10", "--", "/usr/bin/zstd", "--single-thread", "-q", "-c",
               "-D", f"/proc/self/fd/{ref.fileno()}", *(["-d", "-M64MB"] if decode else ["-3"])]
        try:
            subprocess.run(cmd, stdin=src, stdout=out, stderr=subprocess.DEVNULL, env={"LC_ALL":"C"},
                           pass_fds=(ref.fileno(),), check=True, timeout=20)
        except subprocess.SubprocessError as exc:
            raise ValueError("archive codec failed") from exc
        out.flush()
        os.fsync(out.fileno())
    _regular(dest, limit)


def _publish(temp, dest):
    temp.chmod(0o400)
    with temp.open("rb") as stream:
        os.fsync(stream.fileno())
    os.link(temp, dest, follow_symlinks=False)
    temp.unlink()
    fd = os.open(dest.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _raw(batch, row):
    vid = gate.hex_id(row.get("variant_id"))
    expected = f"batch/PREVIEW/{vid}/asset.blend"
    require(row.get("status") == "PREVIEW" and row.get("asset_path") == expected,
            "cannot archive non-preview or foreign path")
    raw = _regular(gate.confined(batch, expected), MAX_RAW)
    require(gate.file_hash(raw) == gate.hex_id(row.get("sha256")), "changed worker raw")
    return raw


def _dictionary(store, group):
    return store / ("dictionary.bin" if group == "primary" else f"dictionary-{group}.bin")


def _initialize(batch, store, row, directory, *, rolling):
    group = _group(row)
    dictionary = _dictionary(store, group)
    if not os.path.lexists(dictionary):
        require(sum(1 for _ in store.glob("dictionary*.bin")) < MAX_DICTIONARIES,
                "too many detached dictionaries")
        candidate = row
        if group == "primary" and not rolling:
            first = None
            for other in gate.records(batch, "records.jsonl"):
                if other.get("status") == "PREVIEW" and _group(other) == group:
                    first = first or other
                    if other.get("emission_texture_id"):
                        first = other
                        break
            candidate = first or candidate
        source = _raw(batch, candidate)
        temp = directory / "reference"
        with source.open("rb") as src, temp.open("xb") as out:
            out.write(src.read(MAX_DICT))
        require(gate.file_hash(source) == candidate["sha256"], "source changed during copy")
        _publish(temp, dictionary)
    return _regular(dictionary, MAX_DICT)


def _record(store, variant, sha, case):
    group = _group(case)
    dictionary = _regular(_dictionary(store, group), MAX_DICT)
    encoded = _regular(store/(variant + ".zst"), MAX_ENCODED)
    return dict(schema="gdatb.worker-archive.v1", variant_id=variant, sha256=sha, group=group,
                dictionary_sha256=gate.file_hash(dictionary), encoded_sha256=gate.file_hash(encoded),
                encoded_bytes=encoded.stat().st_size)


def _decode(store, record, case, target):
    vid, sha = record["variant_id"], record["sha256"]
    _codec(store/(vid + ".zst"), target, _dictionary(store, _group(case)), decode=True)
    require(gate.file_hash(target) == sha and _record(store, vid, sha, case) == record,
            "archive reconstruction mismatch")


def archive(*, batch: Path, row: dict) -> dict:
    """No deletion. Return the proof only after independent bounded decode and full SHA verification."""
    return _archive(batch,row,rolling=False)


def _archive(batch,row,*,rolling):
    batch = _directory(Path(batch))
    _unpublished(batch)
    raw = _raw(batch,row)
    vid, sha = row["variant_id"], row["sha256"]
    store = batch / "static-archive"
    if not os.path.lexists(store):
        store.mkdir(mode=0o700)
    _directory(store)
    require(store.stat().st_uid == os.getuid() and not store.stat().st_mode & 0o077, "shared archive")
    encoded, receipt = store/(vid + ".zst"), store/(vid + ".json")
    extra = 0 if os.path.lexists(encoded) and os.path.lexists(receipt) else MAX_DICT + MAX_ENCODED
    _budget(batch,MAX_RAW+extra)
    with tempfile.TemporaryDirectory(dir=store) as scratch:
        scratch = Path(scratch)
        dictionary = _initialize(batch, store, row, scratch,rolling=rolling)
        if not os.path.lexists(encoded):
            require(not os.path.lexists(receipt), "missing archived payload")
            _codec(raw, scratch/"payload", dictionary, decode=False)
            _publish(scratch/"payload", encoded)
        proof = _record(store, vid, sha, row)
        _decode(store, proof, row, scratch/"roundtrip")
        if not os.path.lexists(receipt):
            (scratch/"proof").write_bytes(gate.encode(proof))
            _publish(scratch/"proof", receipt)
        require(_regular(receipt, 2048).read_bytes() == gate.encode(proof)
                and gate.file_hash(raw) == sha, "wrong archive metadata or changing raw")
        return proof


@contextmanager
def materialized(worker, variant_id, sha256, *, case=None):
    """A valid raw always takes precedence. An invalid raw must never be masked."""
    worker = _directory(Path(worker))
    variant = gate.hex_id(variant_id)
    sha = gate.hex_id(sha256)
    leaf = _directory(worker/"PREVIEW"/variant)
    raw = leaf/"asset.blend"
    if os.path.lexists(raw):
        require(gate.file_hash(_regular(raw, MAX_RAW)) == sha, "wrong raw SHA")
        yield raw
        return
    require(worker.name == "batch", "no matching worker raw")
    store = _directory(worker.parent/"static-archive")
    proof = _record(store, variant, sha, case)
    receipt = _regular(store/(variant + ".json"), 2048)
    require(receipt.read_bytes() == gate.encode(proof), "wrong archive metadata")
    with tempfile.TemporaryDirectory(prefix="gdatb-restore-") as tmp:
        target = Path(tmp) / "asset.blend"
        _budget(Path(tmp), MAX_RAW)
        _decode(store, proof, case, target)
        yield target


def compact_worker(*,batch: Path,row: dict) -> dict:
    """Called only on the current job after fsync of its verified outcome.

    Until the first group member exists no better reference can be selected;
    unlike archive() this never assumes a final record stream. Each group has
    an independent detached reference. No archived asset can rely on a link
    to a loose file or to any previous publication.
    """
    batch = _directory(Path(batch))
    _unpublished(batch)
    require(not any(os.path.lexists(batch/n) for n in ("records.jsonl","summary.json")),
            "not an in-progress worker run")
    proof = _archive(batch,row,rolling=True)
    raw = _raw(batch,row)
    require(gate.file_hash(raw) == proof["sha256"] and proof["variant_id"] == row["variant_id"],
            "worker changed during archival")
    raw.unlink()
    return proof


@contextmanager
def present(*,batch: Path,row: dict):
    """Expose a bounded loose input while marking a NEW, unpublished run.

    Never changes existing raw inputs. Existing archived cache hints must use
    materialized() instead, which decodes outside their previous run.
    """
    batch = _directory(Path(batch))
    vid = gate.hex_id(row["variant_id"])
    expected = f"batch/PREVIEW/{vid}/asset.blend"
    require(row.get("status") == "PREVIEW" and row.get("asset_path") == expected,
            "wrong worker preview")
    raw = batch/expected
    leaf = _directory(raw.parent)
    if os.path.lexists(raw):
        yield _raw(batch,row)
        return
    _unpublished(batch)
    store = _directory(batch/"static-archive")
    proof = _record(store,vid,gate.hex_id(row["sha256"]),row)
    receipt = _regular(store/(vid+".json"),2048)
    require(receipt.read_bytes() == gate.encode(proof),"wrong archive metadata")
    _budget(leaf,MAX_RAW)
    with tempfile.TemporaryDirectory(dir=leaf) as tmp:
        fresh = Path(tmp)/"asset.blend"
        _decode(store,proof,row,fresh)
        _publish(fresh,raw)
    own = raw.lstat()
    try:
        yield _raw(batch,row)
    finally:
        # The integration owner may already have verified and retired it.
        # Never delete a replacement, edited file, symlink or foreign inode.
        if os.path.lexists(raw):
            _unpublished(batch)
            current = _raw(batch,row).lstat()
            require(os.path.samestat(current,own),"restored raw was replaced")
            raw.unlink()
