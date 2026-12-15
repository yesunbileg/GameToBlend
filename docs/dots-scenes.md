# Native scenes: inspect first, export only a named projection

Use a private output directory **outside** this checkout and Source. No editor,
game process or external network is involved. The optional comparison decoder
is for QA only. Nothing in this route is a complete game level or READY asset.

## Offline run

```bash
cargo build --release --locked -p gda-cli
BIN="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
BUILD=938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549
umask 077
RUN=$(mktemp -d)
set -o pipefail
"$BIN" scene-census "$SOURCE_ROOT" | gzip -1n > "$RUN/scenes.jsonl.gz"
gzip -dc "$RUN/scenes.jsonl.gz" | python3 -B -m game_direct_api.scene_audit \
  --build "$BUILD" > "$RUN/coverage.json"
python3 -B -m game_direct_api.scene_export --source "$SOURCE_ROOT" \
  --blender "$BLENDER" --binary "$BIN" --member BuildPlayer-TrainStation \
  --root 4866 --output "$RUN/block6"
```

Append the marked Collection from `block6/Preview/map.blend`. The accompanying
`report.json` describes scope, SHA-256, exact included and omitted renderer IDs,
shared variants, checks and omissions. Use a fresh output path for every run.
For the larger parent use Transform PathID `4782`; omit `--root` to examine
**every renderer in the member**, not to claim complete output. Add
`--lod-level 0` for a fixed authored level where the only restriction is one
enabled LOD membership at exactly that ordinal. There is no automatic choice
by distance. Other levels and ambiguous or duplicate membership are excluded.

An existing **private, trusted and freshly indexed** native worker packet root
can be passed via repeatable `--packet-root` to both commands. `--shared-only`
on the exporter prevents additional worker jobs. Without that switch, missing
variants use the existing native job protocol, bounded by `--max-jobs` (256
default), with a free-space reserve. Existing packets must still pass file,
hash and graph checks; a name, file extension or stale cache receipt is not a
binding. The optional audit argument `--rig-file` takes an array from
`rig-source SOURCE_ROOT all` and requires exact matching for every scene
descriptor. It does not turn a rig descriptor into a static mesh.

## What can be checked

- A single native source index streams one member at a time. Use
  `scene-census SOURCE_ROOT [MEMBER] [--uv1]`. Match the exact serialized
  member, never the bundle label. Each member closes with a summary.
  The `gdatb.transform.v1` closure contains only renderer ancestors, not all
  GameObjects. Each `gdatb.scene.v1` renderer keeps its original owner,
  Transform, ordered material slots, mesh and external references. PathIDs are
  signed decimal strings. Parent and owner links are checked both ways; cycles,
  missing parents and chains beyond 256 are rejected.
- `--uv1` adds one `gdatb.uv.v1` record per supported source mesh. Its UVs
  are vertex-ordered original pairs, or null for a genuinely absent channel.
  An unsupported layout is not an absent channel. Such a mesh cannot be
  projected. The full-precision sidecar, vertex count and original payload hash
  are checked against the static mesh. Legacy OBJ output is unchanged.
- Source X,Y,Z maps to Blender X,Z,Y, including normals, reversed winding
  and the corresponding quaternion basis change. Every ancestor pivot and its
  local scale are preserved, not baked into child vertices. The same mesh ID
  shares a datablock. Material overrides require their own proven packet and
  object-linked slots. Category labels are navigation hints only.
- A second Blender process opens the relocated file with scripts disabled and
  independently Appends the Collection into an empty file. Both checks validate
  all source IDs, graph, active slots, geometry, per-loop UVs, packed images,
  renderer counts and world-space vertices relative to independently composed
  source matrices. The Asset Browser check uses Blender's assets-only library
  query, not a desktop UI session. The Maps catalog UUID and tags survive reopen.
- Runtime transforms, scripts, inactive objects, static batches, unsupported
  shader/slot combinations, lightmaps, dynamic LOD, nested prefab expansion,
  rigs, lighting and effects are not guessed. A fixed authored snapshot can
  have script ancestry; this is recorded explicitly. A projection is PREVIEW
  at most. Zero placements yields a HOLD report, no empty .blend. The
  verification process has access to QA packets; it is not an air-gapped
  READY verification.

## Regression and independent comparison

```bash
export GDATB_SCENE_BINARY="$BIN" GDATB_TEST_SOURCE="$SOURCE_ROOT" BLENDER
cargo test --locked -p gda-unity geometry::tests --lib
cargo test --locked -p gda-cli scene::census::tests
python3 -B -m unittest discover -s tests -p 'test_scene*.py' -v
"$BIN" scene-census "$SOURCE_ROOT" BuildPlayer-TrainStation --uv1 > "$RUN/train.jsonl"
# Optional separate QA environment with UnityPy 1.25.4:
python3 -B -m examples.scene_pilot.compare_census "$SOURCE_ROOT" "$RUN/train.jsonl"
```

The scene export regression may use a reviewed native packet folder via
`GDATB_SCENE_PACKETS`; unset it to exercise the full native worker. For the
pinned input see [coverage and measured limits](dots-scene-coverage.md).
