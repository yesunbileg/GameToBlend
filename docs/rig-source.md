# Native character and local Action previews

The four reviewed scopes below belong to the offline build pinned in
[baseline.json](baseline.json). This is **not** a generic humanoid retargeter,
runtime simulation or READY gate. Do not treat the 555 Avatar records or the
2,538 catalogued AnimationClips as exported files.

For automatic multi-Action discovery, sparse-take switching and the V2 evidence
ledger, see [V2 character and Action checks](rig-source-v2.md).

## Run

Use Rust with the checked-in lock, Python 3.11+ with UnityPy 1.25.4 and Pillow
for the **independent check only**, and Blender 5.3.1. Neither an editor for
the original game nor the legacy v43 exporter is required. Keep the Source
read-only. Create a fresh private destination **outside** the repo and Source.

```sh
cargo build --release --locked -p gda-cli
CLI="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
umask 077
WORK=$(mktemp -d)
"$CLI" rig-source "$SOURCE_ROOT" census > "$WORK/census.json"
python3 -B examples/rig_source/run.py --cli "$CLI" --source "$SOURCE_ROOT" \
    --blender "$BLENDER" --out "$WORK/characters"
```

The default profile `all` exports all four scopes from a single native read.
Optionally pass `--profile ruby-springfield`, `genericman-a`, `rusty` or
`worm`. With `--benchmark` the complete first conversion and ten fresh
same-host repeats include the source oracle, Blender save, relocation, reopen,
Append and all per-time deformation checks. No cache is pre-seeded. This does
not evict the OS page cache. Use `--lock EXISTING_LOCK_FILE` to share a
single-machine processing slot; reservation wait is excluded from stage times.

Only the first verified bundle is retained. `exports.json` is the original
UNVERIFIED build ledger; consume only outputs with matching SHA-256 and
`rig-receipts.json` (a list of `gdatb.receipt.v1` rows). Each row has
`file`, `collection`, `catalog_id`, `asset_tags`, `asset_browser_discovered`,
`dependencies` (mesh/material/texture IDs), exact source renderer, selected
clip ID and separate `checks.reopen` and `checks.append`. Require the
**rig-local-2** recipe: both passes must agree on each surface's
`material_proof` (renderer, mesh, material and main-image IDs, active pixel
and packed hashes, tint, cull branch and triangle count). Rebuild old
`rig-local-1` previews; changing the version string is **not** a migration.

This is a PREVIEW
collection in the Characters catalog. In a new project, set 30 fps and Append
the named collection; a collection does not import scene frame-rate settings.
The native editable Action has multiple object slots with one single-pass NLA
strip per animated transform. The armature follows the transform objects by
constraint. Edit those local channels, not a baked camera or an inert rig.

## Identity and limits

| Scope | Root GameObject PathID | Skin renderer PathID | Binds / weighted vertices | Extra meshes | Shape Keys |
|---|---:|---:|---:|---:|---:|
| Ruby, Springfield scene | 2401 | 21364 | 25 / 7,367 | 3 | 7 |
| GenericMan A, prefab | -750620414108137809 | 6078151150677369583 | 26 / 3,315 | 2 | 7 |
| Rusty, prefab | 1947668777166322497 | 4288727846603495043 | 25 / 5,331 | 1 | 0 |
| Worm, prefab | -8860596164607388248 | 3697294442300071851 | 10 / 4,217 | 0 | 0 |

These PathIDs are **not globally unique**. Inspect the exact game/build,
source SHA-256, member and signed decimal PathID with
`"$CLI" rig-source "$SOURCE_ROOT" all`. The result is a list of extended
`gdatb.rig.v1` records (one object, not a list, for a named profile).
Adapt via `rig_contract.read_packet(path, sha256)` then `rig_source.build(row)`
with the repo and `adapters/blender` on Blender's Python path. Never use
a different scene placement or a similarly named prefab as a replacement.

* The Rust reader checks reciprocal owner, parent and component pointers,
  bone references in renderer order and the animator's controller or override.
  Relative path CRCs resolve only inside that verified hierarchy and reject
  multiple targets. Original bind matrices and every weight/index lane,
  including zero-weight slots, survive in the armature's ordered skin ledger.
  Blender groups store positive influences. GenericMan A has one unused
  scaled marker; it is non-deforming and its original bind survives in the ledger.
* Ruby has seven authored zero weights; GenericMan A has no serialized
  weights and is labelled neutral, not seven invented source weights. Rusty's
  extra zero values do not establish morph channels. The adapter converts
  position deltas, not a runtime shader's dynamic normals or tangents.
* The three humanoids share local clip `-6228981631371845295` via controller
  table position 8, not by name. Each has 294 transform scalars. Compare
  **42 whole + 41 half frames + the distinct raw endpoint** at
  1.3666667938232422 seconds. The scene timeline is frames 1–42; the
  raw endpoint differs from tick 41/30 and is retained as Action metadata.
  Worm uses clip `-2080061739177405686` via override positions 1 and 2:
  **16 whole + 15 half frames**, endpoint already on the last tick, 110
  transform scalars. Preserve the duplicate controller occurrences; do not
  export duplicate Actions. Seven invariant opaque Animator constants are
  evidence, not invented root motion. These are four assignments of two
  distinct clips, not all states on the controllers.
* Native streamed cubic polynomials are converted to editable Bezier handles
  in seconds on the original clock. Constant lanes are single keys. Dense
  interleaved samples use their own rate and start; the local Blender adapter
  rejects unreviewed dense takes. Unsupported paths, callbacks, missing
  channels and ambiguous references stay unsupported. No loop, transition,
  IK, root-motion or game event playback is inferred.
* Only reviewed active attachments and the selected visible detail level
  are assembled. Source maps are packed. The reviewed awake palette uses
  UV2 bins and pinned setter data, not sampled colors or a name match. No
  hidden detail levels, live clothing swaps, shader lighting or world-state
  changes are simulated. Blender materials are prepared inputs, not proof of
  runtime pixel identity.

## Recheck

```sh
cargo test --release --locked -p gda-cli --bin game-direct-api backend::rig_source
GDATB_TEST_SOURCE="$SOURCE_ROOT" cargo test --release --locked -p gda-cli \
    --test rig_source -- --include-ignored --test-threads=1
python3 -B -m unittest tests.test_rig_run tests.test_rig_adapter examples.rig_source.test_color
# Separate legacy comparison; requires an independently verified v43 install.
(cd examples/worm_pilot && PYTHONPATH="$V43" WORM_TEST_SOURCE="$SOURCE_ROOT" \
    python3 -B -m unittest -v test_worm_source)
```

Additional, separate Cycles CPU audit of the saved material inputs. Rebuild
the matching packet with the **same** binary and arguments. The default
four-profile procedure is:

```sh
"$CLI" rig-source "$SOURCE_ROOT" all > "$WORK/rig.json"
SHA=$(sha256sum "$WORK/rig.json" | cut -d' ' -f1)
"$BLENDER" --background --factory-startup --disable-autoexec --threads 1 \
    --python-exit-code 91 --python examples/rig_source/check_color.py -- \
    "$WORK/rig.json" "$SHA" "$WORK/characters" all
```

Expect `RIG_SWATCH_PASS` followed by a JSON array keyed by profile and saved
file digest. This audit remaps verified material graphs onto a temporary
unlit grid; it never writes to those files. It does not render an in-game
camera or establish lighting equivalence. For an individual export, use the
matching named profile instead of `all` in both commands.

The Player check independently reads typed UnityPy references, curves, skin,
morphs and surfaces before launching Blender. After relocation to a fresh
folder, scripts-disabled reopen and real collection Append each sample every
time above. The float64 oracle combines the original parent-local transforms,
inverse binds and all weighted vertices. It also activates and restores each
Shape Key. A failed comparison aborts export, not a downgrade to a fake
success. The legacy test is separate: missing `reviewed_worm` is not a pass.

## Verified four-profile run (Blender 5.3.1)

The independent player check and both Blender passes covered **86 binds,
20,230 skin records, 10 meshes, 21,870 vertices, 11,980 triangles**. The first
pair alone accounted for 51 binds and 10,682 skin records. The ten renderer
bindings use five materials and four different images (nine packed occurrences
across the four files). UnityPy RGBA comparison: three BC7 maps exact, one DXT1
atlas within one byte level per RGB channel; all alpha exact. The offline
preview requires the active material inputs, UV channels, palette, emission
and mask wiring to match the reviewed graph. The additional CPU comparison
below evaluates those inputs separately from the graph checks.

| Profile | Keys | Instants per pass | Vertex-time checks per pass | Packed maps |
|---|---:|---:|---:|---:|
| Ruby Springfield | 939 | 84 | 691,488 | 3 |
| GenericMan A | 939 | 84 | 323,232 | 1 |
| Rusty | 939 | 84 | 468,132 | 2 |
| Worm | 1,160 | 31 | 130,727 | 3 |
| **Total** | **3,977** | **283** | **1,613,579** | **9** |

Scripts-disabled reopen and a separate factory-scene Append each passed
77,498 scalar checks. The maximum world error was 6.936e-6 or less,
mesh-local error 5.941e-6 or less, and pose matrix error 6.165e-6 or less.
Each pass also activated 14 individual Shape Keys (maximum world error
5.947e-6). The first GenericMan probe exposed a 0.036-unit deformation:
explicitly setting absent weights to the neutral basis fixed it without
changing tolerance or synthesizing source weights. The original,
pre-correction previews are not the delivery.

On Append, Blender may expand the live image path to an absolute sibling,
while the packed record stays relative. The check accepts only that precise
remap, keeps all IDs local and removes its private copy *before* evaluating
the model. The bounded decompressed metadata scan requires no private path
matches (Linux, desktop or file URI) and needs `/usr/bin/zstd` on Linux.
All four files had zero matches. No game content belongs in this repository.

## Color and culling audit

The first graph-only proof missed a source tint on three Ruby accessories
(458 triangles), and the viewport culling flag alone left all ten Cycles
rear-face probes opaque. In `rig-local-2`, core materials use their
`_StandaloneColor` for base color, not emission. Back-facing rays select a
transparent closure explicitly. Both the reopened and appended graphs must
carry those links. The separate CPU run on the four corrected previews found:

* 11,980 triangle-center base samples, 10,348 chromatic. The three accessory
  surfaces now have maximum absolute RGB error below 1.46e-7 (previously
  about 0.369). All ten reversed base and four reversed emission witnesses
  are transparent.
* All 4,356 emission centers are black at the reviewed UVs. Four additional
  peak-texel controls return nonzero emission. These controls check the path,
  **not** visible glow on the model. Maximum emission error below 6.28e-8.
* Six of Worm's 3,898 mask samples differed from ideal-coordinate RGB by
  at least 1e-5 (worst 2.904e-5). The largest measured UV shift was 2.385e-7
  or less. Independently evaluating at the rasterized coordinates gave
  error below 3.80e-7. All six also passed a second, fixed-source-coordinate
  control in the temporary scene. Maximum base error after these separate
  controls: 9.493e-6 or less. The 1e-5 RGB threshold was **not** enlarged.

## Coverage on the pinned build

The census is a per-ID diagnostic, **not** an export count. Each row has one
primary reason; channel families below can overlap. All 555 Avatar IDs and
2,538 AnimationClip IDs are accounted for, no READY and no runtime proofs.
The four private preview files cover four scoped Avatar IDs (0.721%) and
two distinct local takes (0.079%); these are not four different clips.

| Avatar status | IDs |
|---|---:|
| Reference without a controller | 351 |
| Animator clip table, no skin proof | 197 |
| Scoped skin and local take only | 4 |
| Unverified or empty controller | 3 |

There are 1,998 distinct linked Animators (zero unresolved Avatar references);
947 have controllers, 944 have verified tables, three orphan overrides are
held. Table joins through Avatars yielded 17,503 occurrences of 878 unique
clips. Other owner paths are not ruled out by absence from these tables.

| Clip primary reason | IDs |
|---|---:|
| Non-local transform binding | 1,270 |
| Root motion or object curves | 896 |
| Callbacks not replayed | 257 |
| Local TRS decoded, owner and playback not proved | 47 |
| Non-finite float rejected | 18 |
| No numeric channel | 18 |
| Legacy curves rejected | 14 |
| Loop blend, mirror or wrap | 11 |
| Dense samples decoded, Blender proof missing | 5 |
| Scoped local take only | 2 |

Of 2,506 parsed records (98.74%), 2,459 have streamed data, 1,373 constant
data and 12 dense data; these counts overlap. The 257 event-bearing records
have 580 events. None of the 47 undecided local takes was linked via the
Avatar controller census, so this branch does not assign them by filename.

## Independent legacy comparison

Only the comparison uses the private old stages; none are used to drive the
Rust reader. See the [pair](character-pair-pilot.md), [Rusty](rusty-pilot.md)
and [Worm](../examples/worm_pilot/README.md) instructions for the separately
pinned inputs. No old attachment, material, rig, take or file is a substitute
for an unresolved source reference.

* For each of the four sealed stage manifests, compare the checked
  `action-oracle.json` to the native clip by raw clip SHA, sample rate,
  duration and complete ordered time array. Resolve each relative path under
  the selected animator; require matching target, property, component count,
  offset and path CRC before comparing values. All **297** transform bindings
  and **77,498** scalar values at the **283** times matched numerically
  (maximum difference zero). This comparison is between the source readers,
  not a claim of zero floating-point error in Blender.
* To compare the sealed `spec.json` records, match by bundle digest from
  `baseline.json`, serialized member and signed local PathID. All 129 local
  transform records and parents matched. For the ten selected renderers,
  compare exact owner transform, mesh, material, positions, normals, triangles,
  24 UV sets, ordered joints, inverse binds, all four weight/index lanes and
  all 3,231 entries across 14 morph frames. The comparable arrays matched.
  Do **not** claim identical numerical meaning for arrays that were absent:
  the old GenericMan stage stored seven *effective* zero defaults, but the
  serialized list is empty. Rusty's seven orphan zeros are serialized, but
  there is no corresponding channel to activate. Both retain a neutral basis.
