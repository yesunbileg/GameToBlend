# DOTS V2: map placement and standalone source evidence

This lane has two different outputs. Maps describe **where** verified renderers
were placed at the serialized state. A standalone proof describes **exactly
which source owner** one local asset represents. Neither a shared visual key
nor a scene preview proves that a separate prefab is complete. In particular
a missing parent, an unexamined component, or a clip that has not been decoded
is never evidence of absence.

## Offline reproduction

Use the [pinned source and build](DOTS_TASKS_V2.md), a fresh output directory
outside the repository and source, and the integrated V2 branch. The CLI
requires the common native index, Blender 5.3.1 and the verified material
and animation adapters. The production path is the library's
`--profile expanded --complete` command, not the diagnostics below.

```sh
export GDATB_TEST_SOURCE="$SOURCE_ROOT" GDATB_SCENE_BINARY="$BIN" BLENDER
cargo test --locked --release -p gda-cli --bin game-direct-api scene::census \
  -- --include-ignored --test-threads=1
cargo test --locked --release -p gda-cli --bin game-direct-api prefab_selector_rejects_bad_ids
cargo test --locked --release -p gda-unity --lib mesh::tests::
python3 -B -m unittest discover -s tests -p 'test_scene*.py' -v
"$BIN" scene-census "$SOURCE_ROOT" --uv1 | gzip -1n > "$RUN/census.jsonl.gz"
"$BIN" prefab-proof "$SOURCE_ROOT" > "$RUN/prefabs.json"
"$BIN" scene-proof "$SOURCE_ROOT" < "$RUN/owner-ids.txt" > "$RUN/roots.jsonl"
python3 -B -m examples.scene_pilot.replay_omissions --batch "$V1_ALL_BATCH" \
  --binary "$BIN" --source "$SOURCE_ROOT" --output "$RUN/replay"
```

`V1_ALL_BATCH` is a fresh reference `all` profile output containing
`census/summary.json` and its pinned `instances.jsonl` (or compressed stream).
The replay validates all owner positions, 721 candidate identities, and 179
distinct visual bindings. It then matches independent native scene records,
using mesh + **ordered materials and shaders**, not renderer names or mesh
alone. Every formerly deferred renderer goes to its own source request,
including repeated visual keys. The output is a native-input ledger, **not**
a Blender receipt. The CLI uses newline-delimited canonical owner IDs for
`scene-proof`; `prefab-static` and `prefab-slots` instead take
`SOURCE_ROOT OWNER_ID RENDERER_ID NEW_DIR`.

## Placement rules

- Stable IDs bind game, build, file digest, serialized member and signed
  decimal PathID. A scene is accepted only with a closed, reciprocal,
  duplicate-free renderer ancestry and externally resolved PPtrs. A renderer
  alias must match its exact owner, renderer, mesh, ordered slots, source
  offset, local transform and all ancestors before a verified packet can
  supply shared geometry.
- The static producer's candidate outcomes and metadata-only HOLDs form one
  disjoint partition. No sibling alias can rescue a rejected or unattempted
  owner. The scene phase streams one parsed member at a time and closes the
  native process before starting Blender. It spools private, hash-checked
  plans, starts with TrainStation and FiveAvenue and accounts for empty members.
  Unknown producer statuses, broken custody or Blender failures abort the
  publication. A technical failure must never become an ordinary omission.
- Mesh datablocks are shared by source mesh ID. Per-object material overrides
  use OBJECT slots; DATA assignments remain intact for other users. Slot
  order, polygon-to-submesh indices, UV0 and available UV1 are verified.
  The explicit, authored fixed level 0 is not a simulation of dynamic LOD.
  Inactive or disabled renderers remain in the ledger, never silently shown.
- A scene-native actor needs its own exact renderer, owner and Transform
  references, including external ancestry. The root is parented once without
  resetting local TRS. Rigid attachments, skin and morph stay with that actor;
  no prefab or similar name can supply a missing actor. A standalone-only
  precision offset is not inserted into a map. That placement stays HOLD.
  No retargeting, runtime root motion, alternate transitions or new keys.
- After relocating the file, scripts-off reopen and a fresh Collection Append
  recheck actual objects, pivots, packed images, slots, vertex positions and
  independent double-precision source world matrices. Actor playback uses the
  original takes and source instants; every surface is checked with authored
  inverse binds, weights, normals and UVs. All checked take slots must still
  exist. Only the primary take is active on delivery.
- Each partial map is at most PREVIEW: omitted renderers, runtime state,
  lightmaps, scripts, lighting, sky and dynamic LOD remain unverified. The
  public outputs are `Reports/scene-census.json`,
  `Reports/scene-placements.jsonl.gz` and individual library collection proofs.
  The ledger contains exactly one disposition per renderer, including source
  owner and renderer paths, active/enabled and LOD fields, variant when
  admitted, and a reason when omitted. Global repeated links count placements
  minus unique visual or actor-surface IDs; do not add map-local unique counts.

## Static hierarchy boundaries

`game_direct_api.scene_hierarchy` checks a fresh native source witness against
the requested owner, MeshRenderer, mesh and ordered material IDs. It accounts
for raw component slots, including null or unrecognized links, and includes
hashes for the source GameObject, Transform, renderer, mesh and each readable
component. The source family is traversed both up and down; incomplete or
misbound nodes do not prove a leaf. Object-local qualification rejects a
required parent, any omitted children, inherited animation, scripts, other
components, LOD, batch, probe, lightmap or vertex overrides. Typed raw mesh
fields must prove all skin and blend-shape counts zero, no packed channels
and a one-to-one slot layout. The V2 verifier never promotes a worker itself.

The independent prefab scan is restricted to non-scene MeshRenderers using
the pinned WzDiffuse shader. It does not reinterpret scene placements as
standalone exports. For a selected independent leaf, the source packet retains
the full child array, explicit active ancestry and signed source TRS; it is
not normalized to an identity transform. A null authored `_MainTex` is a
separate HOLD, never a white fallback. The material worker and library still
need to prove the exact shader, pixels, color, editable Blender result and
independent isolated checks before considering release.

## Isolated hierarchy results

A new native traversal indexed 21,055 non-scene class-23 objects: 24
non-single-slot renderers, 1 unresolved material, 20,883 other shader
bindings and 147 matching diffuse bindings. Of the 147, 117 required
additional or unsupported components. Of the remaining 30, 19 were not
isolated active roots. All 11 accepted for inspection had parentless,
childless source Transforms.

Ten roots had an explicitly null main texture, so they were held.
The only root passing this **hierarchy** gate had the following exact IDs:

| Role | ID |
|---|---|
| GameObject | `3d291e28bde3ba6db449e989603d5aba37a35b5bbcfdfa0f0673e4399898cd3e` |
| MeshRenderer | `ffae5b568446843f52744b9f3bb3e400136ec1040a056a8ca64e0f5b7413ce24` |
| Transform | `aced466a88fd5ee6cffa2ac0bbfe6c59d3d239123e505e7e05da403e4121626a` |
| Mesh | `7bc29967fad3c4b1251509471bdca2da3c4fe45076dbc4e101c7f399b62bcfaa` |
| Material | `fb4dd766b7702a9fe25f27cd1568d29aae763ccf1fc16cd49a21d031741ee868` |

Its source has 178 vertices, one submesh, a 2048² DXT1 image and zero
nonempty skin, blend-shape or packed channels. Transform PathID
`773519921946045053` has position `[-0.,0.,0.]`, quaternion XYZW
`[2.1855694143368964e-8,0.,-0.,1.]`, scale `[1.,1.,1.]`. This is
not the identity quaternion. The 11-root dictionary digest from the lane's
private compact JSON plus trailing newline was
`ecd8211ae4c99b77c70d25c275ec6f6174652fbe0ce52b1abe7620bd809554ed`;
the reviewed root's canonical witness digest was
`ae5f9aecb7ff99f4c1bcdac95bbf79c8b9cbb70d5a7e9602df2bb623c0927c3f`.
The source proof only supplies metadata; count a Blender artifact only
when the separate producer and library receipts exist.

## Reproduced source baseline

Target build `938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549`.
The direct native selection of 721 V1 instance aliases was rejoined to all
50 serialized members. Its `all`-profile instance stream SHA-256 was
`2a4a8d61113dd11860c909db6aa8143e13790000f1229e2a03d8e4f17ddb2ab7`.
The independent census traversal and alias audit took 45.311 seconds
(258,084 KiB peak RSS, compressed census already written). This is **not**
the time to generate the census, run Blender, or publish the library.

- All 117,268 renderer references are accounted for: 117,260 resolved,
  8 missing, 0 repeated and 0 orphaned. Pivots are distinct Transforms in
  the renderer-to-root closure, not all Transforms present in the game.
- 283/283 external entries resolved. 6,435 enabled lights, 112 non-null
  lightmap references and one skybox reference are source evidence, not
  assertions of Blender lighting parity. `level0` has an enabled light;
  `level1` has a skybox. Neither contains a renderer.
- Strict checks exclude enabled LOD groups. The next column admits exact
  fixed ordinal 0. V1 key matches additionally require a matching visual
  tuple from the 179 V1 variants; this tests a **candidate**, not standalone
  eligibility, successful rendering or release. Expanded eligibility uses
  the separate, larger cohort described below. The columns overlap.

| Member | Renderers | Pivots | Missing | Inactive/disabled | Strict | With fixed LOD0 | V1 key matches | Expanded eligible |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BuildPlayer-TrainStation | 1762 | 2309 | 0 | 156 | 315 | 383 | 372 | 376 |
| BuildPlayer-FiveAvenue | 6456 | 7205 | 0 | 1932 | 342 | 370 | 238 | 370 |
| BuildPlayer-AbandonedFactory | 3230 | 4235 | 3 | 558 | 463 | 495 | 134 | 495 |
| BuildPlayer-AceHome | 1553 | 1850 | 0 | 41 | 567 | 727 | 63 | 727 |
| BuildPlayer-Airport | 2181 | 2813 | 0 | 306 | 476 | 607 | 162 | 606 |
| BuildPlayer-BanditsShelter | 1619 | 1957 | 0 | 97 | 499 | 693 | 97 | 693 |
| BuildPlayer-BioSec4 | 5096 | 6087 | 0 | 399 | 310 | 317 | 117 | 311 |
| BuildPlayer-BioSecFront | 2376 | 2898 | 0 | 88 | 77 | 77 | 28 | 77 |
| BuildPlayer-BioSecIn | 2018 | 2425 | 0 | 118 | 184 | 184 | 34 | 180 |
| BuildPlayer-BioSecIn2 | 5346 | 6306 | 0 | 224 | 380 | 392 | 166 | 392 |
| BuildPlayer-BioSecIn3 | 5631 | 6738 | 0 | 208 | 330 | 357 | 172 | 350 |
| BuildPlayer-Castle | 4397 | 4920 | 0 | 383 | 356 | 395 | 188 | 393 |
| BuildPlayer-Cemetery | 1876 | 2353 | 0 | 176 | 161 | 192 | 110 | 192 |
| BuildPlayer-Church | 2137 | 2593 | 0 | 171 | 410 | 443 | 140 | 429 |
| BuildPlayer-CityOfSun | 2225 | 2953 | 1 | 152 | 487 | 612 | 175 | 543 |
| BuildPlayer-Dam | 2671 | 3156 | 0 | 215 | 517 | 549 | 235 | 541 |
| BuildPlayer-DeadZone | 2123 | 2408 | 0 | 213 | 433 | 433 | 185 | 419 |
| BuildPlayer-Desert | 1744 | 2217 | 0 | 158 | 122 | 150 | 86 | 149 |
| BuildPlayer-DestroyedFactory | 1422 | 1730 | 0 | 41 | 184 | 278 | 74 | 277 |
| BuildPlayer-EastSide | 3105 | 3507 | 1 | 837 | 163 | 191 | 116 | 191 |
| BuildPlayer-FieldsOfSolarPanels | 1628 | 2015 | 0 | 105 | 470 | 553 | 385 | 545 |
| BuildPlayer-Forest | 4 | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| BuildPlayer-GasStation | 1519 | 1806 | 0 | 73 | 415 | 549 | 58 | 549 |
| BuildPlayer-GrindCity | 1423 | 1833 | 0 | 75 | 324 | 547 | 48 | 592 |
| BuildPlayer-MilitaryBase | 1475 | 1705 | 0 | 125 | 119 | 121 | 54 | 120 |
| BuildPlayer-MountainHotel | 2789 | 3041 | 0 | 122 | 624 | 631 | 196 | 631 |
| BuildPlayer-NormanFarm | 1538 | 1888 | 0 | 130 | 339 | 382 | 110 | 382 |
| BuildPlayer-Northtown | 2654 | 3939 | 2 | 566 | 433 | 446 | 145 | 444 |
| BuildPlayer-NuclearPowerPlant | 2022 | 2464 | 0 | 158 | 151 | 168 | 91 | 168 |
| BuildPlayer-OldHouse | 1966 | 2677 | 0 | 291 | 368 | 659 | 71 | 659 |
| BuildPlayer-OldWoodlands | 844 | 1076 | 0 | 87 | 125 | 216 | 5 | 217 |
| BuildPlayer-Prison | 3157 | 3475 | 0 | 83 | 311 | 359 | 199 | 359 |
| BuildPlayer-Quarry | 2202 | 2837 | 0 | 213 | 385 | 500 | 105 | 500 |
| BuildPlayer-RadioTower | 1665 | 2000 | 0 | 75 | 80 | 80 | 60 | 80 |
| BuildPlayer-RoadCityOfSun | 532 | 742 | 0 | 9 | 80 | 194 | 150 | 194 |
| BuildPlayer-RoadNorthtown | 1470 | 1632 | 0 | 44 | 76 | 88 | 61 | 88 |
| BuildPlayer-RoadSpringfield | 1380 | 1719 | 0 | 31 | 347 | 487 | 14 | 487 |
| BuildPlayer-RoadWoodlands | 1940 | 2438 | 0 | 213 | 388 | 614 | 21 | 614 |
| BuildPlayer-Sewers | 6220 | 7422 | 0 | 652 | 226 | 246 | 114 | 238 |
| BuildPlayer-Shelter | 4304 | 4983 | 0 | 422 | 505 | 513 | 142 | 497 |
| BuildPlayer-ShootingRange | 1826 | 2282 | 0 | 53 | 365 | 596 | 77 | 592 |
| BuildPlayer-SpaceCenter | 4133 | 4445 | 0 | 109 | 555 | 555 | 165 | 502 |
| BuildPlayer-Springfield | 2639 | 3355 | 1 | 182 | 669 | 687 | 114 | 687 |
| BuildPlayer-TransportShip | 1982 | 2314 | 0 | 161 | 298 | 304 | 131 | 304 |
| BuildPlayer-Tunnel | 3563 | 4120 | 0 | 174 | 230 | 246 | 116 | 246 |
| BuildPlayer-Void | 5 | 8 | 0 | 0 | 0 | 0 | 0 | 0 |
| BuildPlayer-WinterForest | 2406 | 2870 | 0 | 211 | 131 | 138 | 107 | 138 |
| BuildPlayer-Woodlands | 1014 | 1324 | 0 | 33 | 98 | 98 | 6 | 98 |
| level0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| level1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **117,268** | **141,080** | **8** | **10,870** | **14,888** | **17,822** | **5,637** | **17,642** |

Six inactive class-137 renderers have a null mesh PPtr `(0,0)`. Two active
owners have disabled class-23 renderers with a bound mesh
`(2,-7316900420459520231)` and zero authored material slots. These eight
source gaps stay HOLD; a neighboring renderer cannot supply them.

| Member | GameObject | Renderer | Renderer ID | Cause |
|---|---:|---:|---|---|
| BuildPlayer-AbandonedFactory | 4793 | 31891 | `4cb3a61065520e3e42edceece59a2ee51cd5c5a7ace6e90bf3f14c68a6ec712e` | null mesh |
| BuildPlayer-AbandonedFactory | 5217 | 31900 | `95c5aa72d0b88a75d1e858fed97472ecb1cf9ff4fe594741b1b54b6ab11fe81e` | null mesh |
| BuildPlayer-AbandonedFactory | 5235 | 31902 | `fff88faa3d74d485c508bcff13aca41ad7d20b56078de8859c845c31a1884e61` | null mesh |
| BuildPlayer-CityOfSun | 6733 | 22844 | `2dc30acf3a876d381d7d1901d7063266dabc430aca537c87df9784a328d27df4` | null mesh |
| BuildPlayer-EastSide | 1569 | 11827 | `ba63550ba742cb029887483d845437a418666f3fa12cb79035855cfb995828de` | empty slots |
| BuildPlayer-Northtown | 8016 | 29590 | `79d3faf815c6d3d962d1b6fb5b9ab5342e9440069ddc064df5c95dc42aac8cff` | null mesh |
| BuildPlayer-Northtown | 9729 | 29640 | `5cf0f5dbb736b2f6d14ff679b212eab043080a18a8a2484c2d2d9e59764feeba` | null mesh |
| BuildPlayer-Springfield | 1261 | 14032 | `c56317c991a4597923ad235d9f9d76035877329f477dd545136dfed78e326fd5` | empty slots |

The 32 legacy WzDiffuse **scene** representatives were independently
reread in 17.889 seconds (native peak 2,827,440 KiB). All 32 require
external parents and have unreviewed script components in the chain.
Overlapping blockers: 17 have authored lightmap indices, 7 have additional
owner components, 6 have an Animator or Animation component, and 4 omit
descendants in an object-local export. **0/32** passed the independent
source hierarchy gate. No scene row inherits the separate prefab's proof.

The real prefab's normal and ordered-slot packets independently returned
the same signed root and the same eight-object selection, SHA-256
`838a8eb62f1d824b7f2fdadc9b16202c8f0d620c3bec74ba3e971c898d0852af`.
The legacy manifest SHA-256 was
`477bdb9072d5be806c532d32d040f400c048f1f51703df2673c6d597ac575b6a`;
the typed one was
`11eb3c3386c6d536ef8e613734d31a33134157db5477c6efa5469fc5238ffa36`.
Both passed the independent static packet and hierarchy readers. These
checks alone do not certify color, Blender publication, or READY.

### Historical budget omissions: direct replay

We repeated **each** request, not just a representative per mesh. In
58.372 seconds (peak native child RSS 2,857,392 KiB), the baseline native
worker answered all 143 requests. On FiveAvenue all 132 returned checked
`STATIC_INPUT` (53 distinct visual tuples). On TrainStation 11 returned
`HOLD` (4 tuples). No preview was inferred from a source packet.
The 143-row compact diagnostic SHA-256 was
`644f55dea20488a3eef2f665adacef1c67239148a95d7ef8c9f90e457a2f33ee`.

The mesh gate reported “one nonempty submesh per slot, normals and UV0
required”; that combined rejection does not identify a specific missing
channel. The texture gate reported “unsupported or duplicate texture
binding”. These are **legacy-profile** outcomes. The V2 ordered-slot
worker tests supplemental material bindings independently; do not
subtract these 11 again when counting V2 omissions.

| GameObject | Renderer | Renderer ID | Material prefix | Legacy blocker |
|---:|---:|---|---|---|
| 2549 | 10959 | `8109e1dd284349aef7567f63127e16251d68ac3cb359af2af25e8573bb50e70e` | `43e07b28` | mesh gate |
| 2551 | 10960 | `0755cb08ed3b6ea3adc62fa9efa70b4d12c33f1c927eb9f2bd755a1fad1ac9c2` | `43e07b28` | mesh gate |
| 2753 | 10865 | `b266ac4de46a52230d3fb91a0f409fc3ef91eff0707a97def7f88165507a33ed` | `43e07b28` | mesh gate |
| 2754 | 10866 | `dcbb33b56b8b851bb29984a074fa04760ba48ae95f85669fd699419635bd9653` | `43e07b28` | mesh gate |
| 3357 | 10593 | `636ac9c2bbf0fb0f9852af7df497fcac0e745b927261b517d7f67907e654e233` | `500ec7db` | texture gate |
| 3358 | 10592 | `ab7122a0ee97ab43c10033990c4b6ad0dd10b6f2d030c5c3f82ac497fc6f2af0` | `500ec7db` | texture gate |
| 3359 | 10595 | `728842e287cdfee953a816be072f37dec970a99bab94b6d8588b9f10603fde2d` | `500ec7db` | texture gate |
| 3360 | 10594 | `86ee8c47045aeb0e3b4835258c9082d4fd31515f41ae74a1596e456297642cb6` | `500ec7db` | texture gate |
| 4052 | 10999 | `e5191507c989f9e6b81065bc45c6ebc3ce6d1c966874fb04ba0b8b5be33997af` | `60517e29` | texture gate |
| 4053 | 10998 | `fda87857034f6deafc32a52836f62f23dde690dc25cf110e0df46857f3746a39` | `60517e29` | texture gate |
| 4056 | 11002 | `662caf4103347ebd662e632d1fd3467663e19c6cc42cba28550d0797ea391f88` | `60517e29` | texture gate |

### Scope of tests

The focused Rust release suite ran 9 tests (5 census including the
opt-in native discovery, 1 prefab selector and 3 mesh prefix tests), all
passing. The Python scene suite ran **41/41**, no skips, 85.532 seconds
with the native executable and Blender 5.3.1. This includes the selected
TrainStation subtree at Transform `4866`, not the entire map. Both
relocated scripts-off readbacks saw 4 renderers, 10 pivots, 3 shared
mesh datablocks, 2 packed texture references, 2,305 placed vertices,
1,276 placed triangles, 3,828 UV0 loops and 1,518 UV1 loops.
The positive editable Append succeeded; the same diagnostic artifact
failed independent Append with a changed parent, changed instance,
changed mesh, missing material slot, or repeated renderer. That temporary
test artifact was not a library publication.

## Expanded joins and Blender diagnostics

The expanded eligibility column above refers to a frozen, sealed one-job
pilot with supplemental AO, NoFog and tint enabled. Its worker summary
digest was `049883df2281e9f230c9fd67af77f0cf420219e9a6b4aed246fb9774a2ba7031`.
The source reader matched all 36,493 candidate owners and their ordered
Transform chains plus 80,775 metadata HOLDs against the independently
emitted scene stream. The join and actor matching took 63.667 seconds,
404,604 KiB peak RSS, excluding census generation, Blender and publication.

| Scope | Upstream links | Structurally eligible | Eligible variants | Eligible meshes | Members |
|---|---:|---:|---:|---:|---:|
| Expanded base | 33,472 | 17,235 | 928 | 927 | 46 |
| Extra AO and NoFog | 51 | 46 | 46 | 46 | 2 |
| Extra reviewed tint | 2,970 | 361 | 27 | 27 | 10 |
| Union | 36,493 | 17,642 | 1,001 | 1,000 | 46 |

These are **upper bounds for this cohort**, not exports. The union has
16,641 repeated links by variant. Members overlap, and the 1,001 variants
are globally distinct rather than the sum of members' distinct counts.
The bounded pilot's plan had exactly one eligible, verified static link
in Sewers plus four separate actor surfaces in Springfield. It had 99,622
placement HOLDs and 17,641 NOT_RUN_BUDGET. No failed or unattempted
variant was borrowed from a visual match. The final production ledger
is authoritative for a separate full run.

We also ran raw packet diagnostics, independently of the one-job pilot.
The following rows are **different bounded previews**, not a single
library or complete map set. All four passed Blender 5.3.1
`--factory-startup --disable-autoexec`, relocation, reopen and fresh
Collection Append. The same world checks ran on each readback.

| Member | Selected/total | Pivots | Meshes | Materials | Texture IDs / datablocks | Max world error | Blender seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| Springfield | 32/2,639 | 76 | 5 | 3 | 3 / 5 | 8.307e-6 | 53.606 |
| GrindCity | 5/1,423 | 24 | 5 | 5 | 7 / 7 | 1.631e-6 | 11.217 |
| TrainStation | 4/1,762 | 9 | 1 | 1 | 2 / 2 | 1.944e-7 | 6.823 |
| FiveAvenue | 2/6,456 | 13 | 1 | 2 | 3 / 3 | 1.089e-8 | 7.680 |

- **Springfield** used 28 instances of one static source tuple plus a
  scene-native rig attached once to its source chain (four surfaces, 39
  actor pivots, 18 authored takes). Each readback evaluated all 2,790
  supplied source instants and 22,967,280 actor vertices. Peak actor pose
  error was 7.653e-6, peak corner normal error 4.489e-8. One placement was
  original fixed LOD0. The collection is labeled `Animated`, not `Static`.
- **GrindCity** used five verified AO packets. All 14,661 loops had their
  authored UV0 and UV1 checked, with 8,680 placed vertices.
- **TrainStation** repeated the eleven legacy HOLDs through the V2 ordered
  worker. Four instances of `500ec7db…` passed the typed source gate
  and reopened using the same mesh. Three `60517e29…` remained unreviewed;
  four `43e07b28…` failed the combined mesh gate. This is in addition to,
  not a repeat count of, the four-placement legacy subtree diagnostic.
- **FiveAvenue** used the only structurally projectable mixed-material
  pair found by checking all four duplicate-mesh keys in this cohort.
  Renderers `9eab62d123923955ad0e576637f1fe5e4f1cb0e6f6034ea8ec4af353c0fc0067`
  and `40abc51692de89028604cef64a99c55e8bde9230db7c392e47b4ce0b4ee4f30e`
  share mesh `0eff19898ec2c86707d2d08eec9e2a3ac57fb522cfded2cb491a92220e3b9402`.
  Their two distinct material IDs remained intact through one DATA and
  one OBJECT material link, not copied geometry.

Two more scene actors were tested unshifted, each under all six real
parent pivots. Their standalone files use a documented precision offset;
no such workaround was introduced in maps. Both failed direct world-space
skinning validation at the existing 2e-5 absolute gate, so **their map
placements only** remain HOLD with reason
`scene_world_precision_requires_standalone_offset`.

| Member | Renderer ID | Observed error |
|---|---|---:|
| MountainHotel | `5b49a70c487882468a4d692adcfe2ce0c3ea1de007eabd475794864cb9f841b5` | 3.341595804e-5 |
| SpaceCenter | `c505c914c297721c3ddceecc505af78c6030ffc5258ca064382aad5a813636d9` | 2.025288195e-5 |

A detached integration check on the **Springfield, GrindCity and
TrainStation** diagnostic files passed all three: changed mount namespace,
actual access denials for source, review, cache and staging, scripts-off
reopen, fresh Append, editable copy, save and reopen. It rejected three
altered Springfield receipts (clip set, active state, fixed LOD). Neither
this nor partial lighting and motion coverage makes these maps READY.

### Detached packed-image roles

The V2 map verifier does not count Blender image datablocks as unique
source textures. It verifies the packed digest, color space and alpha
interpretation of each distinct role, and checks the actual texture nodes
of every used material, including OBJECT-linked overrides. The same
source ID may supply both static `NONE` and actor `CHANNEL_PACKED`
images; their encoded payloads must agree. Duplicate roles, unused
datablocks, a wrong material link or a silently replaced byte fail the
gate. V1 reports without a V2 exchange retain the old library path.

We regenerated Springfield from the same bound plan and packet hashes.
Readback yielded **three** texture IDs, each with the expected actor
role, and two also with static roles (five image datablocks). Their
payload digests and maximum world error matched the first generation.
The new file's SHA-256 was
`c8b13aed5ba6fc11dbba0fe5bd939d24c95ea896f678e47b78bec3b480d4d51c`.
Reopen, Append, isolated editing, save/reopen and four isolated negative
checks took 62.473 seconds including generation. A removed role,
changed alpha mode, changed color space and changed digest each failed
the role check independently. Four new pure tests passed (42 pure
scene tests; the three native opt-ins are counted separately above).
