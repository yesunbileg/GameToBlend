# GDATB Creator Library · v1

For the separate V2 integration command and stricter checks see
[Building and checking an offline DOTS V2 library](complete-library.md).

Энэ нь **эхээс нь тулгасан, засварлаж болох урьдчилсан сан**. Бүх объектыг
сэргээсэн, тоглоомын бодит харагдацтай ижил эсвэл READY болсон гэсэн үг биш.
Объектын хувилбар, байрлал, эхийн материал ба файлын тоог хооронд нь бүү нэм.

## Build from the checkout

Use Linux, Python 3.11+, Rust with the locked crates, Blender 5.3.1 and
`/usr/bin/zstd` for offline inspection of compressed Blender files. The runner
uses the checked-out adapters, baseline and worker scripts, not a standalone
Python wheel. An authorized copy of the pinned inputs is required. Do not run
unknown binaries or import untrusted preview reports.

```bash
cargo build --release --locked -p gda-cli
# SOURCE_ROOT is the parent of mognol/; LIBRARY is a new sibling on a filesystem
# supporting hard links and atomic rename. Its parent directory must exist.
python3 -B -m game_direct_api library --source "$SOURCE_ROOT" --output "$LIBRARY"
python3 -B -m game_direct_api library-check "$LIBRARY" --blender "$BLENDER"
python3 -B -m game_direct_api library-search "$LIBRARY" Packed --limit 10
```

The command checks the selected 77 paths against `docs/baseline.json` before
and after each run. It refuses source/output nesting, symlinks and changes to
the previous library. It never writes to the source. The Rust worker opens
one offline index, streams census pages over stdio, then supplies static
packets to the Blender pool. The local HTTP API is not required or changed.
Executable discovery: explicit `--binary`/`--blender`, then `GDATB_BINARY`/
`BLENDER`, then Cargo target release/debug for the native binary, then PATH.
A Python console-script shim is not the Rust executable. For a smoke test:

```bash
python3 -B -m game_direct_api library --source "$SOURCE_ROOT" --output "$SMOKE" \
  --binary target/release/game-direct-api --blender "$BLENDER" --workers 1 --max-jobs 1
python3 -B -m game_direct_api library --source "$SOURCE_ROOT" --output "$SMOKE" \
  --binary target/release/game-direct-api --blender "$BLENDER" --workers 3 --resume
```

- `--workers` requests 1–4 Blender workers (default 3; admission depends on
  memory, disk and CPU). A cap is not evidence all workers ran.
- `--profile all` (default) means both **reviewed cohorts**, not all scene
  renderers: WzDiffuse everywhere plus the matched TrainStation two-map
  forward route. `diffuse` and `trainstation` select individual cohorts.
  `expanded` attempts the same reviewed dual-map recipe on all scenes;
  budget limits still apply. Nothing is joined by name.
- `--max-jobs N` bounds the selected workload, not the census. Other jobs
  retain `NOT_RUN_BUDGET`; filtered placements retain their exact hold reason.
- Optional repeatable `--scene-report path/to/report.json` and
  `--rig-report path/to/rig-receipts.json` add local verified map projections
  and actor takes from the matching adapters. Keep each report with its
  referenced files and include the same reports again on resume. The library
  verifies their source keys, hashes, tags, dependencies and relocated
  Collection Append. The previous `rig-local-1` reports are intentionally
  rejected, even when pose checks passed: those files could omit the
  authored standalone tint and only cull faces in the viewport. Regenerate
  with `rig-local-2`. Each surface needs matching reopen and Append evidence
  for the renderer, mesh, material, triangle count, authored tint and
  packed base pixels. The independent checker verifies Blender links through
  the tint, shader and transparent backface branch as well as re-decoding
  the packed base image. This does not prove the full in-game lighting pass.
  The library does not manufacture missing animation or placement.
- Exit 0 means the ledger and publication completed without technical asset
  failures; check the counts for HOLD and budget deferrals. Exit 2 means a
  command error or a published report with explicit FAILED variants. The
  library never treats a partial success as READY.

## Find and reuse

In Blender, add the **published folder**, not the private cache, under
Preferences → File Paths → Asset Libraries. In Asset Browser select that
library and the Preview catalog. Choose **Append** for an editable local
copy. A static asset is one object in local coordinates; a map or character
preview is a Collection. Use Material Preview for node-based materials.
Object thumbnails are compact source-mesh projections with nearest texel
sampling, not final shaders or a color QA result. Collections have their
own adapter metadata. Empty category roots deliberately contain no READY files.

- `blender_assets.cats.txt`: deterministic catalog UUIDs. Tags and search
  describe a verified output, not identity by name.
- `library.db`: SQLite schema version 1. Assets and source hashes, scene
  census, renderer placements and aliases, variants, ordered dependencies,
  tags, optional collections and their dependency sets. Use the searchable
  and placement_status views for the object-local route.
- `Reports/summary.json`: scope, tools, aliases, statuses and files.
  `coverage.json` counts each distinct input once per type as a component;
  references to shader bytes are not complete shader conversion.
  `color.json` includes per-variant neutral-only IDs and counts for the
  object-local route: a packed texture need not sample chromatic pixels.
  `holds.json` groups failures by reason and scope; groups may overlap.
  `Reports/Receipts/` binds each final hash to its worker, color and
  independent Blender evidence or optional source report.
- `library.index.json` covers all other paths and hashes. A checksum detects
  accidental edits; it is not an authenticated signature. `library-check`
  rechecks the seal, database, counts and receipts without game files.
  Supplying `--blender` repeats relocated scripts-off reopen and fresh Append.

## Recovery and limits

The private sibling `.NAME.gdatb-cache/` holds UUID run folders with logs,
worker evidence and resume data. Keep it private, separate from delivery.
`--resume` validates the old seal and its saved digest, stages a new copy
and rejects dropped files. Linux atomic exchange keeps the prior version
in the **new run folder** as `previous-library/`. No overwrite fallback:
if atomic exchange is unavailable, choose a fresh output. A failed new run
leaves the old version and any user edits untouched; a partial private run is
not a published cache. Plan disk space for both runs and temporary copies.
Do not edit the managed library in place; append to a working file instead.

This build has no complete, independently approved READY recipe. Every exported
recipe is deliberately scoped PREVIEW. Verification uses a separate scripts-off
process at a different path with a clean environment, packed payloads and
no unapproved external references. It **does not** claim OS-level denial of
source/staging access. Hashing, native source checks and RGB witnesses do not
prove runtime overrides, complete hierarchy, animator transitions, exhaustive
shader parity or in-game equivalence. Runtime verification remains false.
Do not publish to a READY directory or merge for production based on this
preview run alone. Promote a new rule only with source-equivalence fixtures,
negative tests and an independent domain validator; manual/AI suggestions
cannot override the gate.

## Repeatable end-to-end measurement

The runner below measures a fresh private working copy followed by ten
same-scope resumes. It rechecks the full catalog and uses the same source,
binary, profile, Blender build and selected jobs every time. It also runs
a second independent Blender audit **inside** each trial. The default
one-job measurement is not a full-batch throughput claim. Raise the budget
only with enough room for consecutive versions, inputs and staged work.

~~~bash
python3 -B -m examples.creator_library.benchmark --source "$SOURCE_ROOT" \
  --binary target/release/game-direct-api --blender "$BLENDER" \
  --scratch "$PRIVATE_SCRATCH" --workers 1 --jobs 1
~~~

The scratch directory must already exist outside the source and checkout.
Measurements include the cold trial, warm median and nearest-rank p95,
time through the first independently checked browser asset, sampled worker
peak RSS and emitted bytes. The RSS is the worker's sampled maximum, not
an exact process-tree peak for the entire controller. A changed worker
count, missing resume hit, failed verifier or scope change aborts summary
rather than being averaged into a favorable result.
