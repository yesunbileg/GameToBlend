"""Read-only, case-local reuse. The cache is a hint, never a proof on its own."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import zlib

import qa_auto_ledger as qa
from game_direct_api.static_archive import materialized

MAX_ROWS = 120_000
MAX_LEDGER_BYTES = 256 << 20
POLICY = "object-local-material.2"


def cache_key(case, manifest_sha256, recipe):
    # Manifest includes the original owner/renderer, source object records,
    # packed bytes (selected encoding), and native shader/geometry payloads.
    fields = ("source_sha256", "owner_id", "renderer_id", "mesh_id",
              "dependency_sha256", "variant_id")
    payload = ["gdatb-resume-v1", recipe, manifest_sha256, *[case[k] for k in fields]]
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode()).hexdigest()


class Resume:
    """Index only complete, unique prior rows. Never append to or modify one.

    An unsealed ledger may have a valid prefix followed by an interrupted row.
    Preserve that prefix as hints; revalidate the case, source manifest, all
    artifacts, reopened Blender file, Append, swatches and privacy from scratch.
    """

    def __init__(self, directory, recipe, *, partial=None):
        self.partial = Resume(partial,recipe) if partial is not None else None
        self.recipe = recipe
        self.rows = {}
        self.path = Path(directory) if directory is not None else None
        if self.path is None:
            return
        try:
            ledger = qa.dirpath(self.path) / "outcome.jsonl"
            with qa.file(ledger, MAX_LEDGER_BYTES).open("rb") as f:
                for _ in range(MAX_ROWS):
                    raw = f.readline(qa.MAX_LINE + 1)
                    if not raw.endswith(b"\n") or len(raw) > qa.MAX_LINE:
                        break
                    try:
                        row = qa.js(raw)
                    except (ValueError, TypeError, RecursionError):
                        continue
                    key = row.get("variant_id")
                    if qa.h(key):
                        self.rows[key] = row if key not in self.rows else None
        except (OSError, ValueError):
            # Corrupt, missing, symlinked or oversized cache is never required.
            self.rows.clear()

    def retrying(self, case):
        if self.partial and self.partial.retrying(case):
            return True
        old = self.rows.get(case["variant_id"])
        # Unattempted capacity deferrals are a first attempt, not a retry.
        return bool(old and old.get("status") in ("HOLD", "ERROR", "NOT_RUN_BUDGET")
                    and old.get("attempted") is True
                    and all(old.get(k) == v for k, v in case.items() if k != "instances"))

    def restore(self, case, manifest_sha256, destination):
        recent = "miss"
        if self.partial:
            recent = self.partial.restore(case, manifest_sha256, destination)
            if recent == "hit":
                return recent
        result = self._restore(case, manifest_sha256, destination)
        return recent if result == "miss" else result

    def _restore(self, case, manifest_sha256, destination):
        variant = case["variant_id"]
        if variant not in self.rows:
            return "miss"
        old = self.rows[variant]
        if old is None:
            return "invalid"
        if old.get("status") != "PREVIEW":
            return "retry" if self.retrying(case) else "miss"
        expected = cache_key(case, manifest_sha256, self.recipe)
        if old.get("cache_key") != expected:
            return "miss"
        try:
            qa.need(old["native_manifest_sha256"] == manifest_sha256 and old["attempted"] is True
                    and all(old.get(k) == v for k, v in case.items() if k != "instances"),
                    "different source or variant")
            root = qa.dirpath(self.path)
            qa.need(all(old.get(k)==case.get(k) for k in ("typed_slots","cohort","source_scope",
                        "emission_texture_id","ao_texture_id","supplemental_tint")), "different recipe")
            qa.preview(root, old, dict(build=self.recipe["build"], game="wz2"), scan=True)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
                RecursionError, OverflowError, EOFError, subprocess.SubprocessError, zlib.error):
            return "invalid"
        # Never hard-link Blender files. A user editing either run must not
        # alter any other run, including one still undergoing independent QA.
        writing = False
        try:
            with materialized(root, variant, old["artifact_sha256"], case=old) as source:
                writing = True
                with source.open("rb") as src, destination.open("xb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
        except (OSError, ValueError):
            if writing:
                raise
            return "invalid"
        if qa.fh(destination, 64 << 20) != old["artifact_sha256"]:
            destination.unlink()
            return "invalid"
        return "hit"
