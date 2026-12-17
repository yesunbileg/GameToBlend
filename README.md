# Game Direct API Engine

Local-first, evidence-based discovery and extraction for authorized game assets.
This repository is independent of GameToBlend. It does not modify game inputs,
inject into running games, or bypass access controls.

## Offline Creator Library

From a source checkout, build the Rust CLI, set `SOURCE_ROOT` to the parent
of `mognol/`, and choose a **new**, separate output location. No game process,
Unity Editor, network, display or screenshots are required for the export.

```sh
cargo build --release --locked -p gda-cli
python3 -B -m game_direct_api library --source "$SOURCE_ROOT" --output "$LIBRARY"
```

Read the [Creator Library guide](docs/creator-library.md) for the exact
supported cohorts, Asset Browser setup, cache recovery and proof limits.
The default V1 recipes produce **PREVIEW**, not finished READY assets.
For the separate V2 checkpoint, see [complete export and isolated
verification](docs/complete-library.md). Use `--profile expanded --complete`
for the expanded, source-checked route; partial outputs remain PREVIEW.
See the [integrated verification report](docs/dots-integration.md) for
measured coverage, performance, optional map and rig inputs, and limitations.

## One object in Blender

For an authorized copy of the pinned build, start with the
[static Blender preview guide](docs/static-and-runtime.md). It selects an
exact renderer, packs its texture and checks the saved object in a fresh
Blender process. No live player is needed for this limited path. The guide
also documents optional provider-log replay, declared state simulation and
material comparison; these do not establish live gameplay.

## Direct backend

From this checkout, point the native CLI at the folder containing `mognol/`.
It reads the local Walking Zombie 2 build pinned in `docs/baseline.json`.

```sh
cargo run --release --locked -p gda-cli -- backend /path/to/Source 8765
```

The server verifies the 77 required input files and indexes them in memory.
It needs about 3 GiB of RAM on this build. It starts no game, editor, display
or remote connection. Leave off the port for a free local port. The first
stdout line contains the API URL, build digest and counts. Stop with Ctrl+C.
Use a trusted local machine. The service accepts native clients on loopback,
rejects browser origins and has no user authentication.

```sh
curl 'http://127.0.0.1:8765/v1/instances?limit=1'
curl 'http://127.0.0.1:8765/v1/assets?q=SM_Env_Plant_Corn_01&type=prefab'
```

| Request | Result |
| --- | --- |
| `GET /v1/status` | Input counts, build ID and whether an event provider is active |
| `GET /v1/scenes` | All serialized levels and scene bundles |
| `GET /v1/instances` | Renderer owners across all scenes with transform chains, active flags, mesh, material slots and texture links. Optional `scene`, `offset` and `limit` (1–32) |
| `GET /v1/assets` | Search names and authored paths with `q`, `type`, `offset` and `limit` (1–200) |
| `GET /v1/assets/{id}` | Typed selection for an asset or instance. Check `unresolved`, `unexpanded_classes` and `truncated` |
| `GET /v1/assets/{id}/raw` | Original serialized bytes, or exact bank / WEM bytes for audio |
| `GET /v1/assets/{id}/payload` | Vertex data or original texture payload, including external streams. Missing or empty data returns 422 |

Store the opaque `id` from a root or linked asset for re-use across runs.
It covers build, source digest, member, signed object ID and any Wwise media ID.
The content hash for each download is in `X-Content-SHA256`. JSON path IDs
in selections are decimal strings. The graph describes serialized references.
Shader and cubemap references have raw bytes and retain their entry in
`unexpanded_classes`. No shader or cubemap decoding is implied.
An active object can still be culled, changed by scripts or outside the camera.

### Native skin evidence

`skin-source` reads exact weights and inverse binds for two pinned source meshes.
See the [native skin slice](docs/native-skin-slice.md) for validation and scope.

### Optional live input

A cooperating provider sends one JSON event per `POST /v1/events/{session}`
with `Content-Type: application/json`. Use the same session in the start event,
the game and build from `/v1/status`, and nondecreasing microsecond timestamps.
Each of these lines is a separate request. Replace the placeholders with
provider data. The example describes a mesh already in memory when an action starts.

```jsonl
{"at_us":0,"event":"start","session":"demo","game":"wz2","build":"<build>"}
{"at_us":1,"event":"bind","handle":"h","id":"<asset ID>","sha256":"<raw SHA-256>"}
{"at_us":2,"event":"action","id":"enter"}
{"at_us":3,"event":"render","action":"enter","handle":"h"}
{"at_us":4,"event":"end","action":"enter"}
{"at_us":5,"event":"finish"}
```

The first explicit use per action returns a selection. The end receipt groups
provider-reported `observed` IDs, dependency-only `linked` IDs and unresolved
counts. A request or load alone cannot establish use. Release a handle before
rebinding. The enum in `crates/gda-runtime/src/events.rs` also supports full
keys, instantiation, animation and sound. One session can send up to 100,000
events including finish, 8 KiB each. `DELETE /v1/events/{session}` discards an
interrupted session. The stock player has no verified event adapter here.

On Linux, the optional `capture` command and its integration tests require
strace with `--kill-on-exit` and permission to trace a child process. Run
`capture GAME BUILD ROOT SECONDS -- PROGRAM [ARGS...]` with a trusted local
command. It supplies `GDATB_SESSION`, `GDATB_GAME`,
`GDATB_BUILD`, `GDATB_ROOT` and an empty `GDATB_EVENTS` file for JSONL output.
Without events it reports only scoped file-open evidence. This command is
independent of the HTTP server.

To check every placement against the pinned local source, run
`GDATB_TEST_SOURCE=/path/to/Source cargo test --release --locked -p gda-cli pinned_scene_selections -- --ignored --nocapture`.

## Python CLI

Python 3.11+; Unity operations require UnityPy 1.25.4.

```sh
python3 -m game_direct_api --help
python3 -m game_direct_api trace logs/example.log
python3 -m game_direct_api capture --log logs/trace.log --timeout 30 -- <authorized-command>
python3 -m game_direct_api bank input.bnk
python3 -m game_direct_api verify output/manifest.json
uv run --offline --no-project --with UnityPy==1.25.4 python -m game_direct_api unity-audio /path/to/bundles output/new --pattern 'base*'
uv run --offline --no-project --with UnityPy==1.25.4 python -m game_direct_api inventory /path/to/bundles output/inventory.jsonl --type Mesh --type Material --type Texture2D
python3 -m game_direct_api fetch 'https://approved.example/asset' output/asset --host approved.example --sha256 <expected-digest>
python3 -m unittest discover -s tests -v
```

The CDN client requires an explicit allowlisted host and expected SHA-256.
Upstream repositories are independent reference checkouts, not incorporated
into core history. See docs/upstream-lock.json for revisions and license status.

## Verified initial capabilities

- Read-only Unity object inventory with exact container and path IDs.
- Walking Zombie 2 CBundleFileConfig soundbank extraction: 5 banks, 465 media.
- SHA-256 verification of 470 exported files; 465 media IDs and hashes matched
  the previously extracted originals exactly.
- Live strace file-open capture verified against a controlled local process.
- Four independent OpenWeb Gemini module assignments; extraction agent hit its
  step limit, but its written parser was independently tested.

## Not production complete

Live gameplay on the stock player, automatic CDN discovery and general 3D
export remain unverified. The Unity adapter targets the observed game layout.
UnityPy's reference checkout contains Git LFS
pointers because git-lfs is unavailable; the installed version was used for
real tests. No third-party game media is stored in Git.

### Optional tagged-build audio previews

For the pinned Walking Zombie 2 source, this exports exactly two reviewed
authored event leaves: `CS_CARDOOR_CLOSE_01` and `PLAY_CLUBMUSIC`. Run from
the checkout with UnityPy 1.25.4, the native Rust CLI, Blender 5.3.1, and the
optional [vgmstream r2168 Linux CLI](https://github.com/vgmstream/vgmstream/releases/tag/r2168).
The command checks the extracted decoder executable SHA-256
`e736da315053bf91796d01eca18b54cbcc2d5b328eecdaf15786e7838251f581`
and does not install or download anything.

```sh
python3 -m game_direct_api audio-preview --source /path/to/Source \
  --binary /path/to/game-direct-api --blender /path/to/blender \
  --decoder /path/to/vgmstream-cli --output /path/to/new-audio-preview
```

Two packed, editable VSE `.blend` files and `receipt.json` publish together
after rejecting private path metadata, reopening relocated copies with scripts
disabled, and checking Append.
The command checks only the pinned event header, two bundles, exact bank
identities and native DIDX media ranges. It preserves the processed format's
native-rate samples (including the music's float data) without an external
WAV, loop, or fade. The separate verification mix can limit peaks to Blender's
output range or emit samples after the timeline; both are recorded. This is a
source-only **PREVIEW**, not an Asset Browser catalog, a READY export, or a
claim about live music timing or Wwise mixing. The standard library command
does not require the optional decoder.

### Bulk static Blender previews

Run from the repo root. Pass the **whole** static job ledger, not a hand-selected
slice. Review scenery separately: `scenery-review.json` has a `rows` array with
the exact `key` (job `variant_id`), `owner_id`, `renderer_id`, `mesh_id`,
and `source_sha256` for every approved scenery variant. Other jobs receive
`HOLD_SCOPE` without opening the asset. The review is not a substitute for
permission to access or distribute source assets.

```sh
python3 -m adapters.blender.bulk_static \
  --binary /path/to/game-direct-api --blender /path/to/blender \
  --source /path/to/Source --jobs /path/to/jobs.jsonl \
  --review /path/to/scenery-review.json --output /path/to/new-preview-run
```

One native process indexes the source once. Two Blender workers by default
export and verify meshes (packed texture, source color, reopen and fresh Append).
Every ledger row gets an outcome in `results.jsonl`, including a reason for
HOLD or a storage/worker deferral. Verified outputs are published atomically,
one `asset.blend`, verification receipt, and local checkpoint per variant;
`summary.json` counts the entire roster. Start with a new output directory.
If interrupted or deferred by storage, rerun with the same ledger, review,
and output plus `--resume`. Valid sealed previews are reused unchanged,
including a published preview that did not make it into the previous report.
Old or altered output directories are not silently adopted. Resume trusts
only your own private checkpoints, not arbitrary third-party files.
Nothing is promoted to READY: Actions, full prefab hierarchy, placement and
game lighting are not part of this command.

### Verify placement aliases before a bulk export

Once the existing object-local index has emitted `jobs.jsonl` and
`placements.jsonl` for the same run, build a compact, deterministic roster:

```sh
game-direct-api placement-roster jobs.jsonl placements.jsonl > placement-roster.json
```

One row represents one existing export variant. Distinct ordered material
dependencies and recipe choices stay separate. The representative and all
aliases are linked by one-based line number to the SHA-256-pinned original
ledgers, without flattening or deleting any scene placement. The command
rejects duplicate units or scene offsets, unknown variants, mixed builds,
conflicting dependency or preview identities, and broken placement counts.
It does not open the game, load a save, render anything, grant scenery
approval, or verify a Blender artifact named in an old receipt. The result
is an offline **object-local** roster, not the complete scene or live
runtime. Pass the original jobs ledger and separately checked scenery
review to the bulk exporter above; unchanged authorization still applies.

See [offline baked color-atlas preview](docs/source-lightmap-preview.md) for the opt-in two-placement UV1/lightmap conversion trial.
