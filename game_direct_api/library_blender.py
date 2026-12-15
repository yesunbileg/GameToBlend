"""Bounded two-process Blender jobs. Verify relocated files, not in-memory objects."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from examples.worm_pilot.qa_privacy import matches, plaintext

from .dots import require
from .library_gate import ROOT, encode, file_hash, hex_id, records

CATEGORIES = (
    "Characters",
    "Animations",
    "Buildings",
    "Environment",
    "Vehicles",
    "Props",
    "Materials",
    "Maps",
    "Audio",
)
DRIVER = ROOT / "adapters" / "blender" / "library_asset.py"


def catalog(name):
    require(name in CATEGORIES, "unexpected library category")
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:gdatb:preview:1:" + name))


def write_catalog(root):
    entries = [f"{catalog(c)}:Preview/{c}:Preview-{c}" for c in CATEGORIES]
    with (root / "blender_assets.cats.txt").open("x", encoding="utf-8") as f:
        f.write("VERSION 1\n\n" + "\n".join(entries) + "\n")


def tag(row, category, proof):
    identity = hex_id(row["variant_id"])
    base = re.sub(r"[^\w .()-]", "_", row.get("name") or "Mesh", flags=re.UNICODE)
    # Blender ID names are limited in UTF-8 bytes on prior releases.
    label = base.encode()[:43].decode("utf-8", errors="ignore").strip(" .") or "Mesh"
    return dict(
        variant_id=identity,
        catalog=catalog(category),
        name=label + " · " + identity[:12],
        description="PREVIEW · local mesh + packed texture · not a full scene or animation",
        tags=[
            "PREVIEW",
            "Static",
            "Packed",
            category,
            proof["material"]["mapping"],
            "mesh-" + hex_id(row["mesh_id"])[:12],
        ],
    )


def _pass(executable, mode, requests, directory, logfile):
    if not requests:
        return []
    jobs, output = directory / "jobs.json", directory / "results.jsonl"
    with jobs.open("xb") as f:
        f.write(encode(requests))
    # Pass no project source, cache or user profile environment to the verifier.
    environment = {
        k: os.environ[k]
        for k in ("PATH", "LD_LIBRARY_PATH", "LANG", "LC_ALL", "SYSTEMROOT", "WINDIR")
        if k in os.environ
    }
    environment.update(
        HOME="/",
        XDG_CONFIG_HOME="/.config",
        XDG_DATA_HOME="/.local/share",
        XDG_CACHE_HOME=str(directory / "cache"),
        TMPDIR=str(directory),
        PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
    )
    try:
        with logfile.open("ab") as log:
            p = subprocess.run(
                [
                    executable,
                    "-b",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--threads",
                    "1",
                    "--python-exit-code",
                    "91",
                    "--python",
                    DRIVER,
                    "--",
                    mode,
                    jobs,
                    output,
                ],
                cwd=directory,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
                timeout=900,
            )
        require(p.returncode == 0, "Blender job failed")
        results = list(records(directory, output.name))
        require(
            [r["variant_id"] for r in results] == [j["variant_id"] for j in requests],
            "missing or reordered Blender proofs",
        )
        return results
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as e:
        return [dict(variant_id=q["variant_id"], error=mode + ": " + type(e).__name__) for q in requests]


def checked_assets(executable, requests, private):
    """Unit of work: one output per source variant, bounded fresh processes.

    The second process receives only independent copies, checks, tags and file
    hashes. Moving files + checking every external reference proves relocation,
    not OS-level source invisibility; leave the stronger READY check false.
    """
    log = private / "library-blender.log"
    for offset in range(0, len(requests), 8):
        group = requests[offset : offset + 8]
        with tempfile.TemporaryDirectory(dir=private) as tmp, tempfile.TemporaryDirectory() as copy:
            signing, audit = Path(tmp), Path(copy)
            jobs, targets, errors = [], {}, {}
            for request in group:
                key = hex_id(request["variant_id"])
                target = Path(request["target"])
                require(key not in targets and not os.path.lexists(target), "duplicate output")
                targets[key] = target
                jobs.append(dict(request, target=str(signing / (key + ".blend"))))
            marked = _pass(executable, "mark", jobs, signing, log)
            verify = []
            for job, result in zip(jobs, marked, strict=True):
                key = job["variant_id"]
                if "error" in result:
                    errors[key] = result
                    continue
                try:
                    file = Path(job["target"])
                    require(file_hash(file) == result["sha256"], "marked file changed")
                    require(not any(matches(plaintext(file)).values()), "private path in Blender file")
                    relocated = audit / (key + ".blend")
                    shutil.copyfile(file, relocated)
                    clean = {k: v for k, v in job.items() if k not in ("source", "target")}
                    verify.append(dict(clean, file=str(relocated), expected=result))
                except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as e:
                    errors[key] = dict(variant_id=key, error="relocation: " + type(e).__name__)
            verified = _pass(executable, "verify", verify, audit, log)
            checks = {row["variant_id"]: row for row in verified}
            for job, signed in zip(jobs, marked, strict=True):
                key = job["variant_id"]
                report = errors.get(key) or checks[key]
                if "error" not in report:
                    file, relocated = Path(job["target"]), audit / (key + ".blend")
                    require(
                        report["runtime_verified"] is False
                        and all(report[k] == signed[k] for k in signed)
                        and report["geometry_sha256"] == report["appended_geometry_sha256"]
                        and report["sha256"] == file_hash(file) == file_hash(relocated)
                        and report["name"] == job["name"]
                        and report["visible_preview_pixels"] > 0,
                        "mismatched relocated asset",
                    )
                    os.link(file, targets[key])
                    require(file_hash(targets[key]) == report["sha256"], "changed published asset")
                    report["checks"].update(
                        relocated=True,
                        private_paths_absent=True,
                        source_and_staging_hidden=False,
                        final_sha256=True,
                    )
                yield report


def verify_library(executable, root, references):
    """Portable second-machine verification; the game and worker cache are not inputs."""
    from .library_gate import confined, document

    count = 0
    for offset in range(0, len(references), 8):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            requests = []
            for relative, receipt in references[offset : offset + 8]:
                entry = document(root, receipt)
                proof = entry["inputs"]["static"]
                evidence = entry["inputs"]["browser"]
                row = entry["inputs"]["worker"]
                metadata = tag(row, "Props", proof)
                path = folder / (metadata["variant_id"] + ".blend")
                shutil.copyfile(confined(root, relative), path)
                require(
                    entry["sha256"] == evidence["sha256"] == file_hash(path)
                    and not any(matches(plaintext(path)).values()),
                    "copied artifact changed",
                )
                fields = ("sha256", "geometry_sha256", "icon_sha256", "visible_preview_pixels")
                requests.append(
                    dict(
                        **metadata,
                        file=str(path),
                        proof=proof,
                        expected={key: evidence[key] for key in fields},
                    )
                )
            proofs = _pass(executable, "verify", requests, folder, folder / "verify.log")
            for request, result in zip(requests, proofs, strict=True):
                require(
                    "error" not in result
                    and result.get("runtime_verified") is False
                    and result["sha256"] == request["expected"]["sha256"]
                    and result["geometry_sha256"] == result["appended_geometry_sha256"],
                    "copied Blender asset did not pass new-process verification",
                )
                count += 1
    return count
