# Full inventory → bounded, one-writer scoped Blender export

Use the already authorized, locally pinned Source folder, the checked native
Rust binary and Blender 5.3. No stock player or Unity Editor is needed. The
inventory includes all indexed placement owners and separate catalog assets;
only proven single-slot WzDiffuse and reviewed WzCoreWar+emission
object-local variants are routed to the Blender worker. A successful PREVIEW retains source geometry, UV0,
verified packed Base Color and editable Blender data. Nothing here marks an
asset as fully READY or reconstructs runtime, whole maps, rigs or Actions.

## One command (DOTS, no HTTP)

From the repository root, use a new private output directory outside the
source and any older runs. Each directory must have its parent already in
place. The Rust binary must support the [stdio census](../../docs/static-worker.md).
The default profile covers WzDiffuse across all scenes and the reviewed
dual-texture cohort in TrainStation. `--profile expanded` additionally tries
that dual profile across all scenes; `--profile diffuse` and
`--profile trainstation` narrow the trial. The entire owner and catalog
inventories are still classified in every case. Other shader and multi-slot
profiles stay on HOLD. All files are private working evidence, not release media.

```bash
python3 -B examples/auto_export/export_batch.py --binary "$GDATB" --blender "$BLENDER" \
  --source "$SOURCE_ROOT" --output "$RUN" --blender-workers 3
python3 -B examples/auto_export/export_batch.py --verify "$RUN"

# New run only. The old root and its files remain read-only.
python3 -B examples/auto_export/export_batch.py --binary "$GDATB" --blender "$BLENDER" \
  --source "$SOURCE_ROOT" --output "$NEW_RUN" --resume "$RUN"
```

- `--max-jobs`, `--max-mib` (retained preview bytes), and `--max-seconds`
  (execution, not final independent readback) are positive admission limits.
  Budgeted-out jobs and failing, unsupported, and accepted jobs are distinct.
  `progress.json` is advisory: phase, speed, first verified file, ETA, counts,
  cache hits and retries. ETA uses observed job throughput after indexing.
- `census/` retains every original owner and catalog record, including signed
  decimal PathID and content hashes. Deduplication is by build and ordered slot,
  mesh, material, shader, Base Color and optional emission dependencies with
  source/record hashes. `placements.jsonl` preserves each candidate's source
  transform chain and representative reference; the .blend itself is object-local.
- `jobs.jsonl`, `records.jsonl` and `receipts.jsonl` use DOTS v1 in the same
  ordinal order. `batch/outcome.jsonl` and `batch/PREVIEW/<variant>/` retain
  the complete local proof, including textures packed in the only .blend.
  A valid root `summary.json` comes last. A successful `--verify` certifies
  evidence integrity, **not** that every job succeeded. Inspect `statuses`,
  `metadata_holds`, `files_verified` and per-job reasons. Missing summary,
  changed artifact, wrong identity/recipe or extra stream row fails verification.
- Resume may use an incomplete ledger only as a read-only hint. A torn final
  row cannot be a hit. Each unique candidate must match the current source,
  build, owner/renderer, native manifest, dependency key, recipe, executable
  and recipe digests, Blender version and PNG encoding. The digest covers the
  flat Blender adapter and exporter Python modules (including newly added
  shader helpers), privacy checker, DOTS contract and executable bytes. A
  changed toolchain invalidates old entries and blocks mid-run sealing.
  Individual manifest/dependency misses rebuild only affected variants in
  the same pinned build; a different game build is not a supported resume.
  A hit copies the
  saved file to a new inode and still requires separate Blender scripts-off
  reopen, fresh Append, independent RGB/emission swatches and byte scan.
  A changed or corrupt input cannot authorize other files or replace user edits.
- A retry means an attempted job had previously failed, been held or run up
  against a budget, or that a corrupt cache file had to be rebuilt. An
  unstarted, budget-deferred job is a first attempt when resumed. A retry
  is counted even when it fails again; it is not a cache hit.
- Optional bounded performance panel, run separately from the full pipeline:

```bash
python3 -B examples/auto_export/benchmark_batch.py --binary "$GDATB" --blender "$BLENDER" \
  --source "$SOURCE_ROOT" --run "$RUN" --output "$FRESH_BENCH_DIR"
```

  The panel freezes two confirmed packets per profile from the same source,
  then times 1, 3 and 4 isolated workers for one application-cache cold and ten
  warm trials each. Full packet verification, cache read, Blender verification,
  Append and RGB checks, and byte scans are timed. Native indexing and census
  are separate, not charged per packet. The JSON includes raw trial data,
  nearest-rank p95, medians, output bytes and sampled RSS. The benchmark fails
  closed on unequal semantic proofs, warm misses or missing concurrency.
  Native indexing must exit successfully first. With no resident index
  the isolated panel reserves 1 GiB for the host rather than the combined
  2 GiB host/index allowance in production. Both paths still reserve 768 MiB
  per Blender slot. The panel reserves all four slots (4 GiB free RAM and
  1 GiB free disk) even for the serial run, applies a common stricter 3 GiB
  sampled aggregate RSS cap and rotates trial order. Thread, child, sampling
  and watchdog limits stay in force. A partial panel is not a speed comparison.
  [Measured evidence and limitations](MEASUREMENTS.md).

## Legacy WzDiffuse-only replay

1. Start the GDATB backend for the pinned source with a local ephemeral port.
2. Run the census against that one loopback session, then stop it. This records
   every row with provenance, a reason for each exclusion, and a sealed digest.
3. Run the producer in a fresh output directory. One resident native worker
   opens the verified source once. A bounded pool (3 Blender workers by
   default, between 1 and 4 configurable) processes isolated Blender work
   directories. The main coordinator publishes verified outputs and writes
   the deterministic ordinal ledger in order, never in child-finish order.
4. Verify the readback ledger. Keep only files named in verified PREVIEW
   outcomes, never private logs or source payload files.

    "$GDATB" backend "$SOURCE" 0
    python3 -B adapters/blender/batch_census.py "$PORT" "$EXISTING_EMPTY_CENSUS"
    python3 -B examples/auto_export/auto_export.py --binary "$GDATB" --blender "$BLENDER" \
      --source "$SOURCE" --census "$EXISTING_EMPTY_CENSUS" --output "$NEW_RUN" \
      --blender-workers 3
    python3 -B examples/auto_export/qa_auto_ledger.py "$EXISTING_EMPTY_CENSUS" "$NEW_RUN" --entire-wz2

Use the printed port and stop that backend before starting the native worker
to avoid two full indexes in memory. Use fresh private staging outside
Source, never overwrite artifacts. Linux procfs, prlimit, zstd and Python
3.11+ are required. Blender runs with one configured render thread per child,
a 4 GiB hard virtual address space limit and a 64 MiB hard per-file limit.
CPU affinity, available memory and free disk can reduce or refuse admission.
A sampled RSS watchdog is not a hard physical-memory or system-wide ceiling.
Observe the actual effective count and live children, not just requested
slots. Native generation and the verified artifact publication both stay
ordered and single-owner. Use the native tool and Blender
executables from your trusted, authorized local environment.

Statuses are PREVIEW, HOLD, ERROR or NOT_RUN_BUDGET. Deduplication uses
exact Mesh, Material and Texture IDs from the same build and the earliest
scene/position witness. Each equivalent source placement aliases its
original logical object-local variant, not a reconstructed Transform,
hierarchy or world scene. Capacity deferrals are counted explicitly. A
failed, hung or malformed Blender child only affects that variant. A loss
of the sole pinned index prevents further native work, but independent
in-flight candidates with valid acknowledgements can still finish. Never
publish an unacknowledged packet. A short/failed outcome ledger write
poisons the entire run: do not append later rows or seal a summary. Do not
reuse incomplete runs as a publication input.

Compare runs with the same sealed inputs using:

    python3 -B examples/auto_export/verify_parallel.py "$EXISTING_EMPTY_CENSUS" \
      "$SERIAL_RUN" "$THREE_WORKER_RUN" "$FOUR_WORKER_RUN"

Same-scope source receipts and material generation must match. Blender's
saved binary bytes do not have to match. The local concurrency trace records
real subprocess start, wait and resource limits, not queued-work estimates.
No run trace, output or raw Source payload enters a code-only patch.

The CPU color check validates the packed Blender material's approved
base-color recipe against source-decoded texels at each retained face's UV
centroid under the same bounded diagnostic sampling policy. It is not a
claim about Unity GPU sampling, mips, all shader passes, lighting or runtime.
The exact scoped map and authored Action pilots have independently pinned
inputs; see ../preview_routes for PLAN_ONLY admission, outside this batch.
