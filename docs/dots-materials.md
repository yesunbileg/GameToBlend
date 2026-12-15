# Material inspection and Blender color proof (DOTS 2)

**Scope: static PREVIEW, not READY or Unity runtime equivalence.** A packed map
or a chromatic pixel isn't proof of correct lighting, material overrides, LOD,
or animation. A black or monochrome centroid is **not** permission to invent
a different material. An offline result keeps `runtime_verified=false`.

## Reproduce

Use an authorized copy of the source, Blender with Cycles CPU and private
output directories outside the source and the repository. Do not publish
source textures or development packets. The native test is bound to the WZ2
fixture. Supply a new, empty parent directory if writing examples:

```sh
cargo test --locked --offline -p gda-unity texture
cargo test --locked --offline -p gda-cli static_packet::tests
python3 -B -m unittest discover -s tests -p 'test_material_rules.py'
BLENDER="$BLENDER" python3 -B -m unittest discover -s tests -p 'test_blender_slots.py'
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 \
  --python-exit-code 91 --python tests/test_blender_material.py

mkdir "$SCRATCH/slot-input"
GDATB_TEST_SOURCE="$SOURCE_ROOT" GDATB_SLOT_EXAMPLES="$SCRATCH/slot-input" \
  cargo test --release --offline --locked -p gda-cli pinned_slot_samples \
  -- --ignored --test-threads=1
```

The optional output contains `diffuse`, `trainstation`, `nofog`, `ao-30ca66` and `ao-172012` packets.
For example, the dual-map TrainStation desk uses this exact owner/renderer:

```sh
owner=26c87d9e0218bf4d90d99005ea575f8321e5e23de8cc2c7941908a86ed64324a
renderer=600b086b067f5c55cf80e3c2f9b320fdbf4c38f3bcf83265c68abc1cabd0f686
"$CLI" static-slots "$SOURCE_ROOT" "$owner" "$renderer" "$SCRATCH/desk-packet"
```

`gdatb.manifest.v1`, profile `gdatb.static.slots.v1`, describes an ordered
array of `gdatb.material.v1` properties per material slot, an ordered set of
`gdatb.texture.v1` maps by their first appearance, and typed file hashes.
For this example the two bindings in slot 0 are:

| Property | Texture ID | Channel | Destination |
| --- | --- | --- | --- |
| `_MainTex` | `8768005333b66c73a654b1e9d02b3dc663c6bf4557e04bb674cb9634ea325830` | RGB | Base Color × `_StandaloneColor.rgb` |
| `_EmissivieTexture` | `680b67cadb10d7378b680f98a3bf2962536fe1b74e1320e644183bccf28e6bf2` | RGB | Emission Color with authored strength |

Every property has the renderer and material IDs, slot, raw shader SHA, UV
layer, source scale and offset, and sampler. Repeated material IDs remain
separate slots. Each packet binds the original payload digest and the file
digest separately. BC7 is the source format for **both** desk images; the
top mip is stored as straight-alpha sRGB PNG. The texture descriptor preserves
the integer filter and wrap codes. Only equal U/V repeat (0) or clamp (1)
with bilinear or trilinear filters (1/2) are reviewed here, at LOD zero.
Point, mirror, mixed-axis wrap and missing settings are not silently changed.
For pre-existing `static-packet` receipts only, the legacy repeat assumption
remains a limitation. Do not use them as proof of the authored sampler.

Build and check one new preview via the opt-in runner, or check existing
packets separately. The original runner without `--slots` keeps its original
single- and dual-map PNG schema and switches.

```sh
python3 -B -m adapters.blender.export_static --binary "$CLI" --blender "$BLENDER" \
  --slots "$SOURCE_ROOT" "$owner" "$renderer" "$SCRATCH/desk-preview"

blender_check() {
  "$BLENDER" -b --factory-startup --disable-autoexec --threads 1 \
    --python-exit-code 91 --python "adapters/blender/$1" -- "${@:2}"
}
p="$SCRATCH/desk-packet"
blender_check preview_static.py export "$p" "$SCRATCH/desk.blend"
blender_check preview_static.py verify "$p" "$SCRATCH/desk.blend" "$SCRATCH/desk.json"
blender_check verify_swatches.py "$p" "$SCRATCH/desk.blend"
blender_check verify_texture_pair.py "$PAIR_DIRECTORY"
```

`PAIR_DIRECTORY` is Agent 1's original directory with `pair.json` and its two
hash-matched siblings. This diagnostic compares the selected PNG and DDS
to the **same canonical PNG** at ten control coordinates, including the most
vertically asymmetric texel, negative coordinates, offsets, and exact UV
boundaries. It sets a non-identity ST, then applies `1 - V` exactly once to
the DDS path, never the mesh, and tests repeat and clamp. No DDS enters
the production material route on timing or file-format evidence alone.
The separate decoder check must also pass on **every** pixel.

## Reusing the builder

- `proof_static.check_packet(directory)` validates the full selection and
  returns a normalized `manifest`. It projects each slot into a one-slot proof
  after accounting for **all** typed references. It rejects missing or extra
  dependencies, wrong roles, hidden duplicate edges and borrowed mesh IDs.
- In Blender, use `preview_material.apply_slots(obj, manifest, directory,
  object_link=False, cache=None)` and `verify_slots(..., object_link=False)`.
  `apply` and `verify` remain aliases. Set `object_link=True` for instances of
  an already-shared mesh. Use one caller-owned cache **per open Blender file**;
  never retain Blender datablocks across factory reset or reopen.
- Material indices must equal the native `unity_submesh` face attribute.
  Geometry proof independently compares source triangle groups, UVs, normals
  and topology. A caller must not rely on the material-only API for geometry.
- Script-disabled reopen and fresh object Append verify the packed bytes,
  IDs, slots, tint, emission power, UV routing, sampling, backface policy and
  complete active node graph. `alpha_mode=NONE` is intentional for **opaque
  RGB**: skip alpha multiplication, including RGB texels with alpha zero.
  No opacity semantics are inferred.
- The bounded nearest-texel diagnostic in a receipt is not the CPU sampler.
  `verify_swatches.py` separately renders **all** triangle UV centroids
  (up to the explicit 16,384-triangle budget). It isolates the Base Color
  and Emission inputs, checks an additional brightest-texel emission control
  and a reversed face, and compares untonemapped linear EXR samples to an
  independent bilinear oracle at strict absolute RGB error **< 1e-5**.
  A positive control is not counted as a glowing face. The byte-texture
  oracle filters storage values before sRGB decoding, matching this Cycles
  CPU path; Unity lighting, mipmaps and anisotropy are not reproduced.

## Census and support

Start `"$CLI" backend "$SOURCE_ROOT" 0` in another terminal. Use its loopback
port; `PLACEMENTS` is Agent 5's gzip stream of **only** `gdatb.scene.v1`
rows. Omit the optional argument when placement evidence is unavailable.
The second command is a separate, optional QA environment with UnityPy.
It verifies the source archive and individual serialized object SHA-256
before reading the pass table. It cannot promote materials or change a rule.

```sh
python3 -B -m adapters.blender.material_census "$PORT" "$SCRATCH/census" \
  --placements "$PLACEMENTS"
"$ORACLE_PYTHON" -B -m examples.material_pilot.pass_oracle \
  "$SOURCE_ROOT" "$SCRATCH/census" "$SCRATCH/material-passes.jsonl"
```

For build `938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549`:
**953/953 material selections**, 736 serialized variants and 67 keyword
strings. Independent inspection matched 383/383 shader objects (256 raw
hashes and 1,059 serialized passes). 932 materials use 146 of these shader
hashes. The other 21 use two built-in shader references with no raw pass
evidence; they stay on hold. Disabled pass overrides: 942 empty, 11 disable
`ALWAYS`. Queue values: −1 ×922, 3000 ×15, 2011 ×9, 2048 ×4, and one each
at 2999, 3001 and 3048.

Agent 5's placement census contains 117,268 renderer rows with 117,296
ordered material references (414 distinct IDs). Two renderers have no
slots. None of the 14 three-slot or two two-slot renderers use a completely
reviewed combination, so the multi-slot proof is **synthetic** not a claim
of 16 newly recovered real objects. Two faces, different materials sharing
one packed image, per-face verification, UV scale and offset, and a real
scripts-off save/reopen/Append/CPU round trip are covered.

| Family | Material rows | Supported input, or reason for HOLD |
| --- | ---: | --- |
| WzDiffuse | 22 | 9 exact metadata candidates. 6 extra/missing maps, 6 unsupported keywords, 1 distinct raw shader under the same parsed name. |
| WzCoreWar | 16 | One reviewed material SHA; 15 unreviewed variants. Opaque base with `_StandaloneColor`; separate `_EmissivieTexture`, unit `_EmisColor`, `_EmissiveIntensity=1.7999999523162842`. |
| WzCoreWarNoFog | 4 | One reviewed material SHA and keyword set, unit emission tint, strength 6.0; three other variants remain on hold. |
| WzCoreWarAO | 9 | Two additional variants proven with UV1, AO red channel and authored exponent. Three BC7 CPU failures and four other variants remain HOLD. Never substitute UV0. |
| Standard | 11 | Six distinct raw hashes. No universal normal unpack, metallic, smoothness-to-roughness, detail or packed-channel rule. |
| Cutout / transparent | 42 / 13 | Variant-specific alpha testing, blend factors, culling, queue and animated effects require separate proofs. |
| Terrain | 28 | No inferred layer selection, splat weights, vertex color or lightmap. |
| Unlit | 56 | 14 raw hashes. No blind conversion to a generic Emission shader. |
| Other custom shaders | — | Unsupported properties, cubemaps, runtime effects or unknown passes stay on hold. |

Family labels describe independently parsed shader names, **not** routing
rules. Substring groups can overlap and must not be summed. Individual
decisions, properties, bindings, queue and pass overrides are in
`materials.jsonl`. The 13 candidates are **metadata only** (13/953, 1.36%);
940 remain HOLD for this static scope. Mesh, sampler, byte and full Blender
proofs still apply to each candidate. **0 READY** from this lane.

### Raw shader evidence

The static recipes are locked to these source digests, not filenames. The
reviewed FORWARDBASE and DEFERRED fragment programs (numbers are blob
indices) and their vertex inputs were inspected separately. No shader code
or source assets are checked in.

| Profile | Raw SHA-256 | Program evidence |
| --- | --- | --- |
| Diffuse | `75fb554d3eddaff21fc48493db5992d8dedcaab8c6386c660384d002ccdb8143` | PS 38 `ebf77407…`, 190 `67b83828…` |
| Core | `16fe9617da4d53deab56f7e0afc60afe4dc7e066e10298f3796af8a0f9dc202a` | PS 38 `a7a80dbc…`, 190 `7e18bedc…` |
| NoFog | `5abfbecfcbb3071f1418e77bca5133a4283a3cbc8b1863be1eddf278e59d0482` | PS 19 `30790596…`, 100 `7e18bedc…`. VS 0 `68fa6539…`, 92 `488d5a45…`. |
| AO | `6d92cac9f8b3fa9f858957353e10d3b364b9b6db166c49a9e3bb1d927bdcac89` | PS 38 `ff5ada70…`, 190 `01de5ebe…`. VS 0 `09690b8e…`, 182 `c445e5eb…`. |

The NoFog profile checks the serialized material digest
`c22d10c4aaecff8ae66cad8837d8568cb6298bc1c49c30679c247975630e69f1`
and exact keywords independently of Core. The two share the reviewed
deferred program but **not** the forward program. No fog, light probe,
lightmap, shadow or runtime override parity is asserted.

## Measured evidence

Local scripts-off Blender **5.3.1**, build `6dba84d904e6`; factory startup,
one CPU thread per Blender process. No source assets are distributed. The
following scripts exercised actual exported bytes, independent reopen,
fresh Append, and CPU color witnesses. These are cohorts, not disjoint sets:
the three typed examples include two of the earlier packets' owners.

| Cohort | Checked | Mesh IDs | Triangle centers | Chromatic | Largest linear RGB error (base / emission) |
| --- | ---: | ---: | ---: | ---: | --- |
| Existing diffuse controls, PNG | 32/32 | 32 | 10,761 | 10,761 | 3.751e−6 / n/a |
| Fresh TrainStation dual, PNG | 8/8 | 7 | 2,288 | 1,970 | 1.370e−7 / 8.985e−8 |
| Typed diffuse, desk and NoFog | 3/3 | 3 | 720 | 630 | 1.331e−7 / 1.809e−7 |

The dual cohort uses renderer PathIDs 9432, 9809, 9591, 9792, 9799, 9337,
9341 and 9345. This is **not** a claim to have recovered the exact historical
2,548-triangle cohort: the complete list of prior IDs was not recorded.
All eight brightest-emission controls reached 1.79999995. Only 12/2,288
real face centers emitted light. Typed NoFog had a peak control of 6 and
0/36 emitting faces, which is distinct from an absent emission map.

Elapsed process times include export + independent verification + separate
swatch checks, not source indexing, lock waits or filesystem cold starts.
For 31 timed diffuse controls, median/p95 were 2.084/2.978 s (one existing
artifact resumed and checked, excluded from timings); for all eight dual
controls, 3.209/4.004 s; for the three typed packets, 3.008/3.434 s. The
40-control sequential run peaked at 492,996 KiB child high-water RSS.
This is a functional proof, not a cold/warm speedup benchmark.

The pre-AO canonical material/pass JSONL digest (11 candidates) was
`b363abb8891ca6fda77bcd4b74d218f0612192fbd87afb918a5df060cce0028e`.
Private Blender run logs (including timings) had SHA-256
`8730585c0e3739d863a4a6a3ad0851dc068b6d9c02985b718e8cda17d1b16eb9`
(40 original-schema packets) and
`a60e82b83381baa1215f39d92611f5fc8f4851dfefad1d20138094204dfb606c`
(three typed packets). Reproduction compares fields and thresholds, not
timing-dependent ledger digests.

### DDS remains archival

Blender 5.3.1 CPU sampler controls for Agent 1's six real SDR pairs:
BC7 Linear/sRGB passed (max 0 / 1.327e−9); DXT1 sRGB and DXT5 Linear
passed (8.396e−8 / 1.491e−8) on those controls only. DXT1 Linear **failed**
(0.0039215758), DXT5 sRGB **failed** (0.0016655263). Do not relax the
1e−5 threshold, switch codecs or reinterpret alpha to hide a mismatch.
Passing a handful of coordinates does not override an independent full-frame
decoder mismatch. The packet builder still selects PNG, not DDS.

Negative tests cover differing material/texture identities, switched RGB
and emission inputs, disconnected links, muted nodes, tint, strength,
alpha, color space, UV changes, swapped material indices, extra slots,
sampler changes, and missing, altered or stale per-slot color receipts.


### Additional AO proof (requires the native secondary UV reader)

`static-slots` additionally carries a hash-bound `gdatb.uv.v1` stream in
`mesh.uv1` for the verified WzCoreWarAO cases. The vertex order is the
native one, not a second OBJ import. The digest covers little-endian
float32 UV pairs in source vertex order. After Blender expands them to
loop coordinates every loop is compared again on reopen and fresh Append.
The graph multiplies the tinted base RGB by **pow(_AO.r, _AOIntensity)**
sampled with UV1. The emission branch is independent and still uses UV0.
The shader and material raw digests, referenced texture identities, sampler,
channel and bindings must all match; AO is not inferred from the map name.

Scripts-off Blender 5.3.1 passed the package/graph/geometry checks for five
independent BC7 cases. The unchanged CPU threshold also passed for 30ca66
(222 triangles) and 172012 (two). On these 224 triangle centers the worst
linear base delta was 7.341e−7 and emission 9.541e−7. Three other cases
exceeded 1e−5 (3d5e40: 1.1200559e−5; 5228d3: 1.5066218e−5;
b39771: 1.0005392e−5). These material variants are **not admitted**.
The short IDs here are for reporting only, not for matching.

Run the AO mutation test with an authorized example from the native test:

```sh
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 --python-exit-code 91 \
  --python tests/test_blender_ao.py -- "$SCRATCH/slot-input/ao-30ca66"
```
