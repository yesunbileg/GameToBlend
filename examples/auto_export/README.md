# Full inventory → bounded, one-writer scoped Blender export

Use the already authorized, locally pinned Source folder, the checked native
Rust binary and Blender 5.3. No stock player or Unity Editor is needed. The
inventory includes all indexed placement owners and separate catalog assets;
only exact reviewed one-texture WzDiffuse object-local variants are routed to
the Blender worker. A successful PREVIEW retains source geometry, UV0,
verified packed Base Color and editable Blender data. Nothing here marks an
asset as fully READY or reconstructs runtime, whole maps, rigs or Actions.

## Replay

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
