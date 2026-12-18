# Building and checking an offline DOTS V2 library

This is an integration checkpoint, not a release or a blanket claim of
coverage. The [six-lane acceptance plan](DOTS_TASKS_V2.md) and
[ordered job boundary](dots-v2.md) define the scope. The V1 command and
[guide](creator-library.md) remain available. The local HTTP API is not
required. The exporter does not start or attach to a game.

## Before exporting

* Use a Linux checkout, Python 3.11+, the locked Rust workspace, a system
  SQLite development library, Blender 5.3.1, `prlimit`, `zstd` and
  `bwrap` with permission to create private mount namespaces. Only run a
  trusted verifier and use authorized inputs. Do not enable Blender autoexec.
* Set `SOURCE_ROOT` to the directory **containing** `mognol/` from the
  [pinned source](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0).
  All 77 selected input digests must match. Set `LIBRARY` to a new path
  outside the checkout and source, with an existing parent on a local
  filesystem supporting hard links and atomic rename.
* Set `BLENDER` to the trusted executable. Set `GDATB_CODEC_PYTHON` to an
  absolute interpreter path for the independent rig oracle (UnityPy 1.25.4
  and Pillow 13 in the tested environment) and the
  [pinned Crunch helper](texture-v2.md). The helper checks the ABI and
  compiled decoder hash, not just its version. Alternatively provide the
  eight verified chains through `GDATB_TEXTURE_BLOCKS`. A degraded 661/13
  census is **not** accepted in complete mode.

```sh
export SOURCE_ROOT LIBRARY BLENDER GDATB_CODEC_PYTHON
cargo build --release --locked -p gda-cli
export GDATB_BINARY="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
python3 -B -m game_direct_api library \
  --source "$SOURCE_ROOT" --output "$LIBRARY" \
  --profile expanded --complete
```

The command discovers its own source-bound static jobs, character clips,
maps and isolated prefab roots. Supplying a hand-built `--rig-report` or
`--scene-report` in this mode is an error. No jobs are selected by filename.
`--profile all` retains the smaller V1 selection. Only the expanded complete
path adds reviewed typed single-slot cases, including AO and the explicitly
checked emission tint. Unproved multi-slot objects are not flattened.

If you do not need map assemblies, append `--skip-maps` to the complete
command. Static objects, textures, isolated prefabs, characters and supported
Actions still run, and the full source placement index remains available.
The summary records `maps_requested: false`; no map .blend is generated or
counted as converted. An existing map-bearing library is not replaced by
this narrower scope; choose a fresh destination for that case.

For a smoke test use a **different output path** and append
`--workers 1 --max-jobs 1` to the build command. This limits worker jobs,
not source discovery or all character, scene or prefab checks. The public
summary distinguishes `complete` (mode), `bounded` (a job cap was requested)
and `all_supported_attempted` (unbounded expanded scope, no failed/deferred
variant or map rows). None implies every source asset was delivered.

## What goes into the library

One verified asset per `.blend`. A partial map may contain multiple
instances, a character may have many local Actions. Files under `Preview/`
are deliberately partial. The only potential primary placement is a
full, isolated static WzDiffuse object under `Props/`. READY here refers to
the checked offline conversion, not game lighting, runtime scripts, LOD
switching, Animator transitions or other player behavior. Worker outputs
and unverified flags cannot grant READY.

* `Reports/summary.json`: count variants separately from scene placements,
  represented texture IDs separately from decoded images, and unique clip IDs
  separately from actor–clip assignments. A map omission and a static HOLD
  can refer to the same renderer; do not add them as independent failures.
* `Reports/batch.json`, `coverage.json`, `holds.json`, `color.json` and
  `Receipts/`: asset- and worker-level evidence. Source neutrality is not
  permission to tint. Missing dependencies, failed jobs and explicit budget
  deferrals are distinct dispositions.
* `Reports/texture-census.json`, `rig-census.json`, `scene-census.json`
  and `scene-placements.jsonl.gz`: source-level accounting, including
  non-exported candidates. The placement ledger is gzip-compressed JSON
  Lines. Its role and phase differ from the static worker census.
* `library.db` and `library.index.json`: portable, sealed lookups and
  inventory. Look up artifacts by title, tag or fragment of a direct source
  ID. The `source_links` view joins artifact IDs to roles and source IDs.
  Refer to `prefab_roots` for the individual null-material HOLD cases.
  V2 retains `asset` IDs and exact ordered dependency tables instead of
  deriving links from similar names.

## Verify and use

```sh
python3 -B -m game_direct_api library-check "$LIBRARY" --blender "$BLENDER"
python3 -B -m game_direct_api library-search "$LIBRARY" Packed --limit 10
```

Complete publication already includes a separate-file relocation and an
isolated Blender pass. It verifies denied reads of actual source, review,
private batch and staging files in the child mount namespace. It reopens,
Appends into a fresh project, edits a local copy, saves and reopens it.
Inspection of a moved library does not require the original game. A
subsequent standalone `library-check --blender` on a portable copy is a
recheck, not new proof of source denial. On the **creating host** with the
original source, review cache and private run still present, export
`GDATB_ISOLATED_AUDIT=1` to repeat the live denials.

In Blender, add the exported directory as an Asset Library and use its
catalogs. Choose Append rather than Link to edit a local copy. Put edits
outside the sealed library: resume refuses edited, missing or extra files.

## Space, interruption and recovery

Worker count is a ceiling, not a promise of concurrent execution. A new run
checks the destination against the existing one-worker disk floor (640 MiB)
before hashing or indexing source files. This is a lower bound, not a space
estimate for a complete library. Memory and disk limits can reduce admission
later. Reserve space for the delivery, private evidence, SQLite, temporary
verification copies and Blender processes. The hidden sibling
`.<name>.gdatb-cache` is private; do not ship it.

* `GDATB_COMPACT_PRIVATE=1` opts into bounded, lossless zstd dictionary
  storage of new private worker blends. Each reconstructed copy must match
  the original SHA-256 before use. Only newly generated private files are
  eligible for retirement, not source or a prior published library.
* `GDATB_REVIEW_CACHE` may name a separate, existing, owner-only (0700)
  directory outside source, checkout and output. Keep this location for
  later creating-host checks. Neither option is required by the reader.
* Retry the same build with `--resume` after an interruption. A cache hit
  is only a hint: current source, toolchain, Blender and receipts must
  revalidate. Unverified partial entries are rebuilt. Atomic replacement
  requires system support; use a new destination rather than overwriting
  an edited output.
* A hard failure in complete mode prevents publication. Inspect the
  private run's `phases.jsonl`, `worker.log` and Blender diagnostics.
  Phase events distinguish `started`, `completed` and `failed`; a start
  without a matching terminal event does not prove completion. A
  `complete` entry in `batch/progress.json` refers only to the static
  worker, not the finished library. Check the command's exit and audit
  the published library before reporting success. The validated prior
  library remains authoritative. Never rename partial staging output to
  bypass a check.

Inventory and hashes detect changes; they are not a signature from an
external trust authority. Deliver the library, not raw game inputs, a worker
cache, an unfinished stage or a claim based on a successful command alone.
