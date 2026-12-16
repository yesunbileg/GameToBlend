# V2 · source-local rig and Action evidence

The rule for this lane is **one verified actor placement per file**. An Action
is counted by the original AnimationClip ID; different Animator assignments
and repeated positions on one controller are separate counts. No clip is matched
by a display name. The original [single-take path](rig-source.md) remains available.
The automatic path invoked by `library --profile expanded --complete` never reuses a
V1 file or trusts an old receipt as current evidence.

## Reproduce

From the checkout, on Linux, supply Blender 5.3.1 and an offline source-reader
interpreter with the pinned [dependencies](dots-integration.md). Use the Source
build `7434ed26b262e759e3f68fed759dfc77f2ca73c0` read-only. The checked folder
contains `mognol/`; all 77 original files must match [baseline.json](baseline.json).
A local gate can reproduce just this lane (the normal complete library command
doesn't require manual packet or receipt preparation):

```sh
export GDATB_TEST_SOURCE="$SOURCE_ROOT" BLENDER GDATB_CODEC_PYTHON
cargo build --release --locked -p gda-cli
export GDATB_BINARY="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
cargo test --release --locked -p gda-cli --bin game-direct-api backend::rig_source -- --test-threads=1
cargo test --release --locked -p gda-cli --test rig_source -- --include-ignored --test-threads=1
export RIG_PRIVATE="$(mktemp -d)"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
python3 -B - <<'PY'
from os import environ
from pathlib import Path
from game_direct_api.library_gate import verify_source
from game_direct_api.rig_complete import build_rigs
source = Path(environ['SOURCE_ROOT'])
verify_source(source)
print(build_rigs(source=source, binary=Path(environ['GDATB_BINARY']),
                 blender=Path(environ['BLENDER']), batch=None,
                 private=Path(environ['RIG_PRIVATE'])))
verify_source(source)
PY
export GDATB_TEST_RIG_V2="$RIG_PRIVATE/delivery/rig-v2-receipts.json"
python3 -B -m unittest -v tests.test_rig_run tests.test_rig_adapter tests.test_rig_complete \
  tests.test_rig_receipt_v2 tests.test_rig_portable examples.rig_source.test_color tests.test_library_rig
```

The catalog alone is available from
`"$GDATB_BINARY" rig-source "$SOURCE_ROOT" discovery-v2`. It records candidates,
not verified exports. `takes-v2` produces the private packet. A failed reader,
encoder, player comparison, Blender process or receipt is a **technical failure**;
it does not cause a partial actor bundle to be substituted. A profile or take
missing from the planned selection aborts instead of silently reducing coverage.
Bounded input: original four placements plus at most twelve new placements,
128 MiB packet maximum; exceeding a bound fails the operation.

## What is (and is not) proved

- Native references use the game, build, serialized member, source-file hash
  and signed decimal PathID. Every Animator resolves its own controller and,
  if present, override table. Every binding resolves by unique CRC32 of the
  original path relative to that Animator. A duplicate target path or missing
  parent is a failure, not a reason to choose a nearby bone. Effective table
  positions, including repeats, survive in each receipt; held entries retain
  their own reason. An Animator without an Avatar is not a character proof.
- A new scope requires one visible eligible skin, its original rigid parts,
  enabled and reciprocal components, source joints and parent chain, usable
  deformation matrices, and a reviewed material/shader pair on every active
  surface. The original four explicitly reviewed selections retain their LOD
  and attachment scopes. No hidden meshes, other LODs or live swaps are inferred.
  The existing `rig-local-2` recipe checks the original tint, palette when used,
  UVs, packed maps and back-face culling. CPU swatches compare actual graph
  inputs with an independent evaluator; these are **not** Unity lighting tests.
- A second source reader checks hierarchy, mesh, ordered inverse binds and
  influence bytes (including zero-weight slots), morphs, controller positions,
  active root-motion flag, typed targets, raw stream coefficients, constants,
  clock and sample values. An optional seven-channel Animator suffix is
  non-TRS and must exactly equal the identity constants, at the actual offset.
  Only authored local transform lanes are converted, never state machines,
  event callbacks, blended loops, IK or runtime root-motion extraction.
- The saved Collection carries one editable multi-slot Action per distinct
  admitted clip. Each target uses one NLA strip per applicable Action; the
  initial take is unmuted, other alternatives are muted. Original scalar cubic
  keys and in-segment Bézier controls are compared at Blender float32 precision.
  Unused outward handle times alone may be separated by Blender; their values
  remain checked. Whole and half frames plus the exact authored end are
  evaluation points, not new animation keys. Terminal values are held, not
  extrapolated. The timeline is single-pass, even if the source had a loop flag.
- Verification uses a new `--factory-startup --disable-autoexec` process on the
  relocated outputs after the staging copy is removed. Each Collection and
  Action must be discoverable as an asset. Both reopened files and fresh
  Collection Appends (temporary source removed **before playback**) are checked.
  Every take is switched by exact source ID; every slot and every authored lane
  must be present. Float64 source TRS composition and raw four-weight LBS are
  compared with evaluated Blender transforms, bones and **all** mesh vertices.
  Morph defaults are checked at every sample, and each editable shape is
  separately activated, measured and restored. The bounds remain 2e-5 for
  root/world geometry, 1.5e-4 for pose/local geometry and 2e-4 for corner normals.
- Returned `placement` includes the original root, ancestors, ordered transform IDs,
  scene flag and `center_offset`. Distant new map actors lose float32 precision
  at their source translation. In their standalone files only, a reversible
  negative Delta Location cancels that translation; the authored location is
  unchanged. The verifier adds the recorded offset back in float64, then uses
  the **same** unsplit source world reference and limits. Map construction calls
  `rig_source.build(row)` directly and does not apply this offset. A standalone
  receipt does not certify the full map coordinate chain.
- Browser catalog: `Preview/Characters` for the collection, `Preview/Animations`
  for its Actions. Append the Collection, not an unbound individual Action.
  To switch alternatives, run this from a trusted Blender console with the
  checkout importable; there are no startup scripts embedded in the file.
  Use the source clip ID from the receipt or list of available Action assets.
  Use the helper, **not just manual NLA muting**: if a take omits a property
  animated by another take, Blender can retain the old evaluated value. The
  helper restores only those unkeyed components from the serialized per-Action
  rest metadata; it creates no keys. This was reproduced on Nina: changing to
  the sparse take left a zero in place of the source −0.025216965 translation.
  Two repeated diagnostic switches reproduced the mismatch; restoring the
  original omitted components removed it in both passes.

```python
import bpy, math
from adapters.blender.rig_contract import select_take
collection = bpy.data.collections[collection_name]  # exact Append destination
action = select_take(collection.objects, clip_id)
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = int(action["source_fps"]), 1.0
scene.frame_start = 1
scene.frame_end = 1 + math.floor(action["stop_seconds"] * action["source_fps"])
scene.frame_set(1)
```

The complete lane writes `rig-census.json` with a status and reason for every
Avatar, controller, Animator, clip and possible local assignment; full source IDs
are never joined by name or shortened in this ledger. The private packet and
independent player read are outside delivery. Each portable receipt includes
`direct_ids`, `placement`, `action_assets`, player and Blender evidence, CPU color
controls and the ordered [V2 envelope](dots-v2.md). The job binds the exact
dependency order, base and effective tables, every held entry, every source
sampling instant, original skin/hierarchy/morph hashes and the packet digest.

## Pinned-source census

The source enumeration covered **555 Avatars, 2,538 AnimationClips, 609
controllers, 6,802 Animators**. Of the 609 controllers, 605 had typed nonempty
tables, one had an empty table, and three orphan overrides remained unresolved.
Counting original table slots over all Animators gives 21,908 occurrences /
1,352 distinct clips; the subset with Avatars has 17,503 / 878.

| Narrowing step | Count | Unit |
|---|---:|---|
| Supported local layout | 318 | distinct clips |
| Effective link to an Animator | 206 | distinct clips |
| Full unique target hierarchy | 189 | distinct clips |
| Candidate typed local assignments | 8,898 | Animator × clip |
| Resolved all local targets | 6,745 | Animator × clip |

Of the 8,898 candidate pairs, 2,152 missed a hierarchy target and one
could not resolve the Transform. Of the remaining 6,745, the following
**6,681** remain on HOLD: 3,408 without verified skin, 1,846 unreviewed
material/shader combinations, 768 nested Animators, 395 inactive ancestors,
188 without Avatar, 36 missing or multiple visible skins, 36 unresolved palette
owners and 4 non-rigid weighted bind cases. An omitted palette setter is not
substituted with a default. In particular, renderer
`1565e012ba9d34b6f6d6d0f5cedf64c8bbe4a71727d88d2ccf9225ac3e343580`
has a non-rigid bind participating in deformation. Normalizing that bind
to force an ordinary Blender edit-bone basis would alter the deformation;
the unused marker exception from GenericMan A does **not** apply.

The other 2,220 clip IDs had an unsupported layout before matching. First
blocking reasons: 896 root motion or object curves, 502 unidentified or
nonidentity Animator channels, 478 nonlocal bindings, 257 callbacks, 20
loop-blend/mirror/wrap cases, 18 nonfinite floats, 18 no numeric data, 14
legacy curves, 10 keys outside the supported interval and 7 dense clips whose
Blender interpolation is unproved. Of the 318 local clips, 112 lacked an
effective Animator link, 17 had no exact hierarchy, and 164 did not pass
the remaining skin/surface/actor checks. Their first blockers and candidate
breakdowns are per-ID in the census; these HOLD counts are not additive across
different entity types.

## Rechecked results (5.3.1, CPU, scripts disabled)

Each row is one verified **PREVIEW** actor. Short renderer prefixes below
are for reading only. The V2 receipts retain the full direct links.

| Placement | Renderer prefix | Binds | Skin records | Morphs | Actions | Source instants | Peak world error |
|---|---|---:|---:|---:|---:|---:|---:|
| Ruby, Springfield | `d438a2a04cc2` | 25 | 7,367 | 7 | 18 | 2,790 | 8.30678e-06 |
| GenericMan A | `74085c4eb974` | 26 | 3,315 | 7 | 18 | 2,790 | 8.23241e-06 |
| Rusty | `450d43faac7d` | 25 | 5,331 | 0 | 18 | 2,790 | 4.11955e-06 |
| Worm | `c15fc8f45d98` | 10 | 4,217 | 0 | 2 | 85 | 4.80863e-07 |
| CatchedWorm, prefab | `242660b402b2` | 10 | 4,217 | 0 | 1 | 54 | 6.98391e-07 |
| Joan, prefab | `c5b233596282` | 25 | 5,823 | 7 | 3 | 486 | 8.40588e-07 |
| Nina, MountainHotel | `5b49a70c4878` | 25 | 5,594 | 7 | 3 | 310 | 1.40932e-05 |
| CatchedWorm, SpaceCenter | `c505c914c297` | 10 | 4,217 | 0 | 1 | 54 | 7.82841e-06 |

The eight source placements represent six distinct Avatars, eight Animators,
five effective controllers and two additional base-controller dependencies.
**86 original positions → 64 actor–clip assignments → 25 distinct clips**:
22 within-controller repeated slots and 39 cross-actor reuses. The clip
ledger has 25 PREVIEW and 2,513 HOLD, with 0 READY. No technical or deferred
output is counted in that total. Source apply-root-motion is true on three of
the eight Animators; root TRS and the source flag are checked, but no engine
root-motion extraction or gameplay is claimed.

| Checks per pass (same counts on reopen and fresh Append) | Original four | New four | Total |
|---|---:|---:|---:|
| Ordered binds | 86 | 70 | 156 |
| Ordered skin records | 20,230 | 19,851 | 40,081 |
| Editable shapes | 14 | 14 | 28 |
| Vertices across surfaces | 21,870 | 19,851 | 41,721 |
| Editable authored scalar keys | 379,369 | 64,512 | 443,881 |
| Source instants / root observations | 8,455 | 904 | 9,359 |
| Evaluated vertex comparisons | 49,610,315 | 5,019,554 | 54,629,869 |
| Scalar comparisons | 2,450,654 | 246,108 | 2,696,762 |
| Morph-default observations | 39,060 | 5,572 | 44,632 |

Worst over **both** passes: channel 6.98573e-07, root 1.82558e-07,
bone 7.65237e-06, local vertex 7.82237e-06, world vertex
1.40932e-05. Explicitly activating every shape individually reached
1.39899e-05 worst world error. All 77,454
corners per pass were compared, peak normal error 0.000115719.

All 14 renderer surfaces (12 distinct meshes) passed tint, graph,
packed-map and back-face checks. The eight files totaled 13,771,688 bytes.
CPU swatches covered 25,818 base and 12,152 emission inputs:

- 23,702 base centers were chromatic. Each of the three worm placements had
  six high-gradient mask centers where measured raster RGB vs ideal UVs differed
  by at least 1e-5 (peak 2.90307e-5, UV shift up to 2.38419e-7). The existing
  [separate controls](rig-source.md#color-and-culling-audit) passed both at
  the measured raster coordinates (maximum error 3.79651e-7) and at the exact
  source coordinates. Final maximum base error after these independent controls:
  9.49252e-6; no threshold increase.
- All 12,152 ordinary emission centers were black; all six peak-texel
  emission controls lit correctly. Peak emission error 6.27790e-8. This
  demonstrates shader plumbing, not visible in-game glow.

Linux, Rust 1.100.1, Python 3.12.16, UnityPy 1.25.4, Pillow 13.0.0.
The dedicated serial run took 219.24 s excluding lock wait
(discovery 26.84 s, native packet 29.19 s,
player reader 19.23 s, Blender build 8.10 s,
playback QA 117.88 s, CPU controls 14.09 s).
Pre-swatch child high-water RSS was 3,052,656 KiB; the private
packet was 65,942,199 bytes. These are worker measurements, not
library-wide export speed. Identification for this run only:

- Source: all 77 baseline files verified before and after.
- Fresh native discovery SHA-256: `7ae18654d4500333367e07f1f8a9ea4cebd3c3880eb0bc1ade4b6732100fa17c`.
- Tested lane code: `5bbe3cd10a14950178be58c269b9dac859651127`.
- Rig census SHA-256: `91c423df720255082dddf91bea3e171b30bf1d6cb3a81510fe3cfb7b7186ac37`.
- Portable V2 report SHA-256: `4a7afca07476686ac29973d0679e5d970049dff89c64a3a315c8641c717cea39`.

Rebuilds may differ in Blender file hashes; verify each new report and artifact
rather than copying these historical digests. Independent library packaging,
saved-edit isolation and any READY decision remain separate gates.


## Regression evidence

- Passed: 12 native unit tests and 5 release integration tests with the pinned
  fixture enabled, including discovery, effective positions and negative
  non-rigid bind/ambiguity cases. The four original scopes still account for
  86 binds, 20,230 records and 14 editable morphs.
- Passed: 31 Python tests including optional playback-receipt tests on the
  actual eight files, and one separate Blender graph/packed-image mutation
  test. At `489c157af44d72e17f84d5a90967f6a81a4c3c65` the stricter
  validator replayed those same receipts, rejecting **302/302** rehashed
  mutations on real reports plus 36/36 on synthetic data. This change is
  validator-only; it does not alter the saved Actions or regenerate the files.
- Corrected during characterization: a fixed single-take offset for the
  optional identity suffix, Blender's default zero RNA influence on new
  strips, and the sparse-take position carryover described above. The fresh
  final run emitted 8 PREVIEW files, 0 technical failures and 0 deferred
  actor exports. Unsupported bindings stay HOLD; this is not a claim that
  all 555 Avatars have complete Blender equivalents.

## Supplemental portable-Action gate

A V2 worker now derives a `gdatb.rig-action-layout.v1` witness directly
from the player-checked source packet. Each actor binds its parent chain,
active material-to-image/UV bindings and ordered per-take layout. The layout
identifies the original Transform of each slot, channel path, component,
key count, all operative float32 control coordinates and the sparse-default
map. No source names are used to select motion. Missing or unversioned
V2 witnesses fail the new gate; the original V2 digest above is historical
PREVIEW evidence only. Legacy V1 import is a separate path.

For this supplemental test the original eight files were not rebuilt.
The original packet (`527c89f57e76f5deba89500ce9f2212c1efd5d895609c63c9ff4e43419b42647`)
was checked, the new witness was derived and the rest of each receipt was
compared with its original. The census recomputed identically. The separate
report SHA-256 was `3c5d70bd3fac904b817d5d449435abef7681e30068b6e258dd8fd9fa1d9c3d5f`.
Use fresh output and reports for any new run; this is not a receipt migration
or a substitute for source playback and CPU checks.

- Blender 5.3.1, scripts off: Actions in all eight files were discoverable.
  All originals reopened and appended into fresh empty scenes with the same 64 Action assignments,
  1,844 slots, 17,945 scalar curves and 443,881 source keys. Checks include
  exact key timing, strip bounds, active/muted tracks, target identity,
  sparse defaults, vertex groups, ordered bind/weight records, constraints and all packed maps.
  Original file hashes matched before and after.
- Rejected eight in-memory faults: missing sparse defaults, muted active
  track, reassigned slot, changed controller, disabled skin modifier,
  substituted non-base image digest, wrong non-base sampler and changed
  source key. This test never saves an edit. The library's separate
  isolation run must verify persistence on a private copy.
- Passed 32 Python tests including the new witness requirement, rejecting
  366/366 rehashed mutations on real reports and 44/44 on synthetic data.
  No change in PREVIEW/READY status or source tolerances.

## Additional standalone case: GasStation Alien

The exact renderer `b672991733a1559d577d7fec4f6b2c49c68257dc09d8ef7955dc849f6c5a82e7`
was previously held because its serialized `Eye_Closed` default is
`45.79999923706055` on a single authored frame of weight `100`. The mesh
has 4,850 vertices, 25 ordered joints and one editable relative shape. The
standalone conversion preserves that default without baking it into the
base vertices or adding an animation key. The independent source reader
checks the weight and deltas. Blender playback compares the weighted
positions before skinning and separately activates the neutral and full
shape to check editability and restoration. The file saves the authored
default corner normals. Blender is not certified to animate those normals
or reproduce authored tangent deformation if the shape is edited.

On the pinned 77-file inputs, this exact Animator's fresh one-case output
passed on Blender 5.3.1. Scripts-disabled reopen and fresh Append each
checked 18 Action assignments, 540 NLA slots, 5,247 scalar curves, 125,461
editable authored keys, 2,790 authored-grid instants, 813,768 scalar values
and 13,531,500 evaluated vertex positions. Worst world error was
`8.385638e-6`; worst of 8,034 default corner normals was `4.953953e-8`.
Independent CPU color covered all 2,678 triangles and passed backface
transparency. All shaders, clips, joints and renderers were selected by
source ID. The whole actor uses one packed local **PREVIEW** file, not a
map. Four exact controller takes remain HOLD: two unsupported Animator
channel layouts and two non-local bindings. The 18 assignments use clip IDs
already represented in the preceding eight files; no distinct clips were
added. A separate regression reopened and appended all nine unchanged
portable files.

To read just this admitted placement into a fresh private source packet:

```sh
"$GDATB_BINARY" rig-source "$SOURCE_ROOT" \
  takes-v2:61b7dd632cdae7df4d13dffd3cab282a6bd2df563ab268b8a0d9c30d5de3455e
```

The selector requires the full Animator ID, not a model label or a renderer
ID. Its packet is private intermediate evidence, not a deliverable. No
extra default weight, shape, loop, transition or game behavior is inferred.
