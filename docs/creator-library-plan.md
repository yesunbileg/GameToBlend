# Repair plan for a creator-ready Blender library

[Audit and measured failures](creator-library-audit.md) · Proposed work in delivery order

For the current handoff, use the [recheck results](../HANDOFF.md) and the [next agent prompt](next-agent-prompt.md). The figures below describe the original audit.

A creator should be able to select an authorized Unity source, find a model by the name they know, append an editable Collection in a new scene and see the intended material. When a required link is uncertain, keep the model on **HOLD** and say exactly what evidence would resolve it.

## Start with the supplied library

The highest return is to help the artist choose the intended renderer and then verify the common material. Use the following sequence for the first changes. Keep the production worker isolated and the publication checks intact.

| Change | Main code and tests | Acceptance check |
| --- | --- | --- |
| 1. Distinguish source variants and log time per phase | `unity._native_asset_output`, `indexing._annotate_entries`, `gui.result_rows`, `pipeline.run`. Add paired synthetic roots and GUI tests. | One search for Pumpkin exposes **FBX · no source images** and **Prefab · two mapped images · review**. Both have stable IDs and a clear reason. Capture time to first result and time to first usable file. |
| 2. Close the false READY paths below | `unity.py`, `blender_worker.py`, `pipeline.py`. Add the generated negative controls to CI. | A wrong payload, ambiguous property, inactive output or incomplete verification cannot enter the default library. |
| 3. Verify the shared WzCoreWar material | `materials.plan_material`, `Package.material`, `test_wz_emission_color.py`. Start from material `adedb022e48a3d802cf4f351`. | Compare Corn, Pumpkin and Tomato to matching Unity references. Recheck every renderer and every dependent root individually. Keep drafts when a shader reference is missing. |
| 4. Reuse the verified source index and affected dependencies | `UnityGraph`, `UnityCache`, `indexing.py`, `pipeline.py`. Add cold, warm and invalidation runs. | Repeated searches reuse discovery and an unchanged verified repeat launches zero Blender builds. All affected roots refresh after a shared texture changes. |
| 5. Resolve the next unmapped layers | `materials.py`, `unity.py`, `blender_worker.py`, `test_wz_terrain_material.py`. | A controlled terrain test proves which UV and blend are used. The cubemap case identifies a reflection input and preserves its type. Unknowns stay on HOLD in strict mode. |

The figures below refer to [the audited Source revision](creator-library-audit.md). Use them as regression baselines. Do not hard-code material IDs, paths or counts into the converter.

## Decide what ships

| Outcome | Decision rule | Creator action |
| --- | --- | --- |
| READY | All required source bindings are proven, the supported material graph evaluates correctly, and the saved Collection passes reopen, Append and publication checks. | Add to the default library. |
| PREVIEW | The creator requested a draft, the approximation is bounded and identified, and the file passes checks for what it claims. | Review outside the default library. Show every omission or substitution. |
| HOLD | A required reference, channel meaning, renderer assignment, shader behavior or validation result is missing or contradictory. | Keep the evidence and a specific next action. Retry after evidence changes. |
| FILE, INDEXED, SOURCE_PASS | A standalone file, an inventory record or an eligible source hierarchy. | View source evidence or locate owning models. Count usable models separately. |

Treat AI-generated content as a labeled proposal with its own provenance. Keep the original unresolved conversion on HOLD. A creator can keep a generated variant separately. Only a demonstrably correct source mapping can change the original's status.

## Pair source variants without guessing

Build a reverse index from Mesh IDs to renderer owners, then group possible related roots by their complete set of mesh IDs. Show the container type, hierarchy, renderer path, slot index, material ID and image count for each option. Show the authored prefab first when the creator asks for appearance. Keep the source FBX available for geometry work. A flat color can be intentional. Separate the source's own fidelity from a request for the textured in-game appearance.

Offer a choice for all 97 roots with multiple textured alternatives. Eleven have different material ID sets. Never transfer a material from another root automatically. Even matching material IDs can appear in different slot orders, LODs or transforms. Add negative controls for identical display names on distinct meshes, a shared mesh with two skins, swapped submeshes and a genuine color-only model. Recompute the 1,636 suggested relationships and compare by stable ID on the pinned input.

## Prevent incorrect READY results

Start with three small changes. Preserve the current atomic publication and the worker sandbox throughout.

### Resolve the actual payload

- In `UnityGraph.stream`, retain the authored path separately from its normalized lookup key. For explicit relative loose-file references, resolve against the owning serialized file inside the indexed input root. Require a unique exact resource. Treat a missing target, path outside the root or unresolved alias as HOLD. Keep archive identity, container chain and bare-name lookup rules distinct.
- Record the chosen resource, byte offset, length and payload digest. Let the index validate identity and bounds without copying the entire range. Read and hash the selected bytes at build time. Include the original reference in every failure.
- Extend `tests/test_source_graph_relative_paths.py` with same-basename red and green resources, both separator styles, missing targets, ambiguous bare names and nested archives. Include mesh and audio regressions because the reader is shared.

**Pass condition** — the green target is green after reopen and Append. Removing it yields HOLD even when a valid red namesake remains. No fallback to an unrelated file.

### Reject conflicting properties and impossible layouts

- Have `unity.property_map` detect repeated normalized names before mapping. Report the material identity, property and competing references. Cover floats, ints, colors and texture pairs, including a conflicting scalar across typed tables. Use the editor package's duplicate handling as precedent.
- In `UnityCache.texture`, validate known layouts before generic decoding. Begin with unswizzled RGBA32, one 2D image, declared mip count and exact bytes. Account separately for block compression, platform padding and stripping. Preserve the existing precision writers.
- Handle empty records before UnityPy attempts any path lookup. Record dimensions, declared bytes, stream presence, class and source ID. Keep an empty standalone entry out of the file count. If a renderer requires it, HOLD the affected root. On this input expect six explicit empty records and 506 readable PNGs. Leave unrelated models unaffected.
- Add cases to `test_unity_edge_cases.py` and `test_texture_precision.py`. Include both duplicate orders, bad stream limits, a corrupt final mip, a valid compressed image and a legitimate null texture.

**Pass condition** — both duplicate orders and the 63/64-byte contradiction produce structured HOLD reasons. Existing valid controls remain usable. For the 14 audit inputs, the proposed strict expectation is three READY and eleven HOLD before adding new format support.

### Verify the graph Blender evaluates

- In `blender_worker.verify_material`, resolve the effective Material Output per supported renderer and follow its live Surface input through shadow and culling switches. Check socket identity, node type, operation, mute state, valid links, constants without overriding links, UV layer on each mesh, image identity, color space and sampler. Match by renderer and material slot so a correct neighboring surface cannot mask an error.
- Verify the required checks for each adapter and feature in `pipeline.compile_result_error`. Require the matching asset ID and complete proof for all expected bindings. Preserve candidate and publication hashes.
- Append the marked collection into an empty scene with the source unavailable. Recheck bindings, packed payloads, rig/action owners and timing. Use tiny pixel comparisons on changed shader recipes, suspicious cases and CI. Keep ordinary repeated exports fast by reusing proof only for identical validated bytes and compatible toolchains.

**Pass condition** — reject the muted-image, alternate-output, broken tint, wrong UV, swapped channels and incomplete-proof controls. Pass the original color sample (20, 160, 230), within one code value per channel. A validation failure publishes a HOLD report and no READY pair. Extend `test_material_socket_edges.py`, `test_compile_completion_edges.py` and `test_blend_publication.py`.

## Give creators a repair path

Build one per-slot report during resolution and carry it through extraction, building, reopening, Append, the index and the GUI. Keep existing JSON fields readable. Record the owner, renderer, submesh, material ID, shader and variant, slot, pointer or GUID, payload identity, encoding, UV transform, target socket, result and next action. Distinguish connected, retained only, ignored obsolete, unresolved and unsupported. Capture all accessible slot failures even when one blocks the model.

For example, a useful row for a missing map would read **Survey Beacon → Panel Finish → Base Color** with “Texture2D PathID 999 is missing. Select the data folder containing its dependency, then retry this model.” Show the exact source file and ID in expandable details. Offer Mongolian labels consistent with the existing desktop UI, such as **Шалтгаан** (reason) and **Дахин шалгах** (recheck).

- Add reverse lookup from texture and material IDs to renderer slots and root models. Preserve existing `--only` behavior. Offer an explicit **Find models using this** action, plus a CLI equivalent. Show every proven owner when a texture is shared. Require explicit selection for duplicate labels.
- Group results into ready models, review drafts, blocked models and other files. Show thumbnails, used/required maps, the most useful next action and an expandable evidence view. Offer **Open**, **Find dependency**, **Retry affected** and **Copy diagnostic** with keyboard access. Make pending, canceled and failed runs clear.
- Keep drafts in a separate Asset Browser catalog or library. Expose a stable current library backed by immutable runs. Replacing a result should preserve the previous verified version and any creator edits. Surface retiming guidance on animated assets.

**Pass condition** — searching for `Beacon Panels` or `Panel Finish` can show its owning models. The missing auxiliary PathID appears in the GUI. An image-only result reports zero usable models. A creator can identify the blocker and retry one asset without reading JSON. Test this workflow with artists using keyboard and mouse.

## Increase coverage by verified usage

### First shader and texture tests

1. **WzCoreWar covers 1,539 review roots.** Check the exact shader identity, declared types, keywords and render state. Confirm `_MainTex` × `_StandaloneColor`, `_EmissivieTexture`, `_EmisColor` and `_EmissiveIntensity` under emission on and off. Verify RGB under zero alpha, texture transforms, sRGB conversion, vertex colors and lighting in controlled captures. Keep NoFog, blinking and transparent variants separate. The common material alone reaches 1,471 review roots. Record how many become eligible after testing and how many remain blocked for other reasons.
2. **WzTerrain has 108 confirmed second-layer gaps in the index.** Author distinguishable UV0, UV1 and UV2 patterns and independent scale and offset. Vary vertex colors, individual texture channels and blend endpoints in a version-matched Unity reference. Implement the proven equation and test both layers at intermediate values. Verify snow after fresh-scene Append. Treat night and vertex-color variants independently. Preserve the image and explain the missing rule when evidence is insufficient.
3. **Cubemap routing affects 64 review roots.** Check the expected texture dimension before resolving `_SpecCubeTex`. Record a typed Cubemap reference, face order, orientation, color space and mip data. Verify orientation with a labeled six-face fixture. Require evidence for reflection coordinates, response and sampling before enabling a reflection path. A disconnected 2D node cannot express that mapping.
4. **Prioritize the next gaps by distinct roots.** Review the 72 unmapped emission, 40 detail and 33 AO cases by shader variant. Distinguish a disabled keyword from missing payload. Route the 411 animation-binding and 217 effect diagnostics to their own tests. For the 48 mixed scene inputs, require verified separation and dependency ownership before widening intake.

For each recipe compare the same camera, geometry, lighting, exposure and color management. Establish tolerances using repeated controls. Include negative tests with one swapped channel, UV or renderer. A correct render on one mesh cannot authorize every use of that material.

### Remaining compatibility work

| Work item | Implementation and evidence needed |
| --- | --- |
| Preserve Unlit | Keep the declared Unlit shading path through queue-only previews. Verify the same color in a dark and a lit scene. |
| Decode R16 | Extend the precision path for proven linear layouts. Test adjacent 32768/32769 values, row orientation, normalization, streamed data and channel semantics after Append. Hold ambiguous interpretation. |
| Compiled normals | Use an explicit version, platform, texture format and shader variant table. Establish tangent basis, channel packing, green orientation and strength with known normal directions and matching source references. Preserve unmapped bytes when uncertain. |
| Metallic, masks and alpha | Test Standard and URP separately. Confirm metallic red, smoothness alpha and scale, independent albedo RGB, cutout threshold, shared UV transforms and linear data interpretation. Add AO or detail only with a verified layer equation and UV source. |
| Samplers and packages | Validate filter enums and importer evidence. Disclose single-level approximations. Keep GUID/FileID, exact MaterialList order and collision checks. Test duplicate names, missing metadata and multi-UV FBX. |
| Motion and effects | Recheck FBX take ownership across versions and native playback at 23.976, 24, 30 and 60 FPS. Require matching Unity camera, lighting, timing and seed evidence before promoting runtime effects. |

## Make repeated work fast

Instrument scan, reference resolution, decode, Blender startup, build, thumbnail, reopen, Append and publish from the first change. Track time to first usable asset, total time, peak memory, temporary bytes, cache hits and verified models per minute. Use the same machine, fixed inputs and separate cold and warm samples.

1. **Reuse discovery first.** Loading 77 inputs consumed 51.714 of 60.454 seconds for one Pumpkin prefab. Persist an index of file hashes, archive chains, object IDs, owner links and input exclusions. Bind it to the extractor and policy versions. Search this index immediately, then load the verified dependency closure for a selected root. Recheck changed files, additions, removals, duplicate basenames and missing references. Rebuild the index when closure completeness is uncertain. Surface progress and the timeout in both CLI and GUI.
2. Keep one Blender startup per bounded batch. Group repeated recipe lookups within the run. Limit batches by memory and time, checkpoint completed assets and offer safe cancellation between assets. Preserve the private staging boundary.
3. Select owners and their dependencies before staging package images. Retain enough metadata to detect duplicate material names. Measure whether another sequential archive pass saves time on large compressed inputs. In the 27-image probe, only two linked images should require staging.
4. Cache decoded images by payload and decode parameters, then verified assets by the complete ordered dependency closure, mapping policy, options, recipe, revision, validator and toolchain. Include UVs, importer settings, animation and category metadata. Validate hashes before reuse. A changed dependency must invalidate every affected owner. Keep changes atomic and evict only regenerable cache data.
5. Benchmark the exact Pumpkin filter, all plants, the Beacon sample and the 14-case suite. Proposed targets are zero Blender rebuilds on an unchanged verified repeat, at least 50% lower median warm time over ten repeats, and zero stale results after a changed texture, shader, importer or file corruption. Compare cold costs separately.

## Let tools learn from confirmed outcomes

Use deterministic tools first. Feed the existing SQLite history with failure code, mapping version, capability, elapsed time, checks, final publication and optional creator feedback. Keep build, publication and creator acceptance as distinct outcomes. Rank only qualified methods, using reliability before speed. A passing pack operation offers no evidence for a new shader rule.

AI can cluster repeat HOLDs, summarize evidence and propose a candidate mapping or a new fixture. Test candidate rules on isolated copies, including ambiguous and negative cases. Promote a versioned tool only after independent regression checks and review. Store the evidence and a rollback version. Never execute a generated script automatically or silently substitute an invented texture. Keep missing evidence visible.

## Release decision

Run Ruff and the full suite against the pinned official 5.3.0 executable and the intended 5.3 patch. Record exact build hashes, renderer capabilities, failures and skips. Track 4.3.2 compatibility separately. Probe denoising, Eevee identifiers and Action slots. Keep the normal tolerance intact. When the legacy encoding loses precision on Corn, explain the version requirement and suggest a verified newer runtime. Re-run the controlled cases from the audit, then review known-good and previously broken examples from authorized sources against matching Unity references. Compare per-model status changes and verify fresh-scene Append with the source directory unavailable.

Release the first repair when the P0 cases pass, supported controls stay correct, and every uncertain required input has an actionable HOLD. Publish coverage and speed figures with their denominators. Report verified models, drafts, blocked models, loose files and wrong-READY regressions separately.

## Verification on the supplied Source

The repair added lookup by renderer ownership and source ID, variant selection, source payload validation, material checks after reopen and Append, preview catalogs and reuse of verified runs. Use the [creator workflow](../README.md#select-the-source-variant) to select a renderer before conversion.

| Check | Outcome |
| --- | --- |
| Exact stream path, duplicate properties and image payloads | The original red/green control now packs the green source. Missing paths, conflicting properties and malformed payloads produce HOLD. Linear R16 converts without dropping adjacent source values. |
| Real plant sample | Blender 5.3.1 generated three READY geometry variants and three textured PREVIEW prefabs. Two larger roots remain on HOLD for particle simulation or missing meshes. |
| Real terrain sample | Snow, night and vertex-color samples kept their reviewed image connections through reopen and Append. Unity lighting and reflections remain outside the preview verification. |
| Index comparison | Of 5,011 roots, 4,250 passed source checks and 761 stayed on HOLD in preview-enabled indexing. The 38 newly held roots lacked a required UV layer. No source-eligible preview reported an unmapped `_SecondTex`. |
| Cubemaps | 64 roots have typed Cubemap dependencies with payload evidence. Their reflection mapping remains unverified. |
| Repeat work on this workspace | One terrain run took 68.6 s and reused the verified output in 1.25 s on repeat. A full source index took 271 s while other tests were running and reused discovery in 4.77 s. |

The index counts are eligibility results. The real round-trip sample verifies saved Collections and connections. A Unity reference capture is still needed to compare runtime appearance. The 48 mixed scene inputs remain excluded while their scene and ordinary asset dependencies are unresolved.
