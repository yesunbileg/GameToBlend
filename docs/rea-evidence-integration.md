# Source evidence in GameToBlend

This comparison borrows evidence design, not REA code, its runtime, or its
third-party practice materials. GameToBlend remains the Blender exporter. This
integration neither runs REA nor verifies Unity playback.

| Concept | GameToBlend behavior |
| --- | --- |
| [Serialized reference evidence](https://github.com/agioracle/rea-unity-game/blob/72f55314/docs/unity-domain-tools.md#resource-boundaries) | Keep successful qualified dependency edges. Also emit bounded `reference_issues` in the index or HOLD report: original FileID/decimal PathID, qualified origin and exact object or relationship when provided by the resolver call site, and distinct failure reason. An ambiguous reference includes sorted qualified candidates. Keep existing sibling and explicit-relative rules and all export gates. |
| [UnityFS container observation](https://github.com/morluto/rea/blob/db62a2b31b8035be90166d77c3804d021bbe8904/docs/unityfs.md) | Check header and metadata ranges in the existing isolated worker before invoking UnityPy. Emit `input_evidence` for passing selected inputs (all passing inputs for a directory). Report impossible bounds as `unityfs_header_rejected`. If an inspected input is rejected or admission is unverified, skip the optional AssetStudioMod pass for the run. This is not decompression, content validation, or a claim about the original runtime. |
| [Runtime comparison](https://github.com/agioracle/rea-unity-game/blob/72f55314/docs/verification.md) | Continue using GameToBlend's Blender reopen/Append gates. Serialized evidence cannot resolve unsupported Unity simulation or replace matching authored reference frames. |

The reference trace is scoped to each emitted asset and holds at most 32 distinct
issues and 12 candidate identities per issue. Names and container-chain depth
are capped; truncated evidence is labeled.
Rows still use the same READY/PREVIEW/HOLD decisions for reference resolution.
The header check reads at most the two bounded version strings and fixed fields;
it does not extract members, change source files, or add a runtime dependency.
