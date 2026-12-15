# Scene census and projection evidence

Source revision `7434ed26b262e759e3f68fed759dfc77f2ca73c0`, 77/77 source
files matched, native build ID `938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549`.
All 50 serialized scene members inspected: 117,268 renderer owners, 141,080
distinct Transform nodes in their parent closure. Zero duplicate renderers,
unowned renderers or orphan LOD references. All 283 external entries
resolved. Six renderers lack a mesh, two lack a material. These are missing
dependencies in the authored data, not eight broken exports.

There are 9,258 LOD groups, 6,436 lights (6,435 enabled), 257 light-probe
groups, 2 reflection probes, 50 lightmap settings, 112 non-null lightmap
texture references and 1 non-null skybox material reference. No missing
non-null lighting references. No dedicated Terrain, Tree, BillboardRenderer
or nested PrefabInstance class was counted; this does not imply no foliage,
terrain meshes or authored prefab history. No gameplay or lighting simulation.

**Ledger:** 14,888 strict metadata candidates / 993 exact variants. With
explicit authored LOD 0: 17,822 / 1,012. Cross-checking 147 station + 32
diffuse native packets found 149 matching LOD-0-inclusive variants across
46 scenes, 5,637 placements (strict: 4,698 placements). This is a join, not
5,637 exports. One exact scene rig descriptor matched in Springfield; three
prefab examples were not used to guess scene instances.

**How to read:** Resolved and Missing partition renderer rows. Inactive
includes disabled renderers. Unsupported means at least one structural or
feature restriction besides missing/disabled; counts overlap. Strict and
+LOD0 are *placements matched to these particular packets*, not all
possible variants and not additive. Every complete map remains HOLD.

| Serialized member | Rows | Resolved | Missing | Duplicate | Inactive | Unsupported | Strict | +LOD0 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BuildPlayer-AbandonedFactory | 3230 | 3227 | 3 | 0 | 558 | 2632 | 104 | 134 |
| BuildPlayer-AceHome | 1553 | 1553 | 0 | 0 | 41 | 923 | 28 | 63 |
| BuildPlayer-Airport | 2181 | 2181 | 0 | 0 | 306 | 1604 | 161 | 162 |
| BuildPlayer-BanditsShelter | 1619 | 1619 | 0 | 0 | 97 | 1038 | 32 | 97 |
| BuildPlayer-BioSec4 | 5096 | 5096 | 0 | 0 | 399 | 4469 | 110 | 117 |
| BuildPlayer-BioSecFront | 2376 | 2376 | 0 | 0 | 88 | 2235 | 28 | 28 |
| BuildPlayer-BioSecIn | 2018 | 2018 | 0 | 0 | 118 | 1675 | 34 | 34 |
| BuildPlayer-BioSecIn2 | 5346 | 5346 | 0 | 0 | 224 | 4489 | 154 | 166 |
| BuildPlayer-BioSecIn3 | 5631 | 5631 | 0 | 0 | 208 | 5003 | 172 | 172 |
| BuildPlayer-Castle | 4397 | 4397 | 0 | 0 | 383 | 3794 | 149 | 188 |
| BuildPlayer-Cemetery | 1876 | 1876 | 0 | 0 | 176 | 1641 | 79 | 110 |
| BuildPlayer-Church | 2137 | 2137 | 0 | 0 | 171 | 1653 | 108 | 140 |
| BuildPlayer-CityOfSun | 2225 | 2224 | 1 | 0 | 152 | 1652 | 124 | 175 |
| BuildPlayer-Dam | 2671 | 2671 | 0 | 0 | 215 | 2092 | 203 | 235 |
| BuildPlayer-DeadZone | 2123 | 2123 | 0 | 0 | 213 | 1510 | 185 | 185 |
| BuildPlayer-Desert | 1744 | 1744 | 0 | 0 | 158 | 1525 | 60 | 86 |
| BuildPlayer-DestroyedFactory | 1422 | 1422 | 0 | 0 | 41 | 1190 | 68 | 74 |
| BuildPlayer-EastSide | 3105 | 3104 | 1 | 0 | 837 | 2737 | 88 | 116 |
| BuildPlayer-FieldsOfSolarPanels | 1628 | 1628 | 0 | 0 | 105 | 1091 | 302 | 385 |
| BuildPlayer-FiveAvenue | 6456 | 6456 | 0 | 0 | 1932 | 5687 | 210 | 238 |
| BuildPlayer-Forest | 4 | 4 | 0 | 0 | 0 | 1 | 0 | 0 |
| BuildPlayer-GasStation | 1519 | 1519 | 0 | 0 | 73 | 1066 | 46 | 58 |
| BuildPlayer-GrindCity | 1423 | 1423 | 0 | 0 | 75 | 1029 | 47 | 48 |
| BuildPlayer-MilitaryBase | 1475 | 1475 | 0 | 0 | 125 | 1077 | 52 | 54 |
| BuildPlayer-MountainHotel | 2789 | 2789 | 0 | 0 | 122 | 2013 | 189 | 196 |
| BuildPlayer-NormanFarm | 1538 | 1538 | 0 | 0 | 130 | 1095 | 110 | 110 |
| BuildPlayer-Northtown | 2654 | 2652 | 2 | 0 | 566 | 2036 | 132 | 145 |
| BuildPlayer-NuclearPowerPlant | 2022 | 2022 | 0 | 0 | 158 | 1732 | 87 | 91 |
| BuildPlayer-OldHouse | 1966 | 1966 | 0 | 0 | 291 | 1583 | 38 | 71 |
| BuildPlayer-OldWoodlands | 844 | 844 | 0 | 0 | 87 | 696 | 5 | 5 |
| BuildPlayer-Prison | 3157 | 3157 | 0 | 0 | 83 | 2747 | 151 | 199 |
| BuildPlayer-Quarry | 2202 | 2202 | 0 | 0 | 213 | 1643 | 102 | 105 |
| BuildPlayer-RadioTower | 1665 | 1665 | 0 | 0 | 75 | 1547 | 60 | 60 |
| BuildPlayer-RoadCityOfSun | 532 | 532 | 0 | 0 | 9 | 442 | 39 | 150 |
| BuildPlayer-RoadNorthtown | 1470 | 1470 | 0 | 0 | 44 | 1333 | 49 | 61 |
| BuildPlayer-RoadSpringfield | 1380 | 1380 | 0 | 0 | 31 | 992 | 14 | 14 |
| BuildPlayer-RoadWoodlands | 1940 | 1940 | 0 | 0 | 213 | 1529 | 15 | 21 |
| BuildPlayer-Sewers | 6220 | 6220 | 0 | 0 | 652 | 5670 | 94 | 114 |
| BuildPlayer-Shelter | 4304 | 4304 | 0 | 0 | 422 | 3658 | 134 | 142 |
| BuildPlayer-ShootingRange | 1826 | 1826 | 0 | 0 | 53 | 1416 | 38 | 77 |
| BuildPlayer-SpaceCenter | 4133 | 4133 | 0 | 0 | 109 | 3394 | 165 | 165 |
| BuildPlayer-Springfield | 2639 | 2638 | 1 | 0 | 182 | 1841 | 96 | 114 |
| BuildPlayer-TrainStation | 1762 | 1762 | 0 | 0 | 156 | 1374 | 304 | 372 |
| BuildPlayer-TransportShip | 1982 | 1982 | 0 | 0 | 161 | 1606 | 126 | 131 |
| BuildPlayer-Tunnel | 3563 | 3563 | 0 | 0 | 174 | 3217 | 100 | 116 |
| BuildPlayer-Void | 5 | 5 | 0 | 0 | 0 | 5 | 0 | 0 |
| BuildPlayer-WinterForest | 2406 | 2406 | 0 | 0 | 211 | 2116 | 100 | 107 |
| BuildPlayer-Woodlands | 1014 | 1014 | 0 | 0 | 33 | 879 | 6 | 6 |
| level0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| level1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Total | 117268 | 117260 | 8 | 0 | 10870 | 96377 | 4698 | 5637 |

## TrainStation evidence

Independent UnityPy 1.25.4 comparison of the native UV-enabled ledger passed:
1,762 renderer bindings, 2,309 Transform owners/parents and exact local TRS,
265 LOD levels, 7 external entries, 74 enabled lights, skybox and lightmap
references. All 449 authored mesh layouts compared; 170 have UV1. All 301,637
UV1 pairs matched as exact float32 bytes. No unsupported UV1 layout here.

Blender 5.3.1, headless factory startup, scripts disabled, one thread.
All counts below are placed data verified **both** after relocation/reopen
and fresh Collection Append. UV counts are corner pairs across placed meshes.
No scene is promoted to READY. The scopes overlap. Time is elapsed
seconds from the existing native ledger through packet validation, build,
verification and receipt, excluding time queued on the common build lock.
Peak KiB is the largest child RSS, not total process-group memory.

| Scope | Included / selected | Mesh IDs | Pivots | Vertices | Triangles | UV0 / UV1 | Images | Max world error | Bytes | Seconds | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Block6 T4866 | 4 / 4 | 3 | 10 | 2305 | 1276 | 3828 / 1518 | 2 | 2.6866e-06 | 993798 | 7.462 | 601060 |
| Block6 T4782 | 14 / 59 | 12 | 24 | 10539 | 5934 | 17802 / 6120 | 2 | 2.6866e-06 | 1146355 | 7.757 | 611524 |
| Member + LOD0 | 372 / 1762 | 117 | 630 | 312402 | 182236 | 546708 / 81423 | 2 | 5.8994e-06 | 2855048 | 19.752 | 754528 |

- Block6 T4866: `b2105bcc0a043ac4afd4fc97db9bfc3a46740e081c4b7ce603d45cb71c9cea8e` (all four static renderers in this subtree).
- Block6 T4782: `b48db35a1696aa20515a0bac642df4d310a70ef52c1f0337fc9bc534c470eae5` (HOLD: 45)
- Member + LOD0: `26d35ccf6789c92b95b3058f00c5d8e83a3e8975d5acb4563728489bf133008e` (HOLD: 1379, NOT_RUN_BUDGET: 11)

These byte hashes pin the measured files, not a bit-identical output guarantee.
One initial uncompressed census piped to gzip took 22.148 s (40,026,271
compressed bytes). This is not a 10-run warm-cache benchmark or proof of a
speedup. See [how to reproduce](dots-scenes.md).

## Reading the measured TrainStation result

For all three witnesses, the exact source ledger was generated with `--uv1`.
A partial projection was assembled using only private checked native packets
for 147 TrainStation and 32 diffuse candidates. To reproduce the largest scope,
use a new destination, remove `--root` from the quick example and add:

```bash
--packet-root "$STATION_PACKETS" --packet-root "$DIFFUSE_PACKETS" --shared-only --lod-level 0
```

The 372 projected rows are 21.11% of the 1,762 renderer placements, not
372 assets or 372 complete levels. There is one source material, no alternate
material override in this subset and 117 distinct mesh datablocks. All 372
have MonoBehaviour ancestry. No live game state is implied. Of 1,390
omissions, 1,379 are structural or route HOLDs and 11 absent from the
supplied packets are NOT_RUN_BUDGET. In the independent material census
these 11 correspond to seven placements using two unreviewed core materials
and four using one material with missing/extra/aliased texture dependencies.
Adding a higher budget alone does not prove any of those eligible.

The full opt-in regression suite in this lane passed 15/15 in 60.647 s with
the native worker (no supplied packets), including the Block6 T4866 source
checks and the relocated Blender Collection check. Rust focused geometry
2/2 and native scene census 2/2 passed. These are not project-wide counts.

### Separate animated attachment check

The scene audit also checks full rig descriptors supplied via `--rig-file`.
For Springfield, the authored skinned body and three rigid attachments
matched all four renderer/owner/mesh/material IDs and exact TRS across
twelve distinct scene Transform nodes, plus five external parents.
The archived source pose is checked before animation. No extra offset,
name matching, animation retargeting or insertion into the static map.
A further 16/16 synthetic run includes three additional tests beyond
the earlier 13 synthetic and two opt-in tests. It checks actor attachment
failures, missing mesh/material rows, and conflicting external/local IDs.
