# GDATB: selecting a static object without playing the game

Use source files you are authorized to process. The backend reads the local
build pinned by `docs/baseline.json` without starting a player. Use a specific
**scene owner ID plus renderer ID**, not a filename, display name or mesh
shared by other placements. These instructions are for a single object in
object-local coordinates. They do not reproduce the entire scene or its lighting.

## Shortest path: source → checked Blender preview

From the repository root, build the CLI and supply your own local paths:

```sh
cargo build --release --locked -p gda-cli
GDA=target/release/game-direct-api
BLENDER=/path/to/blender
SOURCE_ROOT=/path/to/Source
```

The CLI expects the parent directory of `mognol/`. This example selects the
TrainStation padlock on the pinned build. To select another object, take
`root.id` and the corresponding `objects[].id` for class 23 from the same
`GET /v1/instances` selection. The backend does not have to stay open during
the export. The static adapter was tested with Blender 5.3.1.

```sh
OWNER_ID=0112b2e8fcee75fcdd4c4c379c64221b11711e71fa600075f3108bf895672dee
RENDERER_ID=0992db82510597e519136640dfcec56a6e0144c4948c0957066c6245c48d3b22
python3 adapters/blender/export_static.py --binary "$GDA" --blender "$BLENDER" \
  "$SOURCE_ROOT" "$OWNER_ID" "$RENDERER_ID" ./new-padlock
```

Use Python 3.11+ and a **new** directory outside the source. On Linux the two files are published together via renameat2 (no replace). The wrapper creates `asset.blend`
and `receipt.json` only after an independent reopen and Object → Append.
The receipt describes the limited, verified properties; a static preview
is not a production or runtime-parity claim. No runtime event, Unity Editor,
screenshot, game executable, login or network access is required for this path.

### Find static export candidates without guessing names

While the local backend is serving your authorized source, save one page:

```sh
curl -fsS 'http://127.0.0.1:8765/v1/status' > status.json
curl -fsS 'http://127.0.0.1:8765/v1/instances?offset=0&limit=16' > instances.json
python3 adapters/blender/static_candidates.py status.json instances.json
```

Use an exact `owner_id` and `renderer_id` **from the same candidate** for the static export.
Repeat with `next_offset` until it is null. Read the per-row `held` reason if no
candidate is listed. This offline filter checks only the typed, serialized
graph and the reviewed shader variant. It does not inspect mesh data, texture
pixels, live game state or Blender output. A candidate is not a READY asset.

### Inspect the intermediate evidence

Alternatively, run each step in its own process. All outputs must be new.

```sh
"$GDA" static-packet "$SOURCE_ROOT" "$OWNER_ID" "$RENDERER_ID" ./packet
"$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python adapters/blender/preview_static.py -- export packet preview.blend
"$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python adapters/blender/preview_static.py -- verify packet preview.blend receipt.json
```

1. Rust resolves typed serialized references, verifies the source catalog,
   and writes a new packet with `selection.json`, `authored.json`, `mesh.obj`,
   `texture.png` and, for the reviewed two-map material, `emission.png`.
   It writes `manifest.json` last with the SHA-256 of each file.
   `STATIC_INPUT` confirms packet creation. Blender checks follow separately.
2. The Blender adapter rejects unsupported connections and checks hash-derived IDs
   and exact packet bytes before constructing geometry and the material.
   Trust only local packets from this build. A self-consistent manifest alone
   cannot authenticate an arbitrary third-party packet.
3. An independent process opens the saved file with auto-execution disabled,
   checks its material view, then appends just the object to a fresh scene.
   It checks stored and evaluated geometry, UVs, normals, triangle winding,
   face assignments, material links and packed PNG bytes. The centroid count
   is a color diagnostic, not a rendered image or a universal readiness test.

Optional CPU check with the retained packet:

```sh
"$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python adapters/blender/verify_swatches.py -- packet preview.blend
```

This checks base color and any reviewed emission at each triangle's UV
centroid in memory. A reversed quad checks backface culling. For emission,
a separate probe samples the brightest texel so a mesh that samples only
black cannot hide a disconnected input. The probe is excluded from the
mesh statistics. The saved file stays unchanged.

### Two packed textures on a single object

The direct exporter supports the reviewed opaque WzDiffuse pass and the
exact WzCoreWar material and shader pair verified in
[the scene pilot](../examples/scene_pilot/README.md). The Rust exporter
resolves both authored references directly. This path requires neither
the legacy worker nor UnityPy. To try the TrainStation desk light, run

```sh
OWNER_ID=26c87d9e0218bf4d90d99005ea575f8321e5e23de8cc2c7941908a86ed64324a
RENDERER_ID=600b086b067f5c55cf80e3c2f9b320fdbf4c38f3bcf83265c68abc1cabd0f686
python3 adapters/blender/export_static.py --binary "$GDA" --blender "$BLENDER" \
  "$SOURCE_ROOT" "$OWNER_ID" "$RENDERER_ID" ./new-desk-light
```

The `gdatb.static.emission.v1` packet uses the authored spelling
`_EmissivieTexture`. Both sRGB BC7 images use UV0 with identity transforms.
`_MainTex` is multiplied by `_StandaloneColor`. With the verified white
`_EmisColor`, the second image drives Emission Color directly and
`_EmissiveIntensity` supplies Emission Strength. Reopen and Append check
each packed image digest, link and parameter. The receipt records both IDs.

`static_candidates.py` includes `emission_texture_id` for eligible pairs.
The [bulk exporter](../examples/auto_export/README.md) retains its single-map
WzDiffuse scope. Neither path accepts arbitrary extra maps. Both require
one active, unbatched MeshRenderer with one submesh, UV0 and normals.
Scene placement, full shader behavior, runtime overrides, rigs and Actions
are outside this check.

### BC7 texture verification

The native static exporter and `convert-preview` both check the size of every
declared mip level and the full Texture2D payload before decoding. Unity
format 25 uses [bcdec_rs 0.2.1](https://crates.io/crates/bcdec_rs/0.2.1)
for the eight BC7 block modes. A reserved mode anywhere in the chain stops
the export. The PNG contains the top level with RGBA preserved and one
vertical flip for Blender. The opaque surface uses RGB. `package-textures`
also keeps the original compressed mip chain in DDS, bound to the PNG
record by the source payload hash.

On the pinned build, 48 BC7 textures cover 74,109,184 top-level texels.
The reference digest uses Pillow's independent BCN 7 decoder in stored row
order. To repeat this check without Blender or a Python dependency, run

```sh
GDATB_TEST_SOURCE="$SOURCE_ROOT" cargo test --release --locked -p gda-cli \
  pinned_bc7_texels_match_independent_decoder -- --ignored
```

## Optional evidence tools: not required for a static export

### Jump across time in a declared plan

`game-direct-api simulate PLAN_JSON [SOURCE_ROOT]` evaluates a supplied state
graph without sleeping. It does **not** run a game, derive transitions from
the game or advance a save. Example plan:

```json
{"game":"fixture","build":"v1","initial":"lobby","until_us":86400000000,
 "states":[{"id":"lobby","next":{"to":"day","after_us":3600000000}},{"id":"day"}]}
```

A state may list an `assets` array of exact lowercase 64-hex IDs, and may
have one `next` transition with a positive delay. The initial state is at zero;
a transition exactly at the horizon is included. Limits: 1 MiB, 4,096
states and 4,096 transitions. A cycle that exceeds the budget is an error.
The result includes the original plan digest, virtual timeline and unique
candidate IDs. With a matching source game/build, `source_resolution` separates
found and missing IDs. In both cases `runtime_observed` remains false.

### Import a completed provider log

`game-direct-api inspect-events LOG SESSION GAME BUILD [SOURCE_ROOT]`
reads one local session. Supply the expected session, game and build from
outside the log. Without a source index, event syntax and order can be
checked, but identity-dependent uses stay unresolved. An optional matching
pinned source root enables index lookups; it does not authenticate the sender.

To try the owned Rust fixture from this checkout (no game or display):

```sh
cargo run --locked -q -p gda-runtime --example provider_fixture > fixture.log
cargo run --locked -q -p gda-cli -- inspect-events fixture.log fixture-run fixture fixture-v1
cargo test --locked -p gda-runtime --example provider_fixture
```

The fixture reads its own 39-byte JSON prefab and creates one Rust instance,
without rendering. The command above expects 7 events and 2 unresolved
receipts (load and instantiate); the test separately supplies the exact
fixture identity and checks one observed instantiation. Do **not** use the
Walking Zombie 2 source root as the fixture's catalog.

Use UTF-8 v1 JSONL or a cooperating application's diagnostic log with
`GDATB_EVENT_V1 ` at column one before each one-line JSON event.
For example, an authorized Unity build may emit
[`Debug.Log`](https://docs.unity3d.com/2019.4/Documentation/ScriptReference/Debug.Log.html)
messages using that custom marker. Ordinary diagnostic lines are ignored in
marked mode. Don't mix formats or timestamp the marker; unmarked JSON object
lines and ambiguous markers are rejected. Limits: 16 MiB including unrelated
lines, 8 KiB per JSON event, 100,000 events, one start through one finish.

These records are provider claims only. File opens, load requests and
simulation results do not prove actual use. This adapter neither adds events
to an unmodified player nor establishes live gameplay or material overrides.

### Distinguish discovery, load and use

HTTP `finish` includes compact `discovery.counts`. Requested, loaded, bound
and uses count provider events, including unresolved ones. Resolved counts
accepted loads/binds, and observed counts accepted explicit uses **including
repeated uses**. For unique IDs per action use the `end` response's
`summary.observed`, not its dependency-only `linked` list. Full log replay
adds per-ID first load, nullable first use, actions and up to 64 unresolved
examples. A verified source hash is not proof that a particular player sent
an event. No provider for the unmodified stock player is established here.

### Comparing serialized materials with a provider snapshot

Use `GET /v1/instances` or a model selection from the pinned local backend.
Choose a selection with `truncated: false` and no `unresolved` entries. The
owner ID is `root.id`. The renderer ID is the opaque `objects[].id` of the
MeshRenderer (class 23) or SkinnedMeshRenderer (137), **not** its owner's ID,
a Unity path ID, runtime handle or display name.

```sh
game-direct-api material-source "$SOURCE_ROOT" "$OWNER_ID" "$RENDERER_ID" > authored.json
game-direct-api compare-materials snapshot.json
```

The first command returns an authored snapshot from the local installation.
It checks the selected renderer, ordered material links, shader and texture
targets, and exports named float/color properties. The second command accepts
a single JSON object (up to 1 MiB). It does not start the player, contact a
server, authenticate the provider or re-open the install. Supply authored.json
as the `authored` value, not as a path. A cooperating provider must supply the
`observed` side with the same game, build, renderer and zero-based slot indices.
The snapshot is separate from the v1 event stream: a load or render event on
its own does not specify a material override.

Small **synthetic** example, intentionally comparing only a color and material ID:

```json
{
  "schema":"gdatb.materials.v1",
  "provenance":"fixture",
  "session":"example",
  "frame":9,
  "authored":{
    "game":"wz2",
    "build":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "renderer_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "slots":[{"slot":0,"material_id":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","colors":[{"property":"_Color","rgba":[1,1,1,1]}]}]
  },
  "observed":{
    "game":"wz2",
    "build":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "renderer_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "slots":[{"slot":0,"material_id":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","colors":[{"property":"_Color","rgba":[0,0,0,1]}]}]
  }
}
```

- Use `provider_report` only for reported data. Both modes set
  `verified_runtime: false`. Correlate snapshots by session/frame externally.
- Besides `material_id`, a slot can specify `shader_id`,
  `textures: [{"property":"_MainTex","texture_id":"unbound"}]`,
  `floats: [{"property":"_Scale","value":1}]` and `colors` as above.
  IDs are lowercase 64-character GDATB digests. `"unbound"` is an explicit
  empty reference. Use null for unavailable evidence, not invented defaults.
  Compare colors in the same source space; values are compared as finite f32.
- The example reports CHANGED even though the material ID is unchanged.
  A known change wins over missing fields; check `unknown` and `comparisons`.
  With no known difference, any unpaired or unknown field yields UNKNOWN,
  as does an empty comparison. UNCHANGED only covers the fields supplied.
  It does not prove pixel parity or rule out other overrides, UV transforms,
  shader behavior, per-instance state or subsequent changes.


## Reproduce the checks

```sh
cargo test --release --locked --workspace --all-targets --no-fail-fast
BLENDER="$BLENDER" python3 -m unittest discover -s tests -v
"$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python tests/test_blender_material.py
GDATB_TEST_SOURCE="$SOURCE_ROOT" cargo test --release --locked -p gda-cli \
  --test p0_cli pinned_backend -- --ignored --nocapture
python3 examples/p0_demo.py "$GDA" "$SOURCE_ROOT" --inspect
```

The Python demo and pinned HTTP integration test use **synthetic** events
against a real, read-only source index. The optional replay opens the index
again sequentially. The existing Linux command capture tests require a kernel
that permits tracing one's own child with `strace --kill-on-exit`. Neither
static export nor the JSONL import uses tracing.

### Why this preview uses `_StandaloneColor`

The gate identifies the **serialized Shader object** by SHA-256
`75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143`.
This is not a package digest, a name match, a material ID, or an asset ID.
A matching name with a different digest is **not** this recipe.

For the reviewed Unity 2019.4.26f1 D3D11 `Custom/Standalone/WzDiffuse`
object, the archived program inventory has 202 entries. The 92 pixel programs
that bind `_MainTex` also bind `_StandaloneColor`. The inspected ForwardBase
and Deferred pixel programs (38 and 190) multiply the sampled RGB by this
tint. Saved material properties such as `_Color`, `_TintColor`, and
`_LightBrightness` are not alternative tint inputs to this expression.

The accepted subset requires identity scale and offset on both `_texcoord`
and `_MainTex`, one bound texture, and a single static renderer slot.
In this subset the Blender base-color input is **UV0 sample RGB ×
`_StandaloneColor.rgb`**, with opaque front faces and transparent backs.
The packet keeps the source texture and the tint separate. Do not merge
placements by display name or texture ID: different meshes and materials
can use the same atlas.

This is a static surface **preview**, not a reproduction of the player.
It does not establish matching lighting, color management, filtering, mip
selection, shadows, runtime overrides, or gameplay. The adapter checks the
provided packet and reviewed digest; it does not re-analyze shader programs
or authenticate a packet from an untrusted publisher.
