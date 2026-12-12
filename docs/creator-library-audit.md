# GameToBlend creator library audit

11–12 December 2026 UTC · GameToBlend `2b82ac7` · [Source `7434ed2`](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0/mognol) · [Repair plan](creator-library-plan.md)

**Start with the prefab that owns the material.** On this Unity build, every model candidate without a preview warning came from a source FBX with a Standard material and zero Texture2D dependencies. For 1,531 of those 2,242 candidates, another root with the same set of mesh IDs carries textures. The library can present the untextured model as READY and put the textured prefab in PREVIEW under the same name. That happened with Corn, Pumpkin and Tomato.

**A second failure happens inside a textured prefab.** The saved snow terrain contains a 1,024 × 1,024 secondary image with no path to the material output. The converter keeps it for editing because the shader's layer equation and UV selection are unknown. Blender 5.3.1 resolved a separate Corn normals failure. Both material issues remain on that version.

## Findings from the supplied Unity build

I indexed `Source/mognol` in two modes, exercised the image decoder across the admitted inputs and built a targeted sample in Blender. The test used the data files only. I did not run the game or change either project's application code. No matched Unity reference render was available, so the visual fidelity of the custom shaders remains open.

The scan covered 784,682,521 bytes across 74 native files and three resources, with Unity 2019.4.11f1 and 2019.4.26f1 metadata. Of 65 bundle inputs, 48 received `unsupported_unity_streamed_scene` because the loader could not separate scene and ordinary data. Their object tables list 203 Texture2D, 223 Material and 1,025 Mesh entries. Those counts may include duplicates. I left these inputs out of the conversion and decode totals. Both indexes reported zero extraction errors. The admitted inventory had 68,314 GameObjects, yielding 5,011 distinct top-level GameObject rows from 18 files. A hierarchy can contain many objects or share assets with another row.

| Source index | SOURCE_PASS without warnings | SOURCE_PASS for review | HOLD | Elapsed |
| --- | ---: | ---: | ---: | ---: |
| Strict | 2,242 | 92 | 2,677 | 149.69 s |
| Material previews enabled | 2,242 | 2,046 | 723 | 163.83 s |

These are **eligibility counts before Blender builds anything**. Review means the row has preview reasons or material approximations. Enabling previews moved exactly 1,954 roots from HOLD to review. Of 2,046 review rows, 1,891 referenced images, including 1,888 prefabs. The full manifest also has 3,697 INDEXED items and 264 non-model HOLDs. The latter comprise 221 clips, 28 meshes and 15 cubemaps.

### Why a search can lead to an untextured file

I matched the complete sorted set of distinct Mesh dependency IDs across the FBX and preview-eligible textured prefab rows. That gives 1,636 possible relationships for 1,531 FBX roots. Of these, 1,392 have a same-name prefab, 97 have multiple prefab choices and 11 have alternatives with different material ID sets. The remaining 711 unflagged FBX roots have no exact match under this test. A shared mesh is a useful search hint. Only the specific prefab's renderer, submesh and material assignments establish its appearance.

One shared material, `adedb022e48a3d802cf4f351`, appears in **1,471** review roots. On 1,303 it is the only material and there is no separate non-material preview reason. This is the first shader mapping worth verifying. Its reach is an upper bound on potential improvements. Each model still needs its own binding and build checks.

### What survived save, reopen and Append

I ran `--material-preview --only SM_Env_Plant_` against the whole data folder. The filter also found two larger hierarchies, one blocked by particle simulation and one by missing mesh references. A separate run selected `Terrain_10x10_Snow_Core_A`. Each emitted file was checked against its manifest hash, reopened, then its marked Collection was appended to an empty scene.

| Test | READY | PREVIEW | HOLD | Observation |
| --- | ---: | ---: | ---: | --- |
| Plants, 4.3.2 executable | 2 | 2 | 4 | Both Corn roots failed the source vertex normal check. |
| Plants, 5.3.1 Python API | 3 | 3 | 2 | Both Corn roots use a float vector corner attribute for source normals. |
| Snow terrain, 5.3.1 Python API | 0 | 1 | 0 | Base connected, second layer preserved but disconnected. |

The 11 files had identical observations on open and Append within each runtime. The 5.3.1 API also read the four 4.3.2 files. I checked material and image identities, UV layer names, packed bytes, image dimensions, color space and node reachability. The three distinct packed images matched the independently decoded PNG hashes. Graph connectivity alone cannot prove the Unity lighting, mask or blending behavior.

| Example | What the creator gets | Why |
| --- | --- | --- |
| Pumpkin FBX root `b19f3df92292` | READY with UV0 and zero image nodes | The assigned Standard material has no image edge. |
| Pumpkin prefab `1596b15cd628` | PREVIEW with two connected 2,048 × 2,048 sRGB images | Same mesh `7336d3ee9cbd`. The renderer assigns the shared WzCoreWar material, linking `_MainTex` and `_EmissivieTexture`. The spelling is from the source. |
| Snow prefab `00869f027909` | PREVIEW with UV0, UV1 and UV2 | The 2,048 × 2,048 base is connected. The packed `_SecondTex` remains separate by [explicit policy](../gametoblend/materials.py#L229). Choosing a UV set or mix factor by eye would be a guess. |

### Image payloads and material properties

I exercised the production `UnityCache.texture` decoder on **all 512 Texture2D records** in the admitted inventory. All 506 nonempty inputs decoded to PNG and reopened at the recorded dimensions. The remaining six contained zero pixels, zero bytes and no stream path. UnityPy attempted to load the empty resource path and raised `IsADirectoryError`. A second probe confirmed the failure on five RGBA32 and one Alpha8 records. None of those six IDs occurred in the recorded dependencies of any of the 5,011 model rows. Only 107 distinct Texture2D IDs appeared across all preview-eligible roots with warnings.

The sweep found 310 archive stream paths, 140 bare stream names and 62 records without a stream path. It found no ambiguous stream basenames, no difference between payload and declared byte counts, and no duplicate property keys within the saved tables on 732 materials. Successful decoding establishes dimensions and readability. It does not establish the intended image, channels, UVs or behavior of the shader.

### Where to focus conversion work

| Evidence from the preview-enabled index | Impact and interpretation |
| --- | --- |
| 1,539 review roots use exactly `Custom/Standalone/WzCoreWar` | The typed preview supports base and tint, and conditional emission. Shader keywords, pass behavior and alpha sampling still need proof. |
| 113 use exactly `Custom/Standalone/WzTerrain` | 108 have an unmapped second layer on this shader. Across all shaders, 117 roots have an unmapped `_SecondTex`. |
| 275 roots have unmapped slots | The plan retains at least one image on 271 roots. Other frequent gaps include `_EmissivieTexture` on 72, `_DetailTex` on 40 and `_AOTexture` on 33. Counts overlap. |
| 64 roots have unretained `_SpecCubeTex` | All 64 report the expected class as Texture2D and the actual class as Cubemap. A new 2D filename search cannot fix that type mismatch. |
| 412 roots use heuristic material fallback | The planner recognizes saved properties. That gives limited evidence about which inputs a compiled shader samples. |
| 723 roots still on HOLD | Diagnostic tags include animation binding on 411, effect fidelity on 217, material mapping on 171, lighting on 65, dependencies on 32 and deformation on 13. These overlapping tags come from reason text. |
| 2,308 roots classified as Unsorted | Folder browsing alone can hide useful models. Keep stable IDs, owner search and editable categories visible. |

For a local check, run `./bin/gametoblend index /path/to/Source/mognol --material-preview --timeout 900 > preview.json` from the checkout. Omit `--material-preview` for strict indexing. Both full runs here took longer than the CLI's default 120-second worker budget. Use the root ID to compare rows and the relative `file` field to open the intended result. The app supports a container path substring in the name filter. For the Pumpkin example, try `sm_env_plant_pumpkin_01.prefab` with material previews enabled and inspect the PREVIEW row in Material Preview shading.

## How to read an export today

Start with the model row in `asset_index.json`. In Blender, inspect **Material Preview** or **Rendered** and the material assigned to the affected faces. The Asset Browser thumbnail uses Workbench texture shading. It can look right while the material renders incorrectly.

| What the creator sees | What to inspect | Next useful action |
| --- | --- | --- |
| Two same-name models and a plain READY result | `container` suffix, root ID, `features.images`, renderer material edges | Select the prefab variant with the intended material. Keep the FBX as a geometry option. |
| A PNG and no model | Entry class, `FILE`, filter text | Select the root GameObject or mesh name. A texture-name filter can export only the image. |
| Wrong colors on an otherwise valid mesh | Material slot, `edges`, texture's `dependencies[].stream`, source path and packed pixels | Check for a same-named resource in a sibling folder. Quarantine mismatches, even if the row says READY. |
| A floating texture node labeled “retained source” | `material_approximations[].retained_texture_slots` and `unmapped_texture_slots` | Inspect the shader and channel encoding. A compiled normal can contain swizzled data. Blindly connecting RGB may damage shading. |
| An expected map has no node | `unretained_texture_slots`, `reference_issues`, GUID or FileID and PathID | Restore the matching dependency or importer metadata. Retry the owning model. |
| A HOLD report and no file | First source or worker reason, `attempts`, log | Resolve missing evidence. For supported approximations, an explicit `--material-preview` run can produce an editable draft in `PREVIEW/`. |
| Animation speed changes after Append | Scene FPS and the collection's source timing | Use [the native retiming action](native-collection-retime.md) on an independent editable collection. FBX takes have separate timing. |

## Runtime and regression evidence

| Test environment | Passed | Failed | Skipped | Duration |
| --- | ---: | ---: | ---: | ---: |
| Installed Blender 4.3.2 executable | 665 | 13 | 1 | 537 s |
| Blender 5.3.1 Python API | 679 | 0 | 0 | 559 s |

Ruff passed. In the 4.3.2 run, 11 render probes stopped because the build lacks OpenImageDenoise. The FBX test used the newer `AnimData.action_slot` API and the shadow test requested `BLENDER_EEVEE` where 4.3.2 exposes `BLENDER_EEVEE_NEXT`. The float corner-normal test requires 5.1.2 or later and skipped. All these tests passed with the 5.3.1 API. Eight warnings concern Pillow's deprecated `getdata()` in the shadow test. Replace it before adopting Pillow 14.

The repository's CI pins Blender 5.3.0. For 5.3.1 I used the official PyPI `bpy` module, build `6dba84d904e6`, in a separate CPython 3.13 environment. A temporary adapter ran the existing Python scripts, expressions and file-open commands. The production workers kept their Bubblewrap isolation. This exercises the Blender API, rendering and file operations. Desktop startup, CLI option handling and interactive Asset Browser behavior still need the official executable. Both runs used the repository's Python 3.12.14 environment with UnityPy 1.25.4 and Pillow 13.0.0 for source extraction.

### Fourteen controlled conversions per mode

These separate, deliberately difficult cases measure converter behavior. The relative-path, conflicting-property and malformed-length failures below were reproduced on generated fixtures. I found no evidence tying them to the blank plant models.

I authored 14 loose Unity 2021.3.0f1 serialized files with the repository's fixture writer. Each has one GameObject, a two-slot mesh and one material. I ran `source_index` and `pipeline.run` with strict settings and again with material previews enabled. Both Blender versions returned the same model outcomes.

| Source variation | Strict | Preview enabled | Observed result |
| --- | --- | --- | --- |
| Standard and Unlit controls, two cases | 2 READY | 2 READY | Both have packed, connected images. Unlit uses Emission. |
| Explicit relative stream, target present or absent, two cases | 2 READY | 2 READY | Both read the local red namesake. The first names a green target. The second names a missing file. |
| Duplicate `_MainTex`, null first or last, two cases | 2 READY | 2 READY | A valid pointer last gives one image. Null last gives zero. |
| RGBA32 declared size 63 bytes, actual 64 | READY | READY | A contradictory length passes the generic decoder path. |
| Missing base PathID 999 | HOLD | HOLD | Required lookup fails as intended. |
| Linear R16, adjacent values 32768 and 32769 | HOLD | HOLD | Index says SOURCE_PASS. Pixel decoding raises `unknown raw mode for given image mode`. |
| Compiled `_NORMALMAP` with `_BumpMap` | HOLD | PREVIEW | Base connected, normal packed with no output links. |
| Unknown auxiliary slot pointing at missing PathID 999 | HOLD | PREVIEW | Base connected. Failure detail is in JSON and missing from the GUI row. |
| Authored second mip | HOLD | PREVIEW | Base level sampled with a disclosed approximation. |
| Unknown custom shader with recognizable base | HOLD | PREVIEW | Heuristic base mapping only. Unity shader behavior remains unknown. |
| Unlit/Texture with queue 2001 | HOLD | PREVIEW | The queue change also changes Emission into a lit Principled shader. |

**Totals per version** were 7 READY and 7 HOLD in strict mode, then 7 READY, 5 PREVIEW and 2 HOLD with previews enabled. Standalone media rows are excluded. Five of the seven READY cases warrant rejection or correction under a conservative policy. A valid explicit path should recover the correct bytes. The missing target, two conflicting duplicates and inconsistent length should go to HOLD.

I independently reopened and appended all 19 emitted files per runtime into clean scenes. Material slots, UV layer names, shader type, packed hashes, image settings, first pixels and texture output links matched between open and Append. Blender 5.3.1 also read all 19 files written by 4.3.2 with the same results. This sample tests portability of static collections. The tests below show why portability and visual accuracy need separate checks.

## Reliability issues reproduced with fixtures

### P0 · Wrong resource can pass every downstream check

`UnityGraph.stream` drops directory components and prefers the local basename. In `relative-present`, Texture2D PathID 100 requested `../payload/relative-present.resS`. The recorded stream was `relative-present/relative-present.resS`. Its packed first pixel was red (1, 0, 0, 1). The authored file was solid green. Removing the target in the second case also yielded red. The packed checksum faithfully verified the wrong selection. Mesh and audio streams also use this helper, so add coverage before changing it. The equivalent loose external-object resolver already distinguishes explicit paths from archive aliases. [Stream lookup](../gametoblend/unity.py#L398) · [Object lookup](../gametoblend/unity.py#L345)

### P0 · Duplicate properties and unverified image layout can become READY

Native `property_map` collapses pairs into a dictionary before planning. Reversing the same two conflicting entries changed whether the base node existed. The package YAML reader already checks duplicates. Separately, the generic PNG path accepts a dimensions match despite inconsistent uncompressed RGBA32 metadata. The high-precision EXR path has stronger layout checks. Apply format-specific validation so compressed, padded and platform-specific textures use their actual layout rules. [Native properties](../gametoblend/unity.py#L112) · [Package properties](../gametoblend/unitypackage.py#L63) · [Native decode](../gametoblend/unity.py#L1508) · [Precision checks](../gametoblend/textures.py#L28)

### P0 · Valid-looking links can render gray or black

I deliberately changed copies of the synthetic Unlit output, saved, reopened and called the production `verify_material` function. A Cycles plane render measured the center pixel on both versions. These are validator tests. The normal exporter did not spontaneously introduce these edits.

| Change to saved copy | Validator | RGB, 8-bit |
| --- | --- | --- |
| Original | Accepted | 20, 160, 230 |
| Mute the image node | Accepted | 188, 188, 188 |
| Make a second empty Material Output active | Accepted | 0, 0, 0 |
| Disconnect source tint input | Rejected | 188, 188, 188 |
| Mute the tint node | Rejected | 20, 160, 230 with this white tint |

The verifier takes the first output node, checks selected links by name and explicitly checks tint muting. It misses the active output and muted image above. A second weakness is that the parent accepts any nonempty list of check names with valid artifacts and hashes. A partial QA list can satisfy that contract. [Texture checks](../gametoblend/blender_worker.py#L1443) · [Material checks](../gametoblend/blender_worker.py#L1559) · [Worker result contract](../gametoblend/pipeline.py#L229)

### P1 · Material coverage and creator feedback

- Compiled normals return no verified normal binding by design. Editor packages can map a normal with the right importer evidence, including green-channel flips. Height conversion, uncertain swizzles, detail layers and custom masks need individual support. The worker explicitly checks that retained nodes have no shader output links. [Native resolver](../gametoblend/unity.py#L643) · [Package resolver](../gametoblend/unitypackage.py#L263) · [Retention](../gametoblend/blender_worker.py#L1636)
- Preview planning clears the built-in Unlit flag whenever a review reason exists. In the queue-only case, the output also changes its response to lights. A separate package probe accepted `filterMode=99` into the material plan. Both node construction and verification currently interpret every nonzero value as Linear. [Preview selection](../gametoblend/materials.py#L213) · [Sampler](../gametoblend/blender_worker.py#L261)
- Strict mode can stop at a generic keyword reason before resolving slots. The GUI combines reason strings and omits detailed failed slot lookups. A user sees “Additional source slots” where the actionable evidence is a missing Texture2D. The index adds tool suggestions from text matching. Run results and the GUI do not consistently expose those suggestions. [GUI rows](../gametoblend/gui.py#L44) · [Index routing](../gametoblend/indexing.py#L42)
- A thumbnail is generated with Workbench. Approximate collections have tags and separate file paths but use the same category catalog IDs as verified assets. A creator browsing by catalog needs a clear readiness label. [Thumbnail](../gametoblend/blender_worker.py#L868) · [Collection metadata](../gametoblend/blender_worker.py#L1356)

### P1 · Search and speed

The plant run reached the Blender build at 58.52 of 63.88 seconds on 4.3.2 and 68.11 of 73.26 seconds on the 5.3.1 API. The snow run reached it at 61.89 of 65.88 seconds. **Over 90% of each small selection elapsed before Blender began building.** These are single observations under different load. They identify where to measure and cache work. They cannot rank Blender versions by speed.

I timed the native extractor with the exact Pumpkin prefab filter above. It selected just the textured root, with two image lookups and one material approximation. Of 60.454 seconds, `UnityGraph._load_input` accounted for 51.714 seconds across all 77 inputs. The two texture calls took 0.464 seconds combined. These inclusive timers include the excluded-input object counts. The filter currently applies after graph construction. Persisting verified discovery results and reloading only the required inputs is the first speed experiment. [Input loading](../gametoblend/unity.py#L290) · [Filter order](../gametoblend/unity.py#L1771)

I ran the generated Beacon bundle with the same output root and history database on 4.3.2. Searching for `Beacon Body` found owning hierarchies during indexing. Searching for `Beacon Panels` returned one image and zero models. `Panel Finish` returned no index rows and a no-match HOLD on conversion. Current CLI success also includes FILE-only exports. [Discovery](../gametoblend/unity.py#L1734) · [CLI result](../gametoblend/cli.py#L115)

Three identical `Survey Beacon` runs took **5.325, 5.279 and 5.645 seconds**. Each started a Blender build. On the 14-case strict run the first of seven 4.3.2 thumbnails took 2.20 s, the others 0.02–0.20 s each. These observations include concurrent tests on a shared CPU. They support batching and measuring repeat work, with no throughput estimate for a game-sized library.

A separate package probe requested only `Lit Panel`, with two linked images and 25 unrelated ones. The adapter staged all **27** PNGs and planned both materials. The two sequential archive passes address arbitrary member ordering. Reducing writes and decoding is a separate opportunity. Source indexing also reads streamed payload bytes to check their bounds. [Package preparation](../gametoblend/unitypackage.py#L589) · [Image cache](../gametoblend/unity.py#L1508) · [Build queue](../gametoblend/pipeline.py#L254)

## Other pipeline boundaries

| Area | Current capability and remaining risk |
| --- | --- |
| Input | Unity compiled files and editor packages are the working paths. Other detected engines and unverified streamed scenes require dedicated adapters or evidence. Keep input diagnostics distinct from asset counts. |
| Geometry and animation | The native worker checks transforms, mesh indices, UVs, materials, weights, actions and shape keys after reopening. Production QA does not independently Append each asset. Runtime scripts, some root motion, lighting, particles and trails still need authored evidence. |
| FBX | Exact MaterialList ordering or unique material names drive package previews. The worker observes the bundled Python importer's internal owner mapping for extra takes. Blender importer changes deserve explicit compatibility testing. |
| Publishing | Isolated workers, private staging, no-replace writes, paired hashes, HOLD reports and asset catalogs are worth keeping. A hash verifies byte identity after selection. |
| Learning | SQLite ranks two image-packing recipes by prior passes minus failures. Qualification is tied to revision and toolchain. Attempts record worker success before publication, with no slot-level outcome, timing or creator correction. These signals cannot establish texture semantics. |
| Creator library | Per-run folders preserve evidence. Repeated exports of the same model can create multiple browser entries. A stable, deduplicated view of verified collections would help repeat users. |

[Source review utilities](workbench-review.md) already preserve read-only evidence. [Fidelity tests](fidelity-audit.md) document comparison requirements. The next step is to apply those standards to source selection, material evaluation and the creator's normal workflow.
