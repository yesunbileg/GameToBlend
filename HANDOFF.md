# GameToBlend migration · 2026-12-12

Private working snapshot. Keep the supplied Source data and derived samples private. The archive uses workspace/ and tmp/ paths relative to its extraction directory. Restore these under a fresh environment or adjust the absolute paths in local probes. The complete working tree including uncommitted edits is in workspace/GameToBlend. Preserve it before any Git operations. Base 2b82ac7614524aff9710fc32123808a4bab1edb5 on work. Source checkout under tmp/gtb-audit/Source/mognol from https://github.com/yesunbileg/Source.git at 7434ed26b262e759e3f68fed759dfc77f2ca73c0. Only the checked-out subset was audited.

## Resume

Linux x86-64, Python 3.12, uv, bubblewrap. Recreate the environment with ./bin/setup if the bundled .venv paths differ. Use the packaged Blender installer archive under tmp/gtb-blender-5.3.1-linux-x64.tar.xz. SHA256 32949925325bb85ee4273ea4c05841aa7abad81c5549c1543409f6824bc182fe. Blender 5.3.1 build 6dba84d904e6. The old system Blender 4.3.2 was optional. Run from the checkout after restoring paths.

```bash
cd /workspace/GameToBlend
mkdir -p /workspace/tools/blender
tar -xf /tmp/gtb-blender-5.3.1-linux-x64.tar.xz -C /workspace/tools/blender
export GAMETOBLEND_BLENDER=/workspace/tools/blender/blender-5.3.1-linux-x64/blender
./bin/gametoblend tools
.venv/bin/python -m pytest -q tests/test_static_preview.py tests/test_texture_precision.py tests/test_native_payload_integrity.py tests/test_source_graph_relative_paths.py tests/test_verified_reuse.py
.venv/bin/ruff check gametoblend tests
git diff --check
.venv/bin/python -m pytest -q --junitxml=/tmp/resumed.xml
```

## Checks and next steps

1. Retest the final edits first. The last broad run PASS was 786 tests and 10 subtests in 590.05 s on 5.3.1 (tmp/gtb-second/pre.xml and pre.log). Code changed during and after this run. The last focused runs below exposed failures. Fixes for static error reporting, relative external references, mip sizes and linear R/RG EXR channels were applied afterwards. Their final state is UNVERIFIED. No tests were run for packaging. Recheck lint and whitespace, previously PASS in terminal before final edits.
2. Reindex with .venv/bin/python /tmp/gtb-second/audit.py resumed static and compare against tmp/gtb-second/index2.json. Prior static index PASS with zero extraction errors, 5011 original roots, 4220 SOURCE_PASS, 791 HOLD and 366 additional static drafts eligible for builds. Source checks alone do not certify a Blender file. Earlier index1.log covers the material-only pass. Check for new false HOLDs from stricter texture layouts and Unity external aliases. Keep scene exclusions for 48 mixed bundles and investigate six empty textures.
3. Verify the 366 drafts in bounded batches with reopen and clean Append. Use real.py with original IDs for small samples. Confirm original HOLD stays separate, omitted components are listed and missing UV2 textures remain packed. Check mixed renderer inputs, shadow planes, animation, particles, lighting and vertex colors. No guessed bindings. Compare runtime shaders, reflections, blinking and wind with matching Unity references before promotion. Preserve READY, PREVIEW and HOLD boundaries. AI variants must be separately identified.
4. Recheck cold and warm speed and cache invalidation after source changes. Then prioritize remaining renderer, animation, VFX and creator UI work. User prefers Mongolian, fast deterministic tools and editable collections. No push or commit performed.

## Evidence

- PASS Blender CLI and isolated workers in prior runs. Earlier 14 controlled fixtures passed the expected status checks, strict 4 READY and 10 HOLD, preview 4 READY, 5 PREVIEW and 5 HOLD. See tmp/gtb-14-final.log and gtb-14-inspect.log. Earlier baseline reports are historical.
- PASS selected real conversions in tmp/gtb-second/real.log with clean Append. Cellar_Stairs retained an original UV2 HOLD plus a separate static PREVIEW. Verified reuse took 0.90 seconds. Real visual parity with Unity remains untested.
- Blender 4.3.2 is a legacy target. Prior Corn normal precision exceeded tolerance. Keep the tolerance and use 5.3.1. Historical test failures and skips are retained below.
- Focused evidence comes from saved pytest output. Quiet runs only identify individual failures. Counts are preserved where individual passes were not logged.


### tmp/gtb-audit/bpy53-check.log

- FAIL  〔FAILED tests/test_fidelity_audit.py::test_texture_precision_after_reopen[rgba-half]〕
- FAIL  〔FAILED tests/test_fidelity_audit.py::test_texture_precision_after_reopen[rgba-float]〕
- FAIL  〔========================= 2 failed, 7 passed in 56.09s =========================〕

### tmp/gtb-audit/pytest43.log

- FAIL  〔FAILED tests/test_albedo_channels.py::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[shared-map-Standard]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[separate-map-Standard]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit]〕
- FAIL  〔FAILED tests/test_fbx_append_takes.py::test_rigged_fbx_preserves_both_importer_takes_after_collection_append〕
- FAIL  〔FAILED tests/test_shadow_cast_edges.py::test_shadow_off_after_reopen_and_append〕
- FAIL  〔FAILED tests/test_urp_cull_edges.py::test_reopened_materials_render_only_the_source_facing_sides〕
- FAIL  〔FAILED tests/test_urp_cull_inherited.py::test_serialized_inherited_and_explicit_back_render_identically[lit]〕
- FAIL  〔FAILED tests/test_urp_cull_inherited.py::test_serialized_inherited_and_explicit_back_render_identically[unlit]〕
- FAIL  〔FAILED tests/test_wz_terrain_material.py::test_terrain_preview_rgb_survives_packing_reopen_and_an_alpha_zero_texel〕
- FAIL  〔============ 13 failed, 665 passed, 1 skipped in 537.23s (0:08:57) =============〕

### tmp/gtb-audit/pytest53.log

- PASS  〔================= 679 passed, 8 warnings in 558.56s (0:09:18) ==================〕

### tmp/gtb-default53-target.log

- PASS  〔26 passed in 4.50s〕

### tmp/gtb-diagnostics-smoke.log

- PASS  〔32 passed in 5.14s〕

### tmp/gtb-failing-probes-43.log

- PASS  〔======================== 14 passed in 178.83s (0:02:58) ========================〕

### tmp/gtb-final-smoke.log

- PASS  〔18 passed in 24.79s〕

### tmp/gtb-final-target.log

- PASS  〔37 passed in 53.21s〕

### tmp/gtb-final43-target.log

- PASS  〔82 passed in 13.31s〕

### tmp/gtb-fixed43.log

- FAIL  〔FAILED tests/test_reference_issue_evidence.py::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report〕
- FAIL  〔1 failed, 763 passed, 10 subtests passed in 887.45s (0:14:47)〕

### tmp/gtb-fixed53.log

- FAIL  〔FAILED tests/test_cleanup_interfaces.py::test_shared_cli_source_options_keep_types_and_defaults[index-required0-120]〕
- FAIL  〔FAILED tests/test_reference_issue_evidence.py::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report〕
- FAIL  〔2 failed, 758 passed, 10 subtests passed in 704.63s (0:11:44)〕

### tmp/gtb-lastfocused.log

- PASS  〔77 passed in 9.97s〕

### tmp/gtb-native-green.log

- PASS  〔85 passed in 10.41s〕

### tmp/gtb-official-target.log

- PASS  〔29 passed in 4.94s〕

### tmp/gtb-official53.log

- PASS  〔764 passed, 10 subtests passed in 751.50s (0:12:31)〕

### tmp/gtb-onboarding.log

- FAIL  〔FAILED tests/test_albedo_channels.py::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[shared-map-Standard]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[separate-map-Standard]〕
- FAIL  〔FAILED tests/test_albedo_channels.py::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit]〕
- FAIL  〔=================== 7 failed, 125 passed in 79.27s (0:01:19) ===================〕

### tmp/gtb-picker.log

- FAIL  〔FAILED tests/test_creator_variants.py::test_owner_lookup_passes_public_index_and_retains_renderer_slots〕
- FAIL  〔1 failed, 15 passed in 10.39s〕

### tmp/gtb-pub.log

- FAIL  〔FAILED tests/test_pipeline.py::test_unity_round_trip[pack-images-v1] - Assert...〕
- FAIL  〔1 failed, 9 passed in 7.08s〕

### tmp/gtb-pub2.log

- FAIL  〔FAILED tests/test_pipeline.py::test_unity_round_trip[pack-images-v1] - Assert...〕
- FAIL  〔1 failed in 6.21s〕

### tmp/gtb-reporting.log

- FAIL  〔FAILED tests/test_reference_issue_evidence.py::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report〕
- FAIL  〔1 failed, 8 passed in 2.54s〕

### tmp/gtb-second/payload.log

- FAIL  〔FAILED tests/test_source_graph_relative_paths.py::test_loose_external_mesh_identity[nested/dep.assets-a/nested/dep.assets]〕
- FAIL  〔FAILED tests/test_source_graph_relative_paths.py::test_loose_external_mesh_identity[nested\\dep.assets-a/nested/dep.assets]〕
- FAIL  〔FAILED tests/test_source_graph_relative_paths.py::test_loose_external_mesh_identity[missing/dep.assets-None]〕
- FAIL  〔FAILED tests/test_source_graph_relative_paths.py::test_loose_external_mesh_identity[/dep.assets-None]〕
- FAIL  〔FAILED tests/test_source_graph_relative_paths.py::test_loose_external_mesh_identity[C:\\dep.assets-None]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-26-32]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-10-32]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-12-64]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-25-64]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-27-64]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-3-75]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-1-25]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[True-2-50]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-26-32]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-10-32]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-12-64]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-25-64]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-27-64]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-3-75]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-1-25]〕
- FAIL  〔FAILED tests/test_native_payload_integrity.py::test_truncated_last_mip_never_reaches_a_pixel_decoder[False-2-50]〕
- FAIL  〔21 failed, 75 passed in 47.97s〕

### tmp/gtb-second/pre.log

- PASS  〔786 passed, 10 subtests passed in 590.05s (0:09:50)〕

### tmp/gtb-second/precision.log

- FAIL  〔FAILED tests/test_texture_precision.py::test_exr_preserves_linear_red_and_green_channels[15-e-values0-expected0]〕
- FAIL  〔FAILED tests/test_texture_precision.py::test_exr_preserves_linear_red_and_green_channels[16-2e-values1-expected1]〕
- FAIL  〔FAILED tests/test_texture_precision.py::test_exr_preserves_linear_red_and_green_channels[18-f-values2-expected2]〕
- FAIL  〔FAILED tests/test_texture_precision.py::test_exr_preserves_linear_red_and_green_channels[19-2f-values3-expected3]〕
- FAIL  〔FAILED tests/test_texture_precision.py::test_exr_preserves_linear_red_and_green_channels[72-2H-values4-expected4]〕
- FAIL  〔FAILED tests/test_texture_precision.py::test_nonfinite_red_or_green_cannot_be_published[15-e]〕
- FAIL  〔FAILED tests/test_texture_precision.py::test_nonfinite_red_or_green_cannot_be_published[19-2f]〕
- FAIL  〔7 failed, 18 passed in 1.13s〕

### tmp/gtb-second/small.log

- FAIL  〔FAILED tests/test_static_preview.py::test_missing_base_still_holds_even_with_omittable_light〕
- FAIL  〔1 failed, 3 passed in 10.09s〕

### tmp/gtb-second/target.log

- PASS  〔46 passed in 3.50s〕

### tmp/gtb-target3.log

- FAIL  〔FAILED tests/test_package_selection.py::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-False]〕
- FAIL  〔FAILED tests/test_package_selection.py::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-True]〕
- FAIL  〔2 failed, 56 passed in 165.32s (0:02:45)〕

### tmp/gtb-target4.log

- PASS  〔90 passed in 34.29s〕

### tmp/gtb-validation-now.log

- PASS  〔25 passed in 33.49s〕

## Scripts and entry points

Use bin/gametoblend, bin/setup, gametoblend/extract_worker.py and gametoblend/blender_worker.py. Synthetic fixtures, render probes and pytest cases are under tests/. Earlier audit scripts under tmp/gtb-audit and later scripts under tmp/gtb-second use local absolute paths. Review paths before rerunning. Some probes overwrite scratch outputs.

- tmp/check-gtb-append.py
- tmp/gtb-audit/assemble_sample.py
- tmp/gtb-audit/build_report.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/__init__.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/__main__.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/cli.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/codec.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/compat.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/core.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/idnadata.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/intranges.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/package_data.py
- tmp/gtb-audit/cache/archive-v0/9eV-YV3PT0xt9ReC/idna/uts46data.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/__init__.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/_base_connection.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/_collections.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/_request_methods.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/_version.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/connection.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/connectionpool.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/__init__.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/emscripten/__init__.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/emscripten/connection.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/emscripten/fetch.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/emscripten/request.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/emscripten/response.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/pyopenssl.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/contrib/socks.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/exceptions.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/fields.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/filepost.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/http2/__init__.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/http2/connection.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/http2/probe.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/poolmanager.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/response.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/__init__.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/connection.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/proxy.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/request.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/response.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/retry.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/ssl_.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/ssl_match_hostname.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/ssltransport.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/timeout.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/url.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/util.py
- tmp/gtb-audit/cache/archive-v0/EQNC1JGNwexD-DKg/urllib3/util/wait.py
- tmp/gtb-audit/cache/archive-v0/Hv2Z4NlW7mDgnyUd/zstandard/__init__.py
- tmp/gtb-audit/cache/archive-v0/Hv2Z4NlW7mDgnyUd/zstandard/backend_cffi.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/__init__.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/__main__.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/api.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/cd.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/cli/__init__.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/cli/__main__.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/constant.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/legacy.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/md.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/models.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/utils.py
- tmp/gtb-audit/cache/archive-v0/LTl99NVnvN-DLM3g/charset_normalizer/version.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/bl_extension_cli.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/bl_extension_notify.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/bl_extension_ops.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/bl_extension_ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/bl_extension_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/cli/blender_ext.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/bl_pkg/extensions_map_from_legacy_addons.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/camera.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/engine.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/maketx.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/operators.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/osl.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/presets.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/properties.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/cycles/version_update.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/hydra_storm/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/hydra_storm/engine.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/hydra_storm/properties.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/hydra_storm/ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_anim_bvh/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_anim_bvh/export_bvh.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_anim_bvh/import_bvh.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_curve_svg/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_curve_svg/import_svg.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_curve_svg/svg_colors.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_curve_svg/svg_util.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_curve_svg/svg_util_test.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_mesh_uv_layout/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_mesh_uv_layout/export_uv_eps.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_mesh_uv_layout/export_uv_png.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_mesh_uv_layout/export_uv_svg.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/data_types.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/encode_bin.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/export_fbx_bin.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/fbx2json.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/fbx_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/fbx_utils_threading.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/import_fbx.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/json2fbx.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_fbx/parse_fbx.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/blender_default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/conversion.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/data_path.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/extras.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/gltf2_blender_math.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/gltf2_blender_ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/gltf2_blender_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/json_util.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/com/material_helpers.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/accessors.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/action.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/anim_extra_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/anim_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/animations.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/drivers.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/fcurves/animation.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/fcurves/channel_target.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/fcurves/channels.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/fcurves/keyframes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/fcurves/sampler.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/keyframes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/armature/action_sampled.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/armature/channel_target.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/armature/channels.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/armature/keyframes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/armature/sampler.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/data/action_sampled.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/data/channel_target.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/data/channels.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/data/keyframes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/data/sampler.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/object/action_sampled.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/object/channel_target.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/object/channels.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/object/keyframes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/object/sampler.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/sampling_cache.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/shapekeys/action_sampled.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/shapekeys/channel_target.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/shapekeys/channels.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/shapekeys/keyframes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/sampled/shapekeys/sampler.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/scene_animation.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/animation/tracks.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/attribute_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/cache.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/cameras.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/export.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/exporter.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/gather.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/joints.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/light_spots.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/lights.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/encode_image.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/anisotropy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/clearcoat.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/dispersion.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/emission.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/ior.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/iridescence.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/sheen.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/specular.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/transmission.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/variants.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/extensions/volume.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/image.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/material_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/material_viewport.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/materials.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/pbr_metallic_roughness.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/search_node_tree.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/texture.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/texture_info.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/material/unlit.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/nodes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/obj_data.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/pointcloud.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/primitive_attributes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/primitive_extract.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/primitives.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/sampler.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/skins.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/exp/tree.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/KHR_materials_anisotropy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/KHR_materials_iridescence.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/KHR_materials_pbrSpecularGlossiness.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/KHR_materials_unlit.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/animation.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/animation_node.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/animation_pointer.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/animation_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/animation_weight.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/blender_gltf.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/camera.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/draco_compression_extension.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/gsplat.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/image.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/light.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/material.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/material_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/mesh.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/node.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/pbrMetallicRoughness.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/scene.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/texture.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/blender/imp/vnode.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/constants.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/debug.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/gltf2_io.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/gltf2_io_extensions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/library.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/lights_punctual.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/path.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/com/variants.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/binary_data.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/buffer.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/draco.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/export.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/image_data.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/ktx.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/meshopt.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/exp/user_extensions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/imp/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/imp/gltf2_io_binary.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/imp/gltf2_io_binary_meshopt.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/imp/gltf2_io_gltf.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/imp/gltf2_io_ktx.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/io_scene_gltf2/io/imp/user_extensions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/interface.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/add_image_sequence.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/add_principled_setup.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/add_reroutes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/add_texture_setup.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/align_selected.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/batch_change.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/center_selected.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/change_factor.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/copy_label.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/copy_settings.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/delete_unused.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/detach_outputs.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/labels_clear.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/labels_modify.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/lazy_connect.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/lazy_mix.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/link_active_to_selected.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/link_to_output.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/merge_selected.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/reload_images.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/reset_backdrop.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/reset_selected.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/save_viewer_image.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/select_hierarchy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/operators/swap_links.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/preferences.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/utils/constants.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/utils/draw.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/utils/nodes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/utils/paths.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/node_wrangler/utils/paths_test.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/asset_browser.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/functions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/gui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/keymaps.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/operators.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/pose_creation.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/pose_library/pose_usage.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/base_generate.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/base_rig.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/feature_set_list.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/feature_sets/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/generate.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarig_menu.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Animals/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Animals/bird.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Animals/cat.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Animals/horse.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Animals/shark.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Animals/wolf.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Basic/basic_human.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/Basic/basic_quadruped.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/metarigs/human.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/operators/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/operators/action_layers.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/operators/copy_mirror_parameters.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/operators/generic_ui_list.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/operators/upgrade_face.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rig_lists.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rig_ui_template.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/basic/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/basic/copy_chain.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/basic/pivot.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/basic/raw_copy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/basic/super_copy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/chain_rigs.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/experimental/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/experimental/super_chain.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/face/basic_tongue.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/face/skin_eye.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/face/skin_jaw.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/faces/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/faces/super_face.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/arm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/front_paw.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/leg.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/limb_rigs.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/limb_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/paw.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/rear_paw.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/simple_tentacle.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/spline_tentacle.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/super_finger.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/super_limb.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/limbs/super_palm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/anchor.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/basic_chain.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/glue.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/skin_nodes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/skin_parents.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/skin_rigs.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/stretchy_chain.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/skin/transform/basic.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/spines/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/spines/basic_spine.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/spines/basic_tail.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/spines/spine_rigs.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/spines/super_head.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/spines/super_spine.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rigs/widgets.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/rot_mode.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/action_layers.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/animation.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/bones.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/collections.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/components.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/errors.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/layers.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/mechanism.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/metaclass.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/misc.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/naming.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/node_merger.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/objects.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/rig.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/switch_parent.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/widgets.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/widgets_basic.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/rigify/utils/widgets_special.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/ui_translate/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/ui_translate/settings.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/ui_translate/update_addon.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/ui_translate/update_repo.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/ui_translate/update_ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/action_map.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/action_map_io.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/configs/default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/defaults.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/gui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/operators.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/preferences.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/properties.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/addons_core/viewport_vr_preview/versioning.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/freestyle/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/freestyle/chainingiterators.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/freestyle/functions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/freestyle/predicates.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/freestyle/shaders.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/freestyle/types.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/freestyle/utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/modules/parameter_editor.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/anisotropic_diffusion.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/apriori_and_causal_density.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/apriori_density.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/backbone_stretcher.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/blueprint_circles.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/blueprint_ellipses.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/blueprint_squares.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/cartoon.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/contour.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/curvature2d.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/external_contour.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/external_contour_sketchy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/external_contour_smooth.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/haloing.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/ignore_small_occlusions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/invisible_lines.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/japanese_bigbrush.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/long_anisotropically_dense.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/multiple_parameterization.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/nature.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/near_lines.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/occluded_by_specific_object.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/polygonalize.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/qi0.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/qi0_not_external_contour.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/qi1.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/qi2.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/sequentialsplit_sketchy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/sketchy_multiple_parameterization.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/sketchy_topology_broken.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/sketchy_topology_preserved.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/split_at_highest_2d_curvatures.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/split_at_tvertices.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/suggestive.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/thickness_fof_depth_discontinuity.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/tipremover.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/tvertex_remover.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/freestyle/styles/uniformpruning_zsort.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_console_utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_console_utils/autocomplete/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_console_utils/autocomplete/complete_calltip.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_console_utils/autocomplete/complete_import.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_console_utils/autocomplete/complete_namespace.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_console_utils/autocomplete/intellisense.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/bl_extract_messages.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/merge_po.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/settings.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/settings_user.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/utils_cli.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/utils_format.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/utils_languages_menu.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/utils_rtl.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_i18n_utils/utils_spell_check.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_previews_utils/bl_previews_render.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_rna_utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_rna_utils/data_path.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_text_utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_text_utils/external_editor.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_ui_utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bl_ui_utils/layout.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_blendfile_header.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/addons/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/addons/cli.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/asset_downloader.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/blender_asset_library_openapi.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/cli.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/cli_listing_downloader.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/cli_listing_generator.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/cli_listing_generator_asset_finder.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/cli_listing_generator_pagination.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/hashing.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/http_metadata.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/json_parsing.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/listing_asset_catalogs.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/listing_common.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/listing_downloader.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/assets/remote_library/sync_mutex.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/disk_file_hash_service/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/disk_file_hash_service/backend_sqlite.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/disk_file_hash_service/hash_service.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/disk_file_hash_service/types.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/extensions/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/extensions/asset_library_query.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/extensions/junction_module.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/extensions/permissions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/extensions/stale_file_manager.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/extensions/tags.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/extensions/wheel_manager.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/filesystem/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/filesystem/locking.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/grease_pencil/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/grease_pencil/stroke.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/http/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/http/downloader.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/platform/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/platform/freedesktop.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/system_info/text_generate_runtime.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/system_info/url_prefill_runtime.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_internal/system_info/url_prefill_startup.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_restrict_state.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_bpy_types.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_console_python.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_console_shell.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_graphviz_export.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_keyingsets_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_rna_info.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_rna_manual_reference.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/_rna_xml.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/addon_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_app_override/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_app_override/helpers.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_app_template_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_keymap_utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_keymap_utils/io.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_keymap_utils/keymap_from_toolbar.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_keymap_utils/keymap_hierarchy.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_keymap_utils/platform_helpers.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bl_keymap_utils/versioning.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/blend_render_info.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy/ops.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy/path.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy/utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy/utils/previews.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy/utils/toolsystem.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/anim_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/asset_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/bmesh_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/id_map_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/image_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/io_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/keyconfig_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/mesh_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/node_shader_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/node_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/object_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/view3d_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/bpy_extras/wm_utils/progress_report.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/gpu_extras/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/gpu_extras/batch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/gpu_extras/presets.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/nodeitems_utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/rna_keymap_ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/modules/rna_prop_ui.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/1_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/1_slash_1.8_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/1_slash_2.3_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/1_slash_2.5_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/1_slash_2.7_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/1_slash_3.2_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/2_slash_3_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/APS-C.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/APS-C_(Canon).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/APS-H_(Canon).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Analog_16mm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Analog_35mm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Analog_65mm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Analog_IMAX.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Analog_Super_16.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Analog_Super_35.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Arri_Alexa_65.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Arri_Alexa_LF.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Arri_Alexa_Mini_&_SXT.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Blackmagic_Pocket_&_Studio.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Blackmagic_Pocket_4K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Blackmagic_Pocket_6k.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Blackmagic_URSA_4.6K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Foveon_(Sigma).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Fullframe.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/MFT.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/Medium-format_(Hasselblad).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/RED_Dragon_5K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/RED_Dragon_6K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/RED_Helium_8K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/camera/RED_Monstro_8K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cloth/Cotton.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cloth/Denim.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cloth/Leather.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cloth/Rubber.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cloth/Silk.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_A.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_B.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_C.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_D50.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_D55.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_D65.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_D75.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_D93.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_E.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F1.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F10.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F11.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F12.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F2.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F3.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F4.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F5.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F6.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F7.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F8.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_F9.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-B1.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-B2.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-B3.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-B4.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-B5.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-BH1.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-RGB1.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-V1.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/color_management/white_balance/Illuminant_LED-V2.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/integrator/Default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/integrator/Direct_Light.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/integrator/Fast_Global_Illumination.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/integrator/Full_Global_Illumination.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/integrator/Limited_Global_Illumination.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/performance/Default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/performance/Faster_Render.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/performance/Lower_Memory.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/sampling/Final.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/sampling/Preview.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/viewport_sampling/Final.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/cycles/viewport_sampling/Preview.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/eevee/raytracing/Default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/ffmpeg/DVD_(note_colon__this_changes_render_resolution).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/ffmpeg/H264_in_MP4.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/ffmpeg/H264_in_Matroska.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/ffmpeg/H264_in_Matroska_for_scrubbing.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/ffmpeg/Ogg_Theora.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/ffmpeg/WebM_(VP9+Opus).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/ffmpeg/Xvid.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/fluid/Honey.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/fluid/Oil.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/fluid/Water.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/12.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/120.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/23.98.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/24.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/240.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/25.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/29.97.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/30.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/50.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/59.94.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/6.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/60.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/8.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/framerate/Custom.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/gpencil_material/Fill_Only.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/gpencil_material/Stroke_Only.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/gpencil_material/Stroke_and_Fill.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/hair_dynamics/Default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/keyconfig/Blender.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/keyconfig/Blender_27x.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/keyconfig/Industry_Compatible.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/keyconfig/keymap_data/blender_default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/keyconfig/keymap_data/industry_compatible_data.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/pixel_density/Custom.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/pixel_density/Pixels_slash_Centimeter.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/pixel_density/Pixels_slash_Inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/pixel_density/Pixels_slash_Meter.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/4K_DCI_2160p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/4K_UHDTV_2160p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/4K_UW_1600p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/DVCPRO_HD_1080p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/DVCPRO_HD_720p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/HDTV_1080p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/HDTV_720p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/HDV_1080p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/HDV_NTSC_1080p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/HDV_PAL_1080p.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/SQUARED_2K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/SQUARED_3K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/SQUARED_4K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/SQUARED_8K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/TV_NTSC_16_colon_9.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/TV_NTSC_4_colon_3.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/TV_PAL_16_colon_9.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/render/TV_PAL_4_colon_3.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/safe_areas/14_colon_9_in_16_colon_9.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/safe_areas/16_colon_9.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/safe_areas/4_colon_3_in_16_colon_9.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/sequencer/text_style/Corner_Title.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/sequencer/text_style/Main_Title.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/sequencer/text_style/Subtitle.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/text_editor/Internal.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/text_editor/Visual_Studio_Code.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/1_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/1_slash_1.8_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/1_slash_2.3_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/1_slash_2.5_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/1_slash_2.7_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/1_slash_3.2_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/2_slash_3_inch.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/APS-C.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/APS-C_(Canon).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/APS-H_(Canon).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Analog_16mm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Analog_35mm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Analog_65mm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Analog_IMAX.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Analog_Super_16.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Analog_Super_35.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Arri_Alexa_65.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Arri_Alexa_LF.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Arri_Alexa_Mini_&_SXT.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Blackmagic_Pocket_&_Studio.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Blackmagic_Pocket_4K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Blackmagic_Pocket_6k.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Blackmagic_URSA_4.6K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Foveon_(Sigma).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Fullframe.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/MFT.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/Medium-format_(Hasselblad).py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/RED_Dragon_5K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/RED_Dragon_6K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/RED_Helium_8K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_camera/RED_Monstro_8K.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_settings/Blurry_Footage.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_settings/Default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_settings/Fast_Motion.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_settings/Planar.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_track_color/Default.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_track_color/Far_Plane.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_track_color/Near_Plane.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/presets/tracking_track_color/Object.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_app_templates_system/2D_Animation/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_app_templates_system/Sculpting/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_app_templates_system/Storyboarding/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_app_templates_system/Video_Editing/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/add_mesh_torus.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/anim.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/assets.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/bmesh/find_adjacent.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/bone_selection_sets.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/clip.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/connect_to_output.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/console.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/constraint.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/copy_global_transform.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/file.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/freestyle.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/geometry_nodes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/grease_pencil.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/image.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/image_as_planes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/mesh.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/node.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/node_editor/node_functions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/object.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/object_align.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/object_quick_effects.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/object_randomize_transform.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/presets.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/render.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/rigidbody.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/screen_play_rendered_anim.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/sequencer.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/spreadsheet.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/userpref.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/uvcalc_follow_active.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/uvcalc_lightmap.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/uvcalc_transform.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/vertexpaint_dirt.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/view3d.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/wm.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_operators/world.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/__init__.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/anim.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/asset_shelf.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/generic_ui_list.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/node_add_menu.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/node_add_menu_compositor.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/node_add_menu_geometry.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/node_add_menu_shader.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/node_add_menu_texture.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_animviz.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_collection.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_compositor.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_constraint.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_armature.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_bone.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_camera.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_curve.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_curves.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_empty.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_grease_pencil.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_lattice.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_light.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_lightprobe.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_mesh.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_metaball.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_modifier.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_pointcloud.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_shaderfx.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_speaker.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_data_volume.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_freestyle.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_grease_pencil_common.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_mask_common.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_material.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_material_gpencil.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_object.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_output.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_paint_common.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_particle.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_cloth.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_common.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_dynamicpaint.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_field.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_fluid.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_geometry_nodes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_rigidbody.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_rigidbody_constraint.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_physics_softbody.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_render.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_scene.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_strip.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_strip_modifier.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_texture.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_view_layer.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_workspace.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/properties_world.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_clip.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_console.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_dopesheet.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_filebrowser.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_graph.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_image.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_info.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_nla.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_node.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_outliner.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_project.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_properties.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_sequencer.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_spreadsheet.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_statusbar.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_text.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_time.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_toolsystem_common.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_toolsystem_toolbar.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_topbar.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_userpref.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_view3d.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_view3d_sidebar.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/space_view3d_toolbar.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bl_ui/utils.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/bpy_site_customize.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/keyingsets_builtins.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/startup/nodeitems_builtins.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Gizmo/custom_geometry.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Gizmo/operator.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Gizmo/operator_target.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Gizmo/simple_2d.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Gizmo/simple_3d.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/file_export.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/file_import.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/mesh_add.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/mesh_uv.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/modal.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/modal_draw.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/modal_timer.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/modal_view3d.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/modal_view3d_raycast.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/node.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/Operator/simple.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/asset_shelf.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/list.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/list_generic.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/list_simple.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/menu.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/menu_simple.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/panel.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/panel_simple.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/pie_menu.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/previews_custom_icon.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/previews_dynamic_enum.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/UI/tool_simple.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/addon_add_object.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/background_job.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/batch_export.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/bmesh_simple.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/bmesh_simple_editmode.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/builtin_keyingset.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/custom_nodes.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/driver_functions.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/external_script_stub.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/5.3/scripts/templates_py/image_processing.py
- tmp/gtb-audit/cache/archive-v0/M_77Mqm9PyrFwqt_/bpy/lib/usd/usd/resources/codegenTemplates/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/BuildExecutable.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Cache.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Cythonize.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Dependencies.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Distutils.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Inline.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/IpythonMagic.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/SharedModule.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/TestCyCache.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/TestCythonizeArgsParser.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/TestDependencies.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/TestInline.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/TestIpythonMagic.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/TestRecythonize.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/TestStripLiterals.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/Tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Build/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/CodeWriter.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/AnalysedTreeTransforms.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Annotate.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/AutoDocTransforms.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Buffer.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Builtin.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/CmdLine.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Code.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/CodeGeneration.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/CythonScope.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Dataclass.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/DebugFlags.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Errors.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/ExprNodes.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/FlowControl.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/FusedNode.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Future.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Interpreter.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Lexicon.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/LineTable.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Main.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/MatchCaseNodes.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/MemoryView.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/ModuleNode.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Naming.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Nodes.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Optimize.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Options.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/ParseTreeTransforms.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Parsing.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Pipeline.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/PyrexTypes.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Pythran.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Scanning.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/StringEncoding.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Symtab.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestBuffer.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestBuiltin.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestCmdLine.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestCode.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestFlowControl.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestGrammar.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestMemView.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestParseTreeTransforms.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestScanning.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestSignatureMatching.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestStringEncoding.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestTreeFragment.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestTreePath.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestTypes.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestUtilityLoad.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/TestVisitor.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/Utils.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/TreeFragment.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/TreePath.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/TypeInference.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/TypeSlots.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/UFuncs.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/UtilNodes.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/UtilityCode.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Version.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/Visitor.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Compiler/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Coverage.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/Cygdb.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/DebugWriter.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/Tests/TestLibCython.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/Tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/Tests/test_libcython_in_gdb.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/Tests/test_libpython_in_gdb.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/libcython.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugger/libpython.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Debugging.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Distutils/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Distutils/build_ext.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Distutils/extension.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Distutils/old_build_ext.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/LZSS.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/Actions.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/DFA.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/Errors.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/Lexicons.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/Machines.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/Regexps.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/Scanners.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/Transitions.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Plex/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Runtime/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Shadow.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/StringIOTree.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tempita/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tempita/_looper.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tempita/_tempita.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/TestUtils.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/TestCodeWriter.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/TestCythonUtils.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/TestJediTyper.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/TestShadow.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/TestStringIOTree.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/TestTestUtils.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Tests/xmlrunner.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Utility/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/Utils.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/Cython/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/cython.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/pyximport/__init__.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/pyximport/pyxbuild.py
- tmp/gtb-audit/cache/archive-v0/Mgzvlev4EmsyKooi/pyximport/pyximport.py
- tmp/gtb-audit/cache/archive-v0/QG7vi3h2csHIXJvF/certifi/__init__.py
- tmp/gtb-audit/cache/archive-v0/QG7vi3h2csHIXJvF/certifi/__main__.py
- tmp/gtb-audit/cache/archive-v0/QG7vi3h2csHIXJvF/certifi/core.py
- tmp/gtb-audit/cache/archive-v0/QG7vi3h2csHIXJvF/certifi/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/QG7vi3h2csHIXJvF/certifi/tests/test_certify.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/__init__.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/__version__.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/_internal_utils.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/_types.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/adapters.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/api.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/auth.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/certs.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/compat.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/cookies.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/exceptions.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/help.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/hooks.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/models.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/packages.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/sessions.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/status_codes.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/structures.py
- tmp/gtb-audit/cache/archive-v0/TMWoDPPOhP2e0fNj/requests/utils.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/__init__.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/_cmp.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/_compat.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/_config.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/_funcs.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/_make.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/_next_gen.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/_version_info.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/converters.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/exceptions.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/filters.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/setters.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attr/validators.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attrs/__init__.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attrs/converters.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attrs/exceptions.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attrs/filters.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attrs/setters.py
- tmp/gtb-audit/cache/archive-v0/ed4fJQ6PvrxxaGXm/attrs/validators.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/__config__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_array_api_info.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_configtool.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_add_newdocs.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_add_newdocs_scalars.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_asarray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_dtype.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_dtype_ctypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_exceptions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_internal.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_methods.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_string_helpers.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_type_aliases.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/_ufunc_config.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/arrayprint.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/cversions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/defchararray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/einsumfunc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/fromnumeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/function_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/getlimits.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/memmap.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/multiarray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/numeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/numerictypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/overrides.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/printoptions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/records.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/shape_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/strings.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/_locales.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/_natype.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/examples/cython/setup.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/examples/limited_api/setup.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test__exceptions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_abc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_api.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_argparse.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_array_api_info.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_array_coercion.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_array_interface.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_arraymethod.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_arrayobject.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_arrayprint.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_casting_floatingpoint_errors.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_casting_unittests.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_conversion_utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_cpu_dispatcher.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_cpu_features.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_custom_dtypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_cython.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_datetime.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_defchararray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_deprecations.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_dlpack.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_dtype.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_einsum.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_errstate.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_extint128.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_finfo.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_function_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_getlimits.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_half.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_hashtable.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_indexerrors.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_indexing.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_item_selection.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_limited_api.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_longdouble.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_mem_overlap.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_mem_policy.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_memmap.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_multiarray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_multiprocessing.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_multithreading.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_nditer.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_nep50_promotions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_numeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_numerictypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_overrides.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_print.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_protocols.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_records.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_scalar_ctors.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_scalar_methods.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_scalarbuffer.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_scalarinherit.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_scalarmath.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_scalarprint.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_shape_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_simd.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_simd_module.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_stringdtype.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_strings.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_ufunc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_umath.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_umath_accuracy.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_umath_complex.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/tests/test_unicode.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_core/umath.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_distributor_init.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_expired_attrs_2_0.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_globals.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_pyinstaller/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_pyinstaller/hook-numpy.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_pyinstaller/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_pyinstaller/tests/pyinstaller-smoke.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_pyinstaller/tests/test_pyinstaller.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_pytesttester.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_add_docstring.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_array_like.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_char_codes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_dtype_like.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_extended_precision.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_nbit.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_nbit_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_nested_sequence.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_scalars.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_shape.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_typing/_ufunc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_utils/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_utils/_conversions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_utils/_inspect.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/_utils/_pep440.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/char/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/conftest.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/_dtype.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/_dtype_ctypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/_internal.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/_multiarray_umath.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/_utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/arrayprint.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/defchararray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/einsumfunc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/fromnumeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/function_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/getlimits.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/multiarray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/numeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/numerictypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/overrides.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/records.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/shape_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/core/umath.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ctypeslib/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ctypeslib/_ctypeslib.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/doc/ufuncs.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/dtypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/exceptions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/__main__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/__version__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/_backends/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/_backends/_backend.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/_backends/_meson.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/_isocbind.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/_src_pyf.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/auxfuncs.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/capi_maps.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/cb_rules.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/cfuncs.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/common_rules.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/crackfortran.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/diagnose.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/f2py2e.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/f90mod_rules.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/func2subr.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/rules.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/symbolic.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_abstract_interface.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_array_from_pyobj.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_assumed_shape.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_block_docstring.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_callback.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_capi_maps.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_character.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_common.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_crackfortran.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_data.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_docs.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_f2cmap.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_f2py2e.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_inplace.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_isoc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_kind.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_mixed.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_modules.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_parameter.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_pyf_src.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_quoted_character.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_return_character.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_return_complex.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_return_integer.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_return_logical.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_return_real.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_routines.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_semicolon_split.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_size.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_string.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_symbolic.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/test_value_attrspec.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/tests/util.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/f2py/use_rules.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/fft/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/fft/_helper.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/fft/_pocketfft.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/fft/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/fft/tests/test_helper.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/fft/tests/test_pocketfft.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_array_utils_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_arraypad_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_arraysetops_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_arrayterator_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_datasource.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_format_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_function_base_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_histograms_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_index_tricks_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_iotools.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_nanfunctions_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_npyio_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_polynomial_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_scimath_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_shape_base_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_stride_tricks_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_twodim_base_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_type_check_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_ufunclike_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_user_array_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_utils_impl.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/_version.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/array_utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/format.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/introspect.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/mixins.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/npyio.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/recfunctions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/scimath.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/stride_tricks.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test__datasource.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test__iotools.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test__version.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_array_utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_arraypad.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_arraysetops.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_arrayterator.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_format.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_function_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_histograms.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_index_tricks.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_io.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_loadtxt.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_mixins.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_nanfunctions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_packbits.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_polynomial.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_recfunctions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_shape_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_stride_tricks.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_twodim_base.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_type_check.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_ufunclike.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/tests/test_utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/lib/user_array.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/linalg/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/linalg/_linalg.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/linalg/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/linalg/tests/test_deprecations.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/linalg/tests/test_linalg.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/linalg/tests/test_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/core.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/extras.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/mrecords.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_arrayobject.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_core.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_deprecations.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_extras.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_mrecords.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_old_ma.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/tests/test_subclassing.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/ma/testutils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matlib.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/defmatrix.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/test_defmatrix.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/test_interaction.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/test_masked_matrix.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/test_matrix_linalg.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/test_multiarray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/test_numeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/matrixlib/tests/test_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/_polybase.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/chebyshev.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/hermite.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/hermite_e.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/laguerre.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/legendre.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/polynomial.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/polyutils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_chebyshev.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_classes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_hermite.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_hermite_e.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_laguerre.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_legendre.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_polynomial.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_polyutils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_printing.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/polynomial/tests/test_symbol.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/_examples/cffi/extending.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/_examples/cffi/parse.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/_examples/numba/extending.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/_examples/numba/extending_distributions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/_pickle.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/data/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_direct.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_extending.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_generator_mt19937.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_generator_mt19937_regressions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_random.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_randomstate.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_randomstate_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_regression.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_seed_sequence.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/random/tests/test_smoke.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/rec/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/strings/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/_private/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/_private/extbuild.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/_private/utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/overrides.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/print_coercion_tables.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/testing/tests/test_utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test__all__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_configtool.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_ctypeslib.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_lazyloading.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_matlib.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_numpy_config.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_numpy_version.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_public_api.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_reloading.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_scripts.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/tests/test_warnings.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/mypy_plugin.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/__init__.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/arithmetic.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/array_constructors.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/array_like.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/arrayprint.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/arrayterator.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/bitwise_ops.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/comparisons.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/dtype.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/einsumfunc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/flatiter.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/fromnumeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/index_tricks.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/lib_user_array.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/lib_utils.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/lib_version.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/literal.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/ma.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/mod.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/modules.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/multiarray.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/ndarray_conversion.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/ndarray_misc.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/ndarray_shape_manipulation.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/nditer.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/numeric.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/numerictypes.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/random.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/recfunctions.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/scalars.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/shape.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/simple.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/ufunc_config.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/ufunclike.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/ufuncs.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/data/pass/warnings_and_errors.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/test_isfile.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/test_runtime.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/typing/tests/test_typing.py
- tmp/gtb-audit/cache/archive-v0/owpsRmNsYfcHc-r5/numpy/version.py
- tmp/gtb-audit/cache/archive-v0/rnGmLthbQDU8Zg4P/typing_extensions.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/__init__.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/converters.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/disambiguators.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/dispatch.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/errors.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/gen.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/__init__.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/bson.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/json.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/msgpack.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/orjson.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/pyyaml.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/tomlkit.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattr/preconf/ujson.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/__init__.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/_compat.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/_generics.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/cols.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/converters.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/disambiguators.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/dispatch.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/enums.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/errors.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/fns.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/gen/__init__.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/gen/_consts.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/gen/_generics.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/gen/_lc.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/gen/_shared.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/gen/typeddicts.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/literals.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/__init__.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/bson.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/cbor2.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/json.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/msgpack.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/msgspec.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/orjson.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/pyyaml.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/tomlkit.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/tomllib.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/preconf/ujson.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/strategies/__init__.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/strategies/_class_methods.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/strategies/_subclasses.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/strategies/_unions.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/subclasses.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/typealiases.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/types.py
- tmp/gtb-audit/cache/archive-v0/xIdujbCERKs7yfL6/cattrs/v.py
- tmp/gtb-audit/count.py
- tmp/gtb-audit/decoded/texture_audit.py
- tmp/gtb-audit/inspect_isolated.py
- tmp/gtb-audit/inspect_models.py
- tmp/gtb-audit/inspection-43-43/inspect_models.py
- tmp/gtb-audit/inspection-53-43/inspect_models.py
- tmp/gtb-audit/inspection-53-53/inspect_models.py
- tmp/gtb-audit/inspection-53-terrain/inspect_models.py
- tmp/gtb-audit/profile_selection.py
- tmp/gtb-audit/quality.py
- tmp/gtb-audit/real_index.py
- tmp/gtb-audit/recheck/texture_audit.py
- tmp/gtb-audit/recheck_payloads.py
- tmp/gtb-audit/refs_check.py
- tmp/gtb-audit/sample.py
- tmp/gtb-audit/texture_audit.py
- tmp/gtb-corners-sharp.py
- tmp/gtb-corners.py
- tmp/gtb-probe-normals.py
- tmp/gtb-second/audit.py
- tmp/gtb-second/count.py
- tmp/gtb-second/delta.py
- tmp/gtb-second/fx.py
- tmp/gtb-second/index.py
- tmp/gtb-second/probe.py
- tmp/gtb-second/real.py
- tmp/gtb-second/shaders/probe.py
- tmp/gtb-second/summarise.py
- tmp/gtb-shader-inspect/gtb_shader.py
- tmp/gtb-shader-inspect/gtb_shader2.py
- tmp/gtb-shader-inspect/gtb_shader3.py
- tmp/gtb-verify-source-index.py
- tmp/gtb_shader.py
- tmp/gtb_shader2.py
- tmp/gtb_shader3.py
- tmp/view-nodes-gtb.py
- workspace/GameToBlend/scripts/capture_blender_trail.py
- workspace/GameToBlend/scripts/compare_effect_reference.py
- workspace/GameToBlend/tests/__init__.py
- workspace/GameToBlend/tests/albedo_channels_render.py
- workspace/GameToBlend/tests/blender_render.py
- workspace/GameToBlend/tests/conftest.py
- workspace/GameToBlend/tests/fixture.py
- workspace/GameToBlend/tests/probe_bind_precision.py
- workspace/GameToBlend/tests/probe_native_retime.py
- workspace/GameToBlend/tests/probe_rig_face_append.py
- workspace/GameToBlend/tests/qualify.py
- workspace/GameToBlend/tests/reviewed_surfaces_blender.py
- workspace/GameToBlend/tests/terrain_preview_render.py
- workspace/GameToBlend/tests/test_action_audit.py
- workspace/GameToBlend/tests/test_action_override_ownership.py
- workspace/GameToBlend/tests/test_action_timing_edges.py
- workspace/GameToBlend/tests/test_activation.py
- workspace/GameToBlend/tests/test_albedo_channels.py
- workspace/GameToBlend/tests/test_analyzer_scan_edges.py
- workspace/GameToBlend/tests/test_ao_shadow_material.py
- workspace/GameToBlend/tests/test_audio_edge_cases.py
- workspace/GameToBlend/tests/test_audio_integrity.py
- workspace/GameToBlend/tests/test_bind_matrix_precision.py
- workspace/GameToBlend/tests/test_blend_publication.py
- workspace/GameToBlend/tests/test_blender_trail_capture.py
- workspace/GameToBlend/tests/test_category_overrides.py
- workspace/GameToBlend/tests/test_category_rules.py
- workspace/GameToBlend/tests/test_checkpoint_audit.py
- workspace/GameToBlend/tests/test_cleanup_index.py
- workspace/GameToBlend/tests/test_cleanup_interfaces.py
- workspace/GameToBlend/tests/test_cleanup_materials.py
- workspace/GameToBlend/tests/test_cli_timeout.py
- workspace/GameToBlend/tests/test_compile_completion_edges.py
- workspace/GameToBlend/tests/test_creator_variants.py
- workspace/GameToBlend/tests/test_cull_default_policy.py
- workspace/GameToBlend/tests/test_decorative_shadow_preview.py
- workspace/GameToBlend/tests/test_door_action_edges.py
- workspace/GameToBlend/tests/test_effect_reference_compare.py
- workspace/GameToBlend/tests/test_effect_source_spaces.py
- workspace/GameToBlend/tests/test_effects.py
- workspace/GameToBlend/tests/test_exact_root.py
- workspace/GameToBlend/tests/test_extended_uv.py
- workspace/GameToBlend/tests/test_extraction_completion.py
- workspace/GameToBlend/tests/test_fbx_append_takes.py
- workspace/GameToBlend/tests/test_fbx_recovery_status_edges.py
- workspace/GameToBlend/tests/test_fbx_reopen_audit_edges.py
- workspace/GameToBlend/tests/test_fbx_timing.py
- workspace/GameToBlend/tests/test_fbx_timing_edges.py
- workspace/GameToBlend/tests/test_fidelity_audit.py
- workspace/GameToBlend/tests/test_filtered_discovery_diagnostics.py
- workspace/GameToBlend/tests/test_geometry_edges.py
- workspace/GameToBlend/tests/test_gui_input_diagnostics.py
- workspace/GameToBlend/tests/test_gui_open_edges.py
- workspace/GameToBlend/tests/test_gui_result_batching.py
- workspace/GameToBlend/tests/test_historic_color_archive.py
- workspace/GameToBlend/tests/test_hold_action_evidence.py
- workspace/GameToBlend/tests/test_hold_publication.py
- workspace/GameToBlend/tests/test_index_evidence_edges.py
- workspace/GameToBlend/tests/test_input_integrity_audit.py
- workspace/GameToBlend/tests/test_light_edge_cases.py
- workspace/GameToBlend/tests/test_light_evidence.py
- workspace/GameToBlend/tests/test_line_fidelity_edges.py
- workspace/GameToBlend/tests/test_lod.py
- workspace/GameToBlend/tests/test_lod_native_edges.py
- workspace/GameToBlend/tests/test_material_fidelity_edges.py
- workspace/GameToBlend/tests/test_material_identity_edges.py
- workspace/GameToBlend/tests/test_material_policy.py
- workspace/GameToBlend/tests/test_material_socket_edges.py
- workspace/GameToBlend/tests/test_media_publication.py
- workspace/GameToBlend/tests/test_mesh_index_ranges.py
- workspace/GameToBlend/tests/test_morph_reopen_edges.py
- workspace/GameToBlend/tests/test_native_animation_boundaries.py
- workspace/GameToBlend/tests/test_native_append_retime.py
- workspace/GameToBlend/tests/test_native_asset_categories.py
- workspace/GameToBlend/tests/test_native_payload_integrity.py
- workspace/GameToBlend/tests/test_next_action_bindings.py
- workspace/GameToBlend/tests/test_next_action_fidelity.py
- workspace/GameToBlend/tests/test_next_effect_capture_validation.py
- workspace/GameToBlend/tests/test_normal_precision.py
- workspace/GameToBlend/tests/test_operational_outcomes.py
- workspace/GameToBlend/tests/test_overlay_camera_edges.py
- workspace/GameToBlend/tests/test_package_asset_categories.py
- workspace/GameToBlend/tests/test_package_fbx_intake.py
- workspace/GameToBlend/tests/test_package_identity_edges.py
- workspace/GameToBlend/tests/test_package_limits.py
- workspace/GameToBlend/tests/test_package_path_edges.py
- workspace/GameToBlend/tests/test_package_selection.py
- workspace/GameToBlend/tests/test_packed_animation.py
- workspace/GameToBlend/tests/test_packed_clip_isolation.py
- workspace/GameToBlend/tests/test_pipeline.py
- workspace/GameToBlend/tests/test_preview_state_edges.py
- workspace/GameToBlend/tests/test_publication_requirements.py
- workspace/GameToBlend/tests/test_recovery_reporting.py
- workspace/GameToBlend/tests/test_reference_issue_evidence.py
- workspace/GameToBlend/tests/test_renderer_visibility.py
- workspace/GameToBlend/tests/test_retime_ownership_edges.py
- workspace/GameToBlend/tests/test_reviewed_surfaces.py
- workspace/GameToBlend/tests/test_rgb48_edges.py
- workspace/GameToBlend/tests/test_rgba64_decode.py
- workspace/GameToBlend/tests/test_rig_edges_0700.py
- workspace/GameToBlend/tests/test_rigid_skin_encoding.py
- workspace/GameToBlend/tests/test_scene_mixed_scope.py
- workspace/GameToBlend/tests/test_setup.py
- workspace/GameToBlend/tests/test_shadow_cast_edges.py
- workspace/GameToBlend/tests/test_sort_cli.py
- workspace/GameToBlend/tests/test_source_graph_relative_paths.py
- workspace/GameToBlend/tests/test_source_output_separation.py
- workspace/GameToBlend/tests/test_source_use_queue.py
- workspace/GameToBlend/tests/test_sprite_atlas.py
- workspace/GameToBlend/tests/test_sprite_edge_cases.py
- workspace/GameToBlend/tests/test_static_preview.py
- workspace/GameToBlend/tests/test_streamed_scene_diagnostics.py
- workspace/GameToBlend/tests/test_texture_precision.py
- workspace/GameToBlend/tests/test_thumbnail_framing.py
- workspace/GameToBlend/tests/test_toolchain_identity.py
- workspace/GameToBlend/tests/test_unity_discovery_errors.py
- workspace/GameToBlend/tests/test_unity_edge_cases.py
- workspace/GameToBlend/tests/test_unityfs_intake.py
- workspace/GameToBlend/tests/test_unitypackage.py
- workspace/GameToBlend/tests/test_unverified_effect_material.py
- workspace/GameToBlend/tests/test_urp_cull_edges.py
- workspace/GameToBlend/tests/test_urp_cull_inherited.py
- workspace/GameToBlend/tests/test_uv_reopen_audit_edges.py
- workspace/GameToBlend/tests/test_verified_reuse.py
- workspace/GameToBlend/tests/test_visual_frontier_existing.py
- workspace/GameToBlend/tests/test_visual_hold_frontier.py
- workspace/GameToBlend/tests/test_visual_hold_overlay.py
- workspace/GameToBlend/tests/test_visual_hold_queue.py
- workspace/GameToBlend/tests/test_wz_emission_color.py
- workspace/GameToBlend/tests/test_wz_terrain_material.py

## Individual recorded test results

Each heading identifies the original JUnit evidence file. Each row gives outcome, test ID and duration. Consult the XML for full traces. Later failing focused tests above take precedence for their respective runs.

### tmp/gtb-second/pre.xml

```text
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-images-v1] 4.141s
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-all-v1] 4.218s
PASS tests.test_action_override_ownership::test_conflicting_replacements_for_same_original_are_held 0.134s
PASS tests.test_action_override_ownership::test_distinct_originals_can_share_the_same_replacement 0.111s
PASS tests.test_action_timing_edges::test_packed_stream_preserves_authored_steps_close_to_clip_boundaries 0.000s
PASS tests.test_action_timing_edges::test_packed_dense_clip_does_not_duplicate_rounding_neighbor 0.000s
PASS tests.test_action_timing_edges::test_blender_round_trip_preserves_or_rejects_boundary_steps 0.613s
PASS tests.test_activation::test_activation_playback[pack-images-v1] 4.190s
PASS tests.test_activation::test_activation_playback[pack-all-v1] 4.790s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[source-index] 0.192s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[hold-report] 0.164s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque] 6.718s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout] 6.177s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness] 6.041s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Standard] 6.570s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit] 6.630s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Standard] 6.727s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit] 7.151s
PASS tests.test_analyzer_scan_edges::test_directory_scan_prunes_git_metadata_before_traversal 0.002s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[False] 0.113s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[True] 0.107s
PASS tests.test_ao_shadow_material::test_shadow_gate_does_not_apply_to_an_unrelated_surface 0.000s
PASS tests.test_audio_edge_cases::test_ogg_exports_original_bytes 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[magic-only] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-segment-table] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-final-packet] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[complete-pages-without-eos] 0.002s
PASS tests.test_audio_integrity::test_streamed_wav_exports_original_bytes_with_odd_metadata 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[truncated-stream] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-audio-data] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-format] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[chunk-claims-more-than-container] 0.003s
PASS tests.test_bind_matrix_precision::test_near_axis_bind_pose_and_skin_match_after_reopen_and_append 0.679s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[asset.blend] 0.002s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[sheet.png] 0.002s
PASS tests.test_blend_publication::test_post_validation_source_change_is_rejected 0.002s
PASS tests.test_blend_publication::test_valid_pair_publishes_both_checksums 0.002s
PASS tests.test_blend_publication::test_preexisting_destination_is_not_destroyed_on_pair_conflict 0.002s
PASS tests.test_blend_publication::test_second_link_failure_rolls_back_first_candidate 0.002s
PASS tests.test_blend_publication::test_preview_created_during_copy_is_never_replaced 0.002s
PASS tests.test_blend_publication::test_publication_does_not_require_hardlinks_when_atomic_rename_is_supported 0.002s
PASS tests.test_blend_publication::test_atomic_rename_fallback_never_overwrites_a_destination 0.001s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_reopened_blender_capture_reads_evaluated_geometry_at_two_ticks 1.239s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_uninstrumented_evaluated_mesh_leaves_no_capture 0.949s
PASS tests.test_category_overrides::test_no_file_and_empty_object_are_legal 0.002s
PASS tests.test_category_overrides::test_exact_supported_labels_and_stable_ids_are_preserved 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","aaaaaaaaaaaaaaaaaaaaaaaa":"Objects"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","\\u0061aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":-JSON] 0.002s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[["Animals"]-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[null-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"AAAAAAAAAAAAAAAAAAAAAAAA":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa*":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"folder/Chicken":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"animals"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Textures"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals "}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":["Animals"]}-category] 0.001s
PASS tests.test_category_overrides::test_invalid_utf8_is_rejected_with_filename 0.001s
PASS tests.test_category_overrides::test_even_whitespace_only_oversize_is_rejected 0.003s
PASS tests.test_category_overrides::test_missing_file_is_an_os_error_with_filename 0.001s
PASS tests.test_category_overrides::test_directory_is_rejected_as_not_a_regular_config_file 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChickenWhite-Animals] 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[01_AtlanticSalmon-LOD2-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[BirdBlue-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[VFXSmoke2-VFX] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[NPCGuard07-Characters] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ShedDoor-Objects] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[OakTree2-Nature] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Experimental_001-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChairChicken-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Sunfishery-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Cathedral-Unsorted] 0.000s
PASS tests.test_category_rules::test_closest_exact_directory_wins_over_name_and_outer_directory 0.000s
PASS tests.test_category_rules::test_path_basename_and_similar_segments_are_not_category_evidence 0.000s
PASS tests.test_category_rules::test_path_alias_conflict_is_order_independent_and_not_resolved_by_name 0.000s
PASS tests.test_category_rules::test_agreeing_path_aliases_win_over_name 0.000s
PASS tests.test_category_rules::test_explicit_override_wins_even_on_conflicting_paths 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Not a category] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[objects] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Textures] 0.000s
PASS tests.test_category_rules::test_compatibility_wrapper_returns_category_without_basis 0.000s
PASS tests.test_checkpoint_audit::test_manifest_reports_missing_changed_unexpected_paths 0.002s
PASS tests.test_checkpoint_audit::test_inventory_ignores_only_build_caches_and_rejects_symlink 0.001s
PASS tests.test_checkpoint_audit::test_verify_fails_on_forged_manifest_and_never_writes 0.003s
PASS tests.test_checkpoint_audit::test_verify_rejects_symlink_manifest 0.002s
PASS tests.test_checkpoint_audit::test_trusted_pin_rejects_self_consistent_replacement 0.002s
PASS tests.test_checkpoint_audit::test_record_does_not_write_manifest_with_unsupported_path 0.001s
PASS tests.test_cleanup_index::test_index_worker_request_and_enrichment_keep_existing_contract 0.016s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[index-required0-900] 0.001s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[run-required1-900] 0.001s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[False] 0.000s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[True] 0.000s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[17-H-H] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[20-I-I] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[74-H-f] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[73-H-f] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-index-options0-source_index] 0.002s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-index-options0-source_index] 0.002s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_index_positive_timeout_forwarded 0.002s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[hashes] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[file] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[preview] 0.003s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-missing] 0.009s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-hash] 0.009s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-missing] 0.009s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-hash] 0.008s
PASS tests.test_creator_variants::test_fbxs_and_prefabs_use_exact_mesh_set_and_keep_distinct_slots 0.000s
PASS tests.test_creator_variants::test_owner_lookup_passes_public_index_and_retains_renderer_slots 1.306s
PASS tests.test_cull_default_policy::test_inherited_back_and_authored_back_share_the_rendered_visibility 0.001s
PASS tests.test_cull_default_policy::test_valid_override_wins_without_shader_default 0.000s
PASS tests.test_cull_default_policy::test_invalid_override_does_not_fall_back_to_supported_shader_default 0.000s
PASS tests.test_cull_default_policy::test_non_urp_material_ignores_urp_shader_evidence 0.007s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-2] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-2] 0.000s
PASS tests.test_decorative_shadow_preview::test_isolated_decorative_ao_leaf_becomes_explicit_partial_preview 0.160s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[False-standalone] 0.104s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-animated] 0.186s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-different-name] 0.126s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-mixed-materials] 0.104s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-shadow-only] 0.104s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-lod] 0.107s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-has-child] 0.104s
PASS tests.test_decorative_shadow_preview::test_omission_is_published_as_preview_not_ready 5.813s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[False] 0.130s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[True] 0.150s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[literal] 0.110s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[empty] 0.115s
PASS tests.test_effect_reference_compare.ComparisonTests::test_capture_contract_rejects_incompatible_metadata 0.002s
PASS tests.test_effect_reference_compare.ComparisonTests::test_cli_exit_codes_and_untrusted_provenance_disclaimer 0.092s
PASS tests.test_effect_reference_compare.ComparisonTests::test_empty_candidate_is_mismatch_not_a_match 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_keyed_match_with_tolerance 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_missing_ids_and_differences_in_geometry 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_empty_reference 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_incomplete_timing_or_geometry 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_sample_schedule_changes_even_when_samples_fit_new_step 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_trail_is_ordered_and_counts_points 0.001s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2021.3.34f1-None] 0.157s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2023.2.0f1-scale1] 0.232s
PASS tests.test_effect_source_spaces::test_nonfinite_line_uv_scale_holds_with_source_evidence 0.083s
PASS tests.test_effect_source_spaces::test_modern_line_uv_scale_after_reopen 1.631s
PASS tests.test_effects::test_unity_effect_source_evidence 1.563s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-27.5-27.5] 0.199s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-inf-Infinity] 0.198s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[False-27.5-None] 0.199s
PASS tests.test_effects::test_particle_mesh_renderer_serialized_evidence 0.196s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[True] 0.286s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[False] 0.194s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-images-v1] 3.996s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-all-v1] 3.510s
PASS tests.test_effects::test_disabled_line_renderer_preserves_viewport_state 4.245s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[0] 0.197s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[1] 0.196s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[2] 0.195s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-True] 0.195s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-False] 0.328s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-True] 0.216s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-False] 0.217s
PASS tests.test_exact_root::test_asset_id_selects_only_one_root 1.206s
PASS tests.test_exact_root::test_unknown_root_is_never_a_broad_build 1.281s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[one-wide-UV0-1 components] 0.080s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[nonfinite-UV0-non-finite] 0.079s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[packed-truncated-UV0, UV2, UV7-truncated payload] 0.112s
PASS tests.test_extended_uv::test_packed_channel_offsets_are_cumulative 0.083s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[extended-pack-images-v1] 1.066s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[packed-pack-all-v1] 1.055s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[0] 0.012s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[124] 0.012s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[-9] 0.013s
PASS tests.test_fbx_append_takes::test_rigged_fbx_preserves_both_importer_takes_after_collection_append 0.973s
PASS tests.test_fbx_append_takes::test_fbx_stashed_take_preserves_fractional_and_negative_frame_coordinates 0.532s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[None-0-empty_fbx] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic unvalidated candidate-0-validation_required] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic partial candidate-124-worker_failed] 0.003s
PASS tests.test_fbx_reopen_audit_edges::test_fbx_reopen_audit_detects_muted_motion_curve 0.618s
PASS tests.test_fbx_timing::test_fbx_keeps_source_frames_and_nonzero_take_start 1.593s
PASS tests.test_fbx_timing_edges::test_native_append_rejected_retime_preserves_trimmed_clip 0.607s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-half] 5.392s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-float] 5.333s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64] 5.079s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64-streamed] 4.981s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-images-v1] 4.372s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-all-v1] 4.081s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[root owner] 0.115s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[child] 0.206s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_wellformed_nonmatch_is_not_a_warning 0.112s
PASS tests.test_geometry_edges::test_loose_vertex_uv_survives_blend_reopen_and_asset_append 0.960s
PASS tests.test_gui_input_diagnostics::test_scene_only_index_shows_input_diagnostic_in_gui 0.001s
PASS tests.test_gui_open_edges::test_repeated_row_launch_shares_live_blender_but_distinct_asset_opens 0.002s
PASS tests.test_gui_open_edges::test_failed_launch_can_be_retried 0.001s
PASS tests.test_gui_open_edges::test_background_poll_reaps_exited_blender_windows_and_stops_when_empty 0.001s
PASS tests.test_gui_open_edges::test_missing_asset_does_not_launch_blender_or_block_future_open 0.001s
PASS tests.test_gui_result_batching::test_large_result_is_rendered_in_bounded_ui_ticks 0.001s
PASS tests.test_historic_color_archive::test_exact_full_ids_byte_hash_and_clear_limitations 0.002s
PASS tests.test_historic_color_archive::test_multiple_originals_can_point_to_one_asset 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts0] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts1] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts2] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts3] 0.002s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts4] 0.001s
PASS tests.test_historic_color_archive::test_pin_and_exact_allowlist_required 0.001s
PASS tests.test_historic_color_archive::test_scope_never_reads_unrelated_members 0.001s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[True] 0.114s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[False] 0.110s
PASS tests.test_hold_action_evidence::test_unsupported_loop_with_missing_source_binding_cannot_claim_samples 0.106s
PASS tests.test_hold_action_evidence::test_generic_root_local_transform_is_only_authored_source_evidence 0.106s
PASS tests.test_hold_action_evidence::test_motion_float_binding_is_not_treated_as_generic_root_evidence 0.141s
PASS tests.test_hold_action_evidence::test_shared_source_clip_retains_each_nested_animator_owner_separately 0.109s
PASS tests.test_hold_action_evidence::test_generic_root_flag_without_an_exact_root_euler_target_stays_unproved 0.105s
PASS tests.test_hold_action_evidence::test_unknown_visual_scalar_never_claims_root_clip_parity 0.107s
PASS tests.test_hold_publication::test_distinct_hold_entries_with_shared_id_prefix_keep_their_own_reports 0.001s
PASS tests.test_index_evidence_edges::test_index_routes_static_lod_as_preview_evidence 0.379s
PASS tests.test_index_evidence_edges::test_index_routes_material_and_animation_previews_without_reclassifying_holds 0.116s
PASS tests.test_index_evidence_edges::test_index_keeps_clean_source_pass_without_preview_diagnostic 0.110s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[direct] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[symlink] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[hardlink] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-database] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-database] 0.002s
PASS tests.test_input_integrity_audit::test_selected_native_bundle_protects_discovered_sibling_dependency 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[primary] 0.003s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[companion] 0.003s
PASS tests.test_input_integrity_audit::test_game_folder_symlink_is_rejected_before_creating_database 0.002s
PASS tests.test_input_integrity_audit::test_single_selected_file_allows_separate_sibling_destinations 0.184s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary0-errors0-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary1-errors1-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary2-errors2-0] 0.001s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary3-errors3-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary4-errors4-0] 0.001s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-True] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-False] 0.006s
PASS tests.test_light_evidence::test_root_discovery_keeps_source_light_without_certifying_playback 0.010s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[True] 0.072s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[False] 0.074s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides0] 0.133s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides1] 0.080s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides2] 0.083s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[index] 0.233s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[export] 0.331s
PASS tests.test_lod::test_compiled_lod_source_provenance_and_hold 1.265s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-images-v1] 6.011s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-all-v1] 5.873s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-images-v1] 3.631s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-all-v1] 3.324s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-100] 0.085s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-200] 0.086s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-300] 0.084s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-400] 0.084s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-100] 0.086s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-200] 0.253s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-300] 0.087s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-400] 0.087s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[False] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[True] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_hdr_product_after_blender_reopen 0.505s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords0] 0.001s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords1] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[1-keywords2] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_metallic_preview_keeps_expected_metallic_inputs 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_fallback_survives_blender_reopen 0.479s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWar] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[nan] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[-inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[color] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[scale] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[offset] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Texture-expected_tint0-expected_slots0] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Color-expected_tint1-expected_slots1] 0.000s
PASS tests.test_material_socket_edges::test_muted_base_tint_changes_render_and_fails_reopen_verification 0.539s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-False] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-True] 0.001s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-False] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-True] 0.002s
PASS tests.test_media_publication::test_file_copy_publishes_verified_bytes_and_deduplicates 0.002s
PASS tests.test_media_publication::test_conflicting_media_keeps_first_verified_record_and_bytes 0.002s
PASS tests.test_media_publication::test_media_can_publish_without_hardlinks 0.002s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid16-None] 0.093s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid32-None] 0.087s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[short_triangle-not a multiple of 3] 0.096s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned-2-byte index offset] 0.087s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned32-4-byte index offset] 0.090s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[past_end-exceed the 180-index buffer] 0.085s
PASS tests.test_morph_reopen_edges::test_native_morph_reopens_and_appends_with_live_relative_deformation 0.713s
PASS tests.test_native_animation_boundaries::test_dense_authored_start_and_next_sample_survive_append 1.633s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[0-True] 1.606s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[1-False] 1.561s
PASS tests.test_native_animation_boundaries::test_legacy_unsupported_inherited_wrap_holds_before_build 0.103s
PASS tests.test_native_append_retime::test_native_collection_append_retimes_from_seconds 0.667s
PASS tests.test_native_asset_categories::test_native_category_path_name_override_and_spec_agree 0.493s
PASS tests.test_native_asset_categories::test_native_effect_name_and_manual_override_preserve_metadata 0.386s
PASS tests.test_native_asset_categories::test_native_authored_effect_path_wins_over_name 0.206s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-../b/paint.resS-b/paint.resS] 0.080s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-..\\b\\paint.resS-b/paint.resS] 0.080s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-./nested/paint.resS-a/nested/paint.resS] 0.078s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-nested/paint.resS-a/nested/paint.resS] 0.082s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-paint.resS-a/paint.resS] 0.080s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-../b/paint.resS-b/paint.resS] 0.083s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-..\\b\\paint.resS-b/paint.resS] 0.196s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-./nested/paint.resS-a/nested/paint.resS] 0.086s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-nested/paint.resS-a/nested/paint.resS] 0.082s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-paint.resS-a/paint.resS] 0.080s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../missing/paint.resS-0-64] 0.079s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../../paint.resS-0-64] 0.079s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-..\\missing\\paint.resS-0-64] 0.135s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-/a/paint.resS-0-64] 0.087s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-C:/a/paint.resS-0-64] 0.103s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-archive:/unknown/paint.resS-0-64] 0.105s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-1-64] 0.187s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-0-0] 0.120s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../missing/paint.resS-0-64] 0.102s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../../paint.resS-0-64] 0.096s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-..\\missing\\paint.resS-0-64] 0.087s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-/a/paint.resS-0-64] 0.089s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-C:/a/paint.resS-0-64] 0.331s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-archive:/unknown/paint.resS-0-64] 0.087s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-1-64] 0.090s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-0-0] 0.092s
PASS tests.test_native_payload_integrity::test_nonlocal_bare_stream_is_ambiguous 0.086s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-True] 0.005s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-False] 0.004s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[wrong-CAB-True] 0.004s
PASS tests.test_native_payload_integrity::test_texture_index_checks_bounds_without_reading_the_range 0.003s
PASS tests.test_native_payload_integrity::test_mesh_and_audio_use_exact_relative_payloads 0.088s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-False] 0.081s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-True] 0.079s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-False] 0.114s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-True] 0.091s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Floats-_Glossiness-0.5] 0.083s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Colors-_Color-value1] 0.085s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Mode-1] 0.085s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Metallic-1] 0.087s
PASS tests.test_native_payload_integrity::test_normalized_property_names_cannot_silently_repeat 0.000s
PASS tests.test_native_payload_integrity::test_single_null_texture_and_consistent_mixed_scalar_are_valid 0.080s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-False] 0.083s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-True] 0.091s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-False] 0.187s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-True] 0.079s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-False] 0.078s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-True] 0.084s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-False] 0.079s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-True] 0.078s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-False] 0.081s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-True] 0.081s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-False] 0.077s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-True] 0.082s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-False] 0.080s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-True] 0.079s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-4] 0.081s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-1] 0.080s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-4] 0.130s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-1] 0.087s
PASS tests.test_native_payload_integrity::test_valid_block_compressed_texture_uses_its_own_decoder 0.222s
PASS tests.test_native_payload_integrity::test_r16_roundtrip_payload_keeps_adjacent_unorm_values 0.081s
PASS tests.test_next_action_bindings::test_distinct_dense_frames_that_collapse_to_same_time_are_held 0.000s
PASS tests.test_next_action_bindings::test_dense_position_keeps_sample_major_bindings_at_nonzero_clip_origin 0.000s
PASS tests.test_next_action_fidelity::test_duplicate_streamed_initial_channel_is_not_resolved_last_writer_wins 0.000s
PASS tests.test_next_action_fidelity::test_disjoint_streamed_initial_records_preserve_pose_until_first_authored_key 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_accepts_tiny_step_and_small_numeric_noise 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_adjacent_tick_even_if_times_still_increase 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_falsely_matching_geometry_at_different_ticks 0.000s
PASS tests.test_normal_precision::test_recover_normal_encoding_without_relaxing_comparison 0.577s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[launch] 0.119s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[copy] 0.116s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Signal Tone-FILE] 0.116s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Survey Beacon-HOLD] 0.121s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Signal Tone-FILE] 0.125s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Survey Beacon-HOLD] 0.131s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Signal Tone-FILE] 0.119s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Survey Beacon-HOLD] 0.129s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Signal Tone-FILE] 0.180s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Survey Beacon-HOLD] 0.130s
PASS tests.test_operational_outcomes::test_recovery_reports_streamed_scene_exclusion_without_touching_ordinary_outputs 0.119s
PASS tests.test_operational_outcomes::test_gui_shows_recovery_as_a_separate_clickable_diagnostic 0.000s
PASS tests.test_operational_outcomes::test_recovery_sidecar_failure_keeps_core_output_and_links_to_index 0.224s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[miniature] 2.378s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[large] 2.135s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[True] 0.011s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[False] 0.012s
PASS tests.test_package_asset_categories::test_package_override_preserves_stable_identity_and_existing_alias 0.014s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[True] 0.009s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[False] 0.011s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-True] 0.009s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-False] 0.011s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-True] 0.010s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-False] 0.010s
PASS tests.test_package_fbx_intake::test_package_with_unrelated_external_fbx_publishes_both_models 5.740s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[True] 0.014s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[False] 0.012s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-False] 0.006s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-True] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-False] 0.006s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-False] 0.006s
PASS tests.test_package_limits::test_package_binary_member_limit 0.002s
PASS tests.test_package_limits::test_package_total_limit_counts_unselected_payloads 0.001s
PASS tests.test_package_limits::test_package_text_read_budget 0.002s
PASS tests.test_package_limits::test_package_accepts_inclusive_limits_and_keeps_bytes 0.002s
PASS tests.test_package_limits::test_package_rechecks_payload_limit_before_copy 0.002s
PASS tests.test_package_limits::test_package_limits_number_of_empty_entries 0.002s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[2] 0.002s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_limits_total_tar_metadata 0.001s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-False] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-True] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-False] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-True] 0.009s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Lit Panel-expected_materials0-expected_images0] 0.022s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[PanelSurface.mat-expected_materials1-expected_images1] 0.020s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Glow.png-expected_materials2-expected_images2] 0.018s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Casing-expected_materials3-expected_images3] 0.017s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Absent-expected_materials4-expected_images4] 0.016s
PASS tests.test_package_selection::test_selected_path_preserves_duplicate_material_and_error 0.013s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-False] 0.591s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-True] 0.644s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-False] 0.644s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-True] 0.584s
PASS tests.test_package_selection::test_filtered_model_does_not_suppress_cross_source_collision 0.014s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[gone] 0.006s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[duplicate] 0.008s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[same-size-path] 0.006s
PASS tests.test_package_selection::test_unknown_package_filter_is_held 0.010s
PASS tests.test_package_selection::test_package_trilinear_uses_disclosed_base_level_preview 0.011s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-images-v1] 3.933s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-all-v1] 4.000s
PASS tests.test_packed_animation::test_blend_shape_shading_deltas_use_preview_status 3.704s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-images-v1] 4.232s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-all-v1] 4.117s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-images-v1] 4.393s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-all-v1] 4.148s
PASS tests.test_packed_animation::test_morph_only_unresolved_bone_hash_is_hold 1.288s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[False] 0.132s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[True] 0.105s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[partial] 0.107s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[no-good] 0.107s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[bad-attribute] 0.106s
PASS tests.test_packed_clip_isolation::test_class95_binding_has_exact_runtime_validation_diagnostic 0.104s
PASS tests.test_packed_clip_isolation::test_partial_preview_publishes_verified_playback_only 3.530s
PASS tests.test_pipeline::test_unity_round_trip[pack-images-v1] 5.161s
PASS tests.test_pipeline::test_unity_round_trip[pack-all-v1] 5.386s
PASS tests.test_pipeline::test_unknown_and_selected_file 0.145s
PASS tests.test_pipeline::test_qualified_methods_reuse_training 0.010s
PASS tests.test_pipeline::test_input_permission_and_output_location 0.014s
PASS tests.test_pipeline::test_source_index_preserves_clip_links_without_exports 1.098s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Beacon Body-Survey Beacon-Beacon Body-Mesh] 1.358s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Lift Signal-Calibration Beacon-Lift Signal-AnimationClip] 1.200s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Slider-Calibration Beacon-None-None] 1.149s
PASS tests.test_pipeline::test_native_renderer_and_filter_ownership 6.024s
PASS tests.test_pipeline::test_native_preview_counts_as_cli_success 5.576s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-images-v1] 6.036s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-all-v1] 6.559s
PASS tests.test_pipeline::test_corrupt_history_keeps_original_and_allows_conversion 5.511s
PASS tests.test_pipeline::test_isolation_startup_error_is_not_an_asset_hold 0.145s
PASS tests.test_pipeline::test_interrupted_blender_worker_resumes_unstarted_assets 0.003s
PASS tests.test_pipeline::test_category_matches_mongolian_source_labels 0.000s
PASS tests.test_pipeline::test_installed_cli_defaults_use_xdg_paths 0.068s
PASS tests.test_pipeline::test_custom_material_preview_has_explicit_status 8.088s
PASS tests.test_pipeline::test_compiled_unity_packed_metallic_preview 5.715s
PASS tests.test_pipeline::test_wzcorewar_preview_preserves_declared_tint_and_emission_after_append 8.028s
PASS tests.test_pipeline::test_compiled_cutout_uses_texture_alpha_times_tint_after_reload 6.246s
PASS tests.test_pipeline::test_preview_uses_enabled_mesh_bounds_and_preserves_source_pivot 5.808s
PASS tests.test_pipeline::test_compiled_rgba_half_keeps_extended_range_in_packed_texture 5.417s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-images-v1] 6.379s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-all-v1] 6.714s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-images-v1] 6.066s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-all-v1] 5.933s
PASS tests.test_pipeline::test_legacy_quaternion_sign_jump_is_hold 1.453s
PASS tests.test_preview_state_edges::test_initially_inactive_preview_keeps_source_state 2.780s
PASS tests.test_publication_requirements::test_valid_hashes_do_not_mask_partial_worker_checks 0.002s
PASS tests.test_publication_requirements::test_feature_specific_checks_include_layer_mappings_and_fbx_owners 0.000s
PASS tests.test_recovery_reporting::test_missing_recovery_cli_reports_fix_and_does_not_start_worker 0.002s
PASS tests.test_recovery_reporting::test_successful_recovery_without_fbx_is_not_validation_pending 0.003s
PASS tests.test_recovery_reporting::test_recovered_candidates_remain_hold 0.004s
PASS tests.test_recovery_reporting::test_failed_recovery_mode_retains_exit_and_log 0.003s
PASS tests.test_reference_issue_evidence::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report 0.113s
PASS tests.test_reference_issue_evidence::test_ambiguity_reports_sorted_qualified_candidates_and_caps_list 0.001s
PASS tests.test_reference_issue_evidence::test_relative_resolution_keeps_exact_preference_and_separates_failure_types 0.000s
PASS tests.test_reference_issue_evidence::test_reference_audit_keeps_unique_records_only_and_bounds_per_asset 0.001s
PASS tests.test_reference_issue_evidence::test_candidate_identity_with_overlarge_chain_is_bounded_and_json_safe 0.000s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[4-Survey Beacon] 0.111s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[12-Calibration Beacon] 0.111s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-images-v1] 6.691s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-all-v1] 6.152s
PASS tests.test_retime_ownership_edges::test_retime_same_fps_still_requires_local_exclusive_scene_ownership 0.619s
PASS tests.test_retime_ownership_edges::test_nested_tagged_collections_do_not_retime_each_others_strips 0.466s
PASS tests.test_retime_ownership_edges::test_independent_collections_track_their_own_rates_across_repeated_retimes 0.619s
PASS tests.test_reviewed_surfaces::test_all_digests_are_reachable_and_match_a_single_shader 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[clamped-diffuse-v1] 0.001s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[diffuse-cutout-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[diffuse-emission-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[unlit-color-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[unlit-cutout-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[unlit-fx-cutout-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[unlit-nofog-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[unlit-vertex-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzblink-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzcutout-both-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzcutout-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzdiffuse-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzplant-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzreflect-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzwind-both-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_contracts_are_preview_only[wzwind-v1] 0.000s
PASS tests.test_reviewed_surfaces::test_surface_graphs_survive_append_and_evaluate_alpha 0.739s
PASS tests.test_rgb48_edges::test_rgb48_texture_preserves_distinct_channels_and_lsb_in_exr 0.004s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07-0-needs 30 bytes] 0.003s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07\xe8\x03-1-requires a linear] 0.004s
PASS tests.test_rgb48_edges::test_rgb48_packed_image_pixels_survive_blender_reopen 1.147s
PASS tests.test_rgba64_decode::test_rgba64_preserves_every_u16_value_and_little_endian_channel_order 0.020s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[-0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[--1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-True] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-1.0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[source6-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[not bytes-1] 0.000s
PASS tests.test_rig_edges_0700::test_native_skin_reopens_appends_and_rejects_disabled_deformation 0.707s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_absent_or_competing_storage_is_not_guessed 0.001s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_exact_scalar_index_encoding 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_explicit_weights_are_preserved 0.000s
PASS tests.test_scene_mixed_scope::test_marked_scene_with_unclassified_ordinary_sibling_is_not_labeled_scene_only 0.365s
PASS tests.test_scene_mixed_scope::test_conflicting_explicit_flags_quarantine_scene_members 0.005s
PASS tests.test_setup::test_setup_rejects_altered_dotnet_installer 0.039s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[4-Survey Beacon] 0.130s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[12-Calibration Beacon] 0.118s
PASS tests.test_shadow_cast_edges::test_shadow_off_through_isolated_pipeline 5.812s
PASS tests.test_shadow_cast_edges::test_shadow_off_after_reopen_and_append 52.119s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[run] 0.003s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[index] 0.002s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[run] 0.014s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[index] 0.004s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping0] 0.001s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping1] 0.001s
PASS tests.test_sort_cli::test_run_rejects_experience_db_at_override_file 0.004s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../b/dep.assets-b/dep.assets] 0.120s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[./nested/dep.assets-a/nested/dep.assets] 0.093s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[..\\b\\dep.assets-b/dep.assets] 0.092s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../missing/dep.assets-None] 0.188s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../../dep.assets-None] 0.212s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[dep.assets-a/dep.assets] 0.103s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[archive:/logical/dep.assets-a/dep.assets] 0.102s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[output] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[db] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[ancestor] 0.002s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[selected] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[hardlink] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[sibling_resource] 0.001s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[True] 0.006s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[False] 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_contradictory_renderer_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_duplicate_current_identity_rejected 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_explicit_coverage_accepts_a_different_source_scope 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_partial_mesh_coverage_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_pinned_fixture_and_exact_queue 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_raw_scene_filter_conflicts_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_reject_wrong_digest 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_stale_reason_rejected 0.001s
PASS tests.test_sprite_atlas::test_atlas_export_has_exact_color_alpha_and_source_ids 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[duplicate-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[missing-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tags-only-tags alone] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[invalid-atlas-incompatible reference] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[wrong-member-incompatible reference] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tight-packing] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[rotate-packing] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[out-of-bounds-beyond] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[variant-variant] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[trim-offset] 0.001s
PASS tests.test_sprite_atlas::test_atlas_keeps_embedded_alpha_without_split_texture 0.002s
PASS tests.test_sprite_atlas::test_atlas_rejects_wrong_sized_split_alpha 0.002s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1-FILE] 0.015s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[2-HOLD] 0.009s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[-1-HOLD] 0.009s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1.25-HOLD] 0.010s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[False] 0.227s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[True] 0.115s
PASS tests.test_streamed_scene_diagnostics::test_scene_filename_does_not_hide_native_errors 0.004s
PASS tests.test_streamed_scene_diagnostics::test_scene_only_diagnostic_is_published_without_fake_hold_or_recovery 0.014s
PASS tests.test_texture_precision::test_float_exr_stores_first_mip_top_down_and_keeps_original_channel_words 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides0-needs 80 bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides1-reports 65 payload bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides2-requires a linear] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_nonfinite_float_never_replaces_existing_output 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[nan] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[inf] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[-inf] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides0-needs 40 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides1-reports 31 payload bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides2-needs 32 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides5-Invalid mip count] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides6-requires a declared mip count] 0.001s
PASS tests.test_texture_precision::test_half_exr_keeps_base_mip_channel_words_from_valid_chain 0.003s
PASS tests.test_thumbnail_framing::test_thumbnail_fits_both_orientations 2.406s
PASS tests.test_toolchain_identity::test_decoder_dependency_changes_invalidate_qualification 0.000s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error0] 0.001s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error1] 0.001s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_surfaces_unexpected_errors 0.005s
PASS tests.test_unity_discovery_errors::test_name_discovery_surfaces_unexpected_errors 0.001s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-False] 0.090s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-True] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-True] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-True] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-False] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-False] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-False] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-True] 0.116s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-False] 0.352s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-True] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-False] 0.126s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-False] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-False] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-False] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-False] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-True] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-False] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-True] 0.084s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[7] 0.103s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[9] 0.229s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[False] 0.015s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[True] 0.016s
PASS tests.test_unityfs_intake::test_truncated_header[8] 0.018s
PASS tests.test_unityfs_intake::test_truncated_header[13] 0.015s
PASS tests.test_unityfs_intake::test_truncated_header[34] 0.014s
PASS tests.test_unityfs_intake::test_declared_size_exceeds_available_bytes 0.014s
PASS tests.test_unityfs_intake::test_other_bundle_signatures_delegated 0.001s
PASS tests.test_unityfs_intake::test_front_metadata_admitted 0.001s
PASS tests.test_unityfs_intake::test_worker_preflights_truncated_bundle_without_invoking_unitypy 0.107s
PASS tests.test_unityfs_intake::test_recovery_does_not_retry_rejected_bundle_with_another_parser 0.030s
PASS tests.test_unityfs_intake::test_recovery_waits_when_worker_produced_no_intake_verdict 0.030s
PASS tests.test_unityfs_intake::test_mixed_worker_preserves_good_inputs_and_rejection_evidence 0.114s
PASS tests.test_unityfs_intake::test_admitted_bundle_keeps_normal_recovery_route 0.181s
PASS tests.test_unitypackage::test_editor_package_to_blender[embedded] 6.314s
PASS tests.test_unitypackage::test_editor_package_to_blender[external] 6.346s
PASS tests.test_unitypackage::test_editor_package_to_blender[fbx-names] 5.898s
PASS tests.test_unitypackage::test_package_missing_texture_and_conflicting_slot_order 1.068s
PASS tests.test_unitypackage::test_mixed_directory_runs_both_adapters 8.469s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-ScannerSurface-PREVIEW] 5.457s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-UnmatchedSurface-HOLD] 2.902s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Unexpected)-ScannerSurface-HOLD] 2.515s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[oversized] 1.187s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[missing] 1.127s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[file-id] 0.915s
PASS tests.test_unitypackage::test_editor_package_keeps_original_texture_bytes 5.356s
PASS tests.test_unitypackage::test_package_rejects_duplicate_guid_member 0.002s
PASS tests.test_unitypackage::test_custom_material_ambiguous_base_texture_holds 0.000s
PASS tests.test_unitypackage::test_material_list_cannot_guess_between_same_named_fbx_files 0.942s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Standard-_METALLICGLOSSMAP-False] 6.891s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Universal Render Pipeline/Lit-_METALLICSPECGLOSSMAP-True] 5.782s
PASS tests.test_unitypackage::test_material_yaml_preserves_identifiers_and_rejects_duplicate_properties 0.001s
PASS tests.test_unitypackage::test_standard_scalar_ignores_obsolete_urp_smoothness_value 0.000s
PASS tests.test_unitypackage::test_urp_does_not_sample_obsolete_main_texture 0.000s
PASS tests.test_unitypackage::test_package_overflowing_material_scalar_does_not_poison_material_library 0.009s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[-1] 0.001s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[3000] 0.000s
PASS tests.test_unverified_effect_material::test_opaque_fallback_disclaimer_survives_blender_reopen 0.959s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[1-Front] 0.001s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[2-Back] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats2-ints2] 0.001s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_off_unset_and_standard_do_not_gain_directional_preview 0.000s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[0-False-BUILD] 0.157s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-False-HOLD] 0.161s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-False-HOLD] 0.124s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-True-BUILD] 0.129s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-True-BUILD] 0.107s
PASS tests.test_urp_cull_edges::test_reopened_materials_render_only_the_source_facing_sides 29.460s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[material-back] 0.109s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[inherited-back] 0.106s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[override] 0.110s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[inherited] 0.234s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-False] 0.103s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-True] 0.110s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-False] 0.103s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-True] 0.104s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[wrong-forward-binding] 0.104s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-gbuffer] 0.103s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-untagged-pass] 0.104s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-fixed-back] 0.104s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-different-property] 0.115s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-fixed-back] 0.111s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-different-property] 0.220s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_for_fixed_back_in_pass_with_disagreeing_color_tags 0.396s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[gbuffer] 0.108s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[untagged] 0.104s
PASS tests.test_urp_cull_inherited::test_explicit_off_does_not_need_shader_default_or_matching_shadow_pass 0.107s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-explicit] 0.104s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-inherited] 0.103s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-explicit] 0.107s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-inherited] 0.106s
PASS tests.test_urp_cull_inherited::test_urp_unlit_effective_off_still_builds_strict 0.105s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[lit] 27.027s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[unlit] 24.095s
PASS tests.test_uv_reopen_audit_edges::test_loose_vertex_normal_and_tangent_roundtrip 0.942s
PASS tests.test_verified_reuse::test_index_cache_is_invalidated_by_source_changes 2.508s
PASS tests.test_verified_reuse::test_verified_reuse_checks_pair_hashes_and_source 17.082s
PASS tests.test_visual_frontier_existing::test_exact_visible_same_root_find_validated_bytes 0.002s
PASS tests.test_visual_frontier_existing::test_wrong_source_texture_or_hash_cannot_suppress 0.002s
PASS tests.test_visual_frontier_existing::test_reject_nonlocal_artifact_paths_or_links 0.001s
PASS tests.test_visual_frontier_existing::test_unpinned_frontier_rejected 0.001s
PASS tests.test_visual_frontier_existing::test_explicit_scope_excludes_other_roots 0.002s
PASS tests.test_visual_hold_frontier::test_disjoint_root_does_not_create_ordinary_candidate 0.000s
PASS tests.test_visual_hold_frontier::test_intersection_matches_only_single_root_per_lane 0.000s
PASS tests.test_visual_hold_frontier::test_donor_duplicates_require_review_and_do_not_hide_other_root 0.000s
PASS tests.test_visual_hold_frontier::test_inactive_scene_hits_and_unchanged_reviews_are_not_prioritized 0.000s
PASS tests.test_visual_hold_frontier::test_no_cross_mesh_renderer_reuse_and_source_digest 0.000s
PASS tests.test_visual_hold_overlay::test_overlay_preserves_all_source_and_status_fields 0.000s
PASS tests.test_visual_hold_overlay::test_changed_reason_resurfaces 0.000s
PASS tests.test_visual_hold_overlay::test_missing_mark_resurfaces_and_impostors_fail 0.000s
PASS tests.test_visual_hold_queue::test_ordinary_donor_is_not_original_link_or_promotion 0.001s
PASS tests.test_visual_hold_queue::test_original_route_separate_and_existing_color_excluded 0.000s
PASS tests.test_visual_hold_queue::test_conflicting_authored_slots_not_selectable 0.000s
PASS tests.test_visual_hold_queue::test_duplicate_manifest_and_wrong_digest_rejected 0.001s
PASS tests.test_visual_hold_queue::test_nonscene_real_texture_with_exact_ownership_and_incomplete_rows 0.000s
PASS tests.test_visual_hold_queue::test_unresolved_and_non_contiguous_materials_do_not_prove_links 0.000s
PASS tests.test_visual_hold_queue::test_scene_witness_scope_and_archive_lineage_are_separate 0.001s
PASS tests.test_visual_hold_queue::test_reviewed_hold_is_deprioritized_without_dropping_counts 0.001s
PASS tests.test_visual_hold_queue::test_changed_ledger_reason_reopens_scope_and_stale_pins_reject 0.000s
PASS tests.test_visual_hold_queue::test_review_source_pin_and_duplicate_rows_fail_closed 0.000s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWar] 0.110s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWarNoFog] 0.110s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_EmissionMap-packed] 0.000s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_Emission_Texture-color] 0.000s
PASS tests.test_wz_emission_color::test_reviewed_ao_layers_and_emits_with_separate_uv_inputs 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_uses_declared_albedo_and_retains_unmapped_layer 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[None-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations1-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations2-False] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_does_not_promote_strict_or_opt_in_unverified_sibling 0.000s
PASS tests.test_wz_terrain_material::test_compiled_terrain_serialized_shader_controls_preview 0.203s
PASS tests.test_wz_terrain_material::test_terrain_preview_rgb_survives_packing_reopen_and_an_alpha_zero_texel 0.743s
PASS tests.test_wz_terrain_material::test_reviewed_terrain_pass_maps_independent_uv2_red_layer 0.000s
PASS tests.test_wz_terrain_material::test_reviewed_vertex_color_terrain_uses_second_texture_as_base 0.018s
```

### tmp/gtb-audit/pytest43.xml

```text
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-images-v1] 7.417s
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-all-v1] 6.058s
PASS tests.test_action_override_ownership::test_conflicting_replacements_for_same_original_are_held 0.206s
PASS tests.test_action_override_ownership::test_distinct_originals_can_share_the_same_replacement 0.145s
PASS tests.test_action_timing_edges::test_packed_stream_preserves_authored_steps_close_to_clip_boundaries 0.000s
PASS tests.test_action_timing_edges::test_packed_dense_clip_does_not_duplicate_rounding_neighbor 0.000s
PASS tests.test_action_timing_edges::test_blender_round_trip_preserves_or_rejects_boundary_steps 1.065s
PASS tests.test_activation::test_activation_playback[pack-images-v1] 6.746s
PASS tests.test_activation::test_activation_playback[pack-all-v1] 6.283s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[source-index] 0.140s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[hold-report] 0.138s
FAIL tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque] 6.131s
FAIL tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout] 6.060s
FAIL tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness] 6.548s
FAIL tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Standard] 6.266s
FAIL tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit] 6.210s
FAIL tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Standard] 6.134s
FAIL tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit] 6.929s
PASS tests.test_analyzer_scan_edges::test_directory_scan_prunes_git_metadata_before_traversal 0.002s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[False] 0.140s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[True] 0.170s
PASS tests.test_ao_shadow_material::test_shadow_gate_does_not_apply_to_an_unrelated_surface 0.000s
PASS tests.test_audio_edge_cases::test_ogg_exports_original_bytes 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[magic-only] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-segment-table] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-final-packet] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[complete-pages-without-eos] 0.002s
PASS tests.test_audio_integrity::test_streamed_wav_exports_original_bytes_with_odd_metadata 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[truncated-stream] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-audio-data] 0.004s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-format] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[chunk-claims-more-than-container] 0.003s
PASS tests.test_bind_matrix_precision::test_near_axis_bind_pose_and_skin_match_after_reopen_and_append 1.277s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[asset.blend] 0.003s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[sheet.png] 0.003s
PASS tests.test_blend_publication::test_post_validation_source_change_is_rejected 0.002s
PASS tests.test_blend_publication::test_valid_pair_publishes_both_checksums 0.003s
PASS tests.test_blend_publication::test_preexisting_destination_is_not_destroyed_on_pair_conflict 0.002s
PASS tests.test_blend_publication::test_second_link_failure_rolls_back_first_candidate 0.006s
PASS tests.test_blend_publication::test_preview_created_during_copy_is_never_replaced 0.002s
PASS tests.test_blend_publication::test_publication_does_not_require_hardlinks_when_atomic_rename_is_supported 0.002s
PASS tests.test_blend_publication::test_atomic_rename_fallback_never_overwrites_a_destination 0.001s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_reopened_blender_capture_reads_evaluated_geometry_at_two_ticks 2.283s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_uninstrumented_evaluated_mesh_leaves_no_capture 2.139s
PASS tests.test_category_overrides::test_no_file_and_empty_object_are_legal 0.001s
PASS tests.test_category_overrides::test_exact_supported_labels_and_stable_ids_are_preserved 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","aaaaaaaaaaaaaaaaaaaaaaaa":"Objects"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","\\u0061aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":-JSON] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[["Animals"]-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[null-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"AAAAAAAAAAAAAAAAAAAAAAAA":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa*":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"folder/Chicken":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"animals"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Textures"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals "}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":["Animals"]}-category] 0.001s
PASS tests.test_category_overrides::test_invalid_utf8_is_rejected_with_filename 0.001s
PASS tests.test_category_overrides::test_even_whitespace_only_oversize_is_rejected 0.003s
PASS tests.test_category_overrides::test_missing_file_is_an_os_error_with_filename 0.001s
PASS tests.test_category_overrides::test_directory_is_rejected_as_not_a_regular_config_file 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChickenWhite-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[01_AtlanticSalmon-LOD2-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[BirdBlue-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[VFXSmoke2-VFX] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[NPCGuard07-Characters] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ShedDoor-Objects] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[OakTree2-Nature] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Experimental_001-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChairChicken-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Sunfishery-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Cathedral-Unsorted] 0.000s
PASS tests.test_category_rules::test_closest_exact_directory_wins_over_name_and_outer_directory 0.000s
PASS tests.test_category_rules::test_path_basename_and_similar_segments_are_not_category_evidence 0.000s
PASS tests.test_category_rules::test_path_alias_conflict_is_order_independent_and_not_resolved_by_name 0.000s
PASS tests.test_category_rules::test_agreeing_path_aliases_win_over_name 0.000s
PASS tests.test_category_rules::test_explicit_override_wins_even_on_conflicting_paths 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Not a category] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[objects] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Textures] 0.000s
PASS tests.test_category_rules::test_compatibility_wrapper_returns_category_without_basis 0.000s
PASS tests.test_checkpoint_audit::test_manifest_reports_missing_changed_unexpected_paths 0.002s
PASS tests.test_checkpoint_audit::test_inventory_ignores_only_build_caches_and_rejects_symlink 0.001s
PASS tests.test_checkpoint_audit::test_verify_fails_on_forged_manifest_and_never_writes 0.003s
PASS tests.test_checkpoint_audit::test_verify_rejects_symlink_manifest 0.002s
PASS tests.test_checkpoint_audit::test_trusted_pin_rejects_self_consistent_replacement 0.002s
PASS tests.test_checkpoint_audit::test_record_does_not_write_manifest_with_unsupported_path 0.002s
PASS tests.test_cleanup_index::test_index_worker_request_and_enrichment_keep_existing_contract 0.015s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[index-required0-120] 0.001s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[run-required1-900] 0.001s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[False] 0.000s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[True] 0.000s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[17-H-H] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[20-I-I] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[74-H-f] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[73-H-f] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_index_positive_timeout_forwarded 0.001s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[hashes] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[file] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[preview] 0.003s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-missing] 0.036s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-hash] 0.011s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-missing] 0.010s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-hash] 0.009s
PASS tests.test_cull_default_policy::test_inherited_back_and_authored_back_share_the_rendered_visibility 0.000s
PASS tests.test_cull_default_policy::test_valid_override_wins_without_shader_default 0.000s
PASS tests.test_cull_default_policy::test_invalid_override_does_not_fall_back_to_supported_shader_default 0.000s
PASS tests.test_cull_default_policy::test_non_urp_material_ignores_urp_shader_evidence 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-2] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-2] 0.000s
PASS tests.test_decorative_shadow_preview::test_isolated_decorative_ao_leaf_becomes_explicit_partial_preview 0.183s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[False-standalone] 0.156s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-animated] 0.138s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-different-name] 0.222s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-mixed-materials] 0.138s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-shadow-only] 0.135s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-lod] 0.142s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-has-child] 0.156s
PASS tests.test_decorative_shadow_preview::test_omission_is_published_as_preview_not_ready 5.458s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[False] 0.139s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[True] 0.137s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[literal] 0.136s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[empty] 0.147s
PASS tests.test_effect_reference_compare.ComparisonTests::test_capture_contract_rejects_incompatible_metadata 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_cli_exit_codes_and_untrusted_provenance_disclaimer 0.131s
PASS tests.test_effect_reference_compare.ComparisonTests::test_empty_candidate_is_mismatch_not_a_match 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_keyed_match_with_tolerance 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_missing_ids_and_differences_in_geometry 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_empty_reference 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_incomplete_timing_or_geometry 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_sample_schedule_changes_even_when_samples_fit_new_step 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_trail_is_ordered_and_counts_points 0.000s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2021.3.34f1-None] 0.179s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2023.2.0f1-scale1] 0.267s
PASS tests.test_effect_source_spaces::test_nonfinite_line_uv_scale_holds_with_source_evidence 0.116s
PASS tests.test_effect_source_spaces::test_modern_line_uv_scale_after_reopen 4.328s
PASS tests.test_effects::test_unity_effect_source_evidence 1.418s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-27.5-27.5] 0.313s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-inf-Infinity] 0.258s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[False-27.5-None] 0.274s
PASS tests.test_effects::test_particle_mesh_renderer_serialized_evidence 0.262s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[True] 0.345s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[False] 0.250s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-images-v1] 5.235s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-all-v1] 5.149s
PASS tests.test_effects::test_disabled_line_renderer_preserves_viewport_state 6.190s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[0] 0.272s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[1] 0.266s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[2] 0.264s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-True] 0.329s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-False] 0.360s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-True] 0.269s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-False] 0.275s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[one-wide-UV0-1 components] 0.143s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[nonfinite-UV0-non-finite] 0.167s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[packed-truncated-UV0, UV2, UV7-truncated payload] 0.107s
PASS tests.test_extended_uv::test_packed_channel_offsets_are_cumulative 0.110s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[extended-pack-images-v1] 1.800s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[packed-pack-all-v1] 1.670s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[0] 0.013s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[124] 0.012s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[-9] 0.010s
FAIL tests.test_fbx_append_takes::test_rigged_fbx_preserves_both_importer_takes_after_collection_append 1.482s
PASS tests.test_fbx_append_takes::test_fbx_stashed_take_preserves_fractional_and_negative_frame_coordinates 1.183s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[None-0-empty_fbx] 0.004s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic unvalidated candidate-0-validation_required] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic partial candidate-124-worker_failed] 0.003s
PASS tests.test_fbx_reopen_audit_edges::test_fbx_reopen_audit_detects_muted_motion_curve 1.364s
PASS tests.test_fbx_timing::test_fbx_keeps_source_frames_and_nonzero_take_start 1.945s
PASS tests.test_fbx_timing_edges::test_native_append_rejected_retime_preserves_trimmed_clip 1.376s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-half] 6.199s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-float] 6.338s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64] 6.855s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64-streamed] 6.851s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-images-v1] 6.724s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-all-v1] 6.582s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[root owner] 0.144s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[child] 0.140s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_wellformed_nonmatch_is_not_a_warning 0.274s
PASS tests.test_geometry_edges::test_loose_vertex_uv_survives_blend_reopen_and_asset_append 1.919s
PASS tests.test_gui_input_diagnostics::test_scene_only_index_shows_input_diagnostic_in_gui 0.001s
PASS tests.test_gui_open_edges::test_repeated_row_launch_shares_live_blender_but_distinct_asset_opens 0.002s
PASS tests.test_gui_open_edges::test_failed_launch_can_be_retried 0.001s
PASS tests.test_gui_open_edges::test_background_poll_reaps_exited_blender_windows_and_stops_when_empty 0.001s
PASS tests.test_gui_open_edges::test_missing_asset_does_not_launch_blender_or_block_future_open 0.001s
PASS tests.test_gui_result_batching::test_large_result_is_rendered_in_bounded_ui_ticks 0.001s
PASS tests.test_historic_color_archive::test_exact_full_ids_byte_hash_and_clear_limitations 0.002s
PASS tests.test_historic_color_archive::test_multiple_originals_can_point_to_one_asset 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts0] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts1] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts2] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts3] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts4] 0.001s
PASS tests.test_historic_color_archive::test_pin_and_exact_allowlist_required 0.001s
PASS tests.test_historic_color_archive::test_scope_never_reads_unrelated_members 0.001s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[True] 0.137s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[False] 0.138s
PASS tests.test_hold_action_evidence::test_unsupported_loop_with_missing_source_binding_cannot_claim_samples 0.136s
PASS tests.test_hold_action_evidence::test_generic_root_local_transform_is_only_authored_source_evidence 0.168s
PASS tests.test_hold_action_evidence::test_motion_float_binding_is_not_treated_as_generic_root_evidence 0.192s
PASS tests.test_hold_action_evidence::test_shared_source_clip_retains_each_nested_animator_owner_separately 0.171s
PASS tests.test_hold_action_evidence::test_generic_root_flag_without_an_exact_root_euler_target_stays_unproved 0.166s
PASS tests.test_hold_action_evidence::test_unknown_visual_scalar_never_claims_root_clip_parity 0.136s
PASS tests.test_hold_publication::test_distinct_hold_entries_with_shared_id_prefix_keep_their_own_reports 0.002s
PASS tests.test_index_evidence_edges::test_index_routes_static_lod_as_preview_evidence 0.281s
PASS tests.test_index_evidence_edges::test_index_routes_material_and_animation_previews_without_reclassifying_holds 0.289s
PASS tests.test_index_evidence_edges::test_index_keeps_clean_source_pass_without_preview_diagnostic 0.134s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[direct] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[symlink] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[hardlink] 0.004s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-database] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-database] 0.002s
PASS tests.test_input_integrity_audit::test_selected_native_bundle_protects_discovered_sibling_dependency 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[primary] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[companion] 0.002s
PASS tests.test_input_integrity_audit::test_game_folder_symlink_is_rejected_before_creating_database 0.002s
PASS tests.test_input_integrity_audit::test_single_selected_file_allows_separate_sibling_destinations 0.374s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary0-errors0-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary1-errors1-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary2-errors2-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary3-errors3-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary4-errors4-0] 0.001s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-True] 0.008s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-False] 0.008s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-True] 0.008s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-False] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-True] 0.008s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-False] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-True] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-False] 0.008s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-True] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-False] 0.008s
PASS tests.test_light_evidence::test_root_discovery_keeps_source_light_without_certifying_playback 0.012s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[True] 0.122s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[False] 0.092s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides0] 0.128s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides1] 0.118s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides2] 0.128s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[index] 0.312s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[export] 0.331s
PASS tests.test_lod::test_compiled_lod_source_provenance_and_hold 1.532s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-images-v1] 10.381s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-all-v1] 9.993s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-images-v1] 6.662s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-all-v1] 6.637s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-100] 0.120s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-200] 0.115s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-300] 0.120s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-400] 0.109s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-100] 0.145s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-200] 0.114s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-300] 0.114s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-400] 0.241s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[False] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[True] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_hdr_product_after_blender_reopen 1.190s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords0] 0.001s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords1] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[1-keywords2] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_metallic_preview_keeps_expected_metallic_inputs 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_fallback_survives_blender_reopen 1.046s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWar] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[nan] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[-inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[color] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[scale] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[offset] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Texture-expected_tint0-expected_slots0] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Color-expected_tint1-expected_slots1] 0.000s
PASS tests.test_material_socket_edges::test_muted_base_tint_changes_render_and_fails_reopen_verification 1.176s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-False] 0.003s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-True] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-False] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-True] 0.002s
PASS tests.test_media_publication::test_file_copy_publishes_verified_bytes_and_deduplicates 0.001s
PASS tests.test_media_publication::test_conflicting_media_keeps_first_verified_record_and_bytes 0.004s
PASS tests.test_media_publication::test_media_can_publish_without_hardlinks 0.002s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid16-None] 0.113s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid32-None] 0.111s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[short_triangle-not a multiple of 3] 0.104s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned-2-byte index offset] 0.106s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned32-4-byte index offset] 0.106s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[past_end-exceed the 180-index buffer] 0.126s
PASS tests.test_morph_reopen_edges::test_native_morph_reopens_and_appends_with_live_relative_deformation 1.305s
PASS tests.test_native_animation_boundaries::test_dense_authored_start_and_next_sample_survive_append 2.964s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[0-True] 3.481s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[1-False] 2.868s
PASS tests.test_native_animation_boundaries::test_legacy_unsupported_inherited_wrap_holds_before_build 0.197s
PASS tests.test_native_append_retime::test_native_collection_append_retimes_from_seconds 1.528s
PASS tests.test_native_asset_categories::test_native_category_path_name_override_and_spec_agree 0.540s
PASS tests.test_native_asset_categories::test_native_effect_name_and_manual_override_preserve_metadata 0.565s
PASS tests.test_native_asset_categories::test_native_authored_effect_path_wins_over_name 0.262s
PASS tests.test_next_action_bindings::test_distinct_dense_frames_that_collapse_to_same_time_are_held 0.000s
PASS tests.test_next_action_bindings::test_dense_position_keeps_sample_major_bindings_at_nonzero_clip_origin 0.000s
PASS tests.test_next_action_fidelity::test_duplicate_streamed_initial_channel_is_not_resolved_last_writer_wins 0.000s
PASS tests.test_next_action_fidelity::test_disjoint_streamed_initial_records_preserve_pose_until_first_authored_key 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_accepts_tiny_step_and_small_numeric_noise 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_adjacent_tick_even_if_times_still_increase 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_falsely_matching_geometry_at_different_ticks 0.000s
SKIP tests.test_normal_precision::test_recover_normal_encoding_without_relaxing_comparison 1.107s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[launch] 0.153s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[copy] 0.204s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Signal Tone-FILE] 0.170s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Survey Beacon-HOLD] 0.188s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Signal Tone-FILE] 0.157s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Survey Beacon-HOLD] 0.154s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Signal Tone-FILE] 0.284s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Survey Beacon-HOLD] 0.161s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Signal Tone-FILE] 0.152s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Survey Beacon-HOLD] 0.159s
PASS tests.test_operational_outcomes::test_recovery_reports_streamed_scene_exclusion_without_touching_ordinary_outputs 0.162s
PASS tests.test_operational_outcomes::test_gui_shows_recovery_as_a_separate_clickable_diagnostic 0.000s
PASS tests.test_operational_outcomes::test_recovery_sidecar_failure_keeps_core_output_and_links_to_index 0.170s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[miniature] 3.073s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[large] 3.185s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[True] 0.018s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[False] 0.012s
PASS tests.test_package_asset_categories::test_package_override_preserves_stable_identity_and_existing_alias 0.015s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[True] 0.009s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[False] 0.013s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-True] 0.013s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-False] 0.012s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-True] 0.009s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-False] 0.009s
PASS tests.test_package_fbx_intake::test_package_with_unrelated_external_fbx_publishes_both_models 6.747s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[True] 0.012s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[False] 0.013s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-True] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-False] 0.006s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-True] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-True] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-False] 0.005s
PASS tests.test_package_limits::test_package_binary_member_limit 0.001s
PASS tests.test_package_limits::test_package_total_limit_counts_unselected_payloads 0.001s
PASS tests.test_package_limits::test_package_text_read_budget 0.001s
PASS tests.test_package_limits::test_package_accepts_inclusive_limits_and_keeps_bytes 0.002s
PASS tests.test_package_limits::test_package_rechecks_payload_limit_before_copy 0.002s
PASS tests.test_package_limits::test_package_limits_number_of_empty_entries 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[2] 0.002s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[2] 0.002s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[1] 0.002s
PASS tests.test_package_limits::test_package_limits_total_tar_metadata 0.001s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-False] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-True] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-False] 0.009s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-True] 0.010s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-images-v1] 6.010s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-all-v1] 6.247s
PASS tests.test_packed_animation::test_blend_shape_shading_deltas_use_preview_status 4.951s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-images-v1] 6.244s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-all-v1] 6.822s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-images-v1] 6.085s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-all-v1] 6.079s
PASS tests.test_packed_animation::test_morph_only_unresolved_bone_hash_is_hold 1.541s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[False] 0.172s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[True] 0.165s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[partial] 0.139s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[no-good] 0.137s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[bad-attribute] 0.134s
PASS tests.test_packed_clip_isolation::test_class95_binding_has_exact_runtime_validation_diagnostic 0.253s
PASS tests.test_packed_clip_isolation::test_partial_preview_publishes_verified_playback_only 5.110s
PASS tests.test_pipeline::test_unity_round_trip[pack-images-v1] 6.354s
PASS tests.test_pipeline::test_unity_round_trip[pack-all-v1] 6.174s
PASS tests.test_pipeline::test_unknown_and_selected_file 0.411s
PASS tests.test_pipeline::test_qualified_methods_reuse_training 0.013s
PASS tests.test_pipeline::test_input_permission_and_output_location 0.019s
PASS tests.test_pipeline::test_source_index_preserves_clip_links_without_exports 1.267s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Beacon Body-Survey Beacon-Beacon Body-Mesh] 1.312s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Lift Signal-Calibration Beacon-Lift Signal-AnimationClip] 1.207s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Slider-Calibration Beacon-None-None] 1.069s
PASS tests.test_pipeline::test_native_renderer_and_filter_ownership 5.429s
PASS tests.test_pipeline::test_native_preview_counts_as_cli_success 5.037s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-images-v1] 6.261s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-all-v1] 6.295s
PASS tests.test_pipeline::test_corrupt_history_keeps_original_and_allows_conversion 5.139s
PASS tests.test_pipeline::test_isolation_startup_error_is_not_an_asset_hold 0.347s
PASS tests.test_pipeline::test_interrupted_blender_worker_resumes_unstarted_assets 0.003s
PASS tests.test_pipeline::test_category_matches_mongolian_source_labels 0.000s
PASS tests.test_pipeline::test_installed_cli_defaults_use_xdg_paths 0.059s
PASS tests.test_pipeline::test_custom_material_preview_has_explicit_status 8.438s
PASS tests.test_pipeline::test_compiled_unity_packed_metallic_preview 5.133s
PASS tests.test_pipeline::test_wzcorewar_preview_preserves_declared_tint_and_emission_after_append 8.064s
PASS tests.test_pipeline::test_compiled_cutout_uses_texture_alpha_times_tint_after_reload 7.235s
PASS tests.test_pipeline::test_preview_uses_enabled_mesh_bounds_and_preserves_source_pivot 6.613s
PASS tests.test_pipeline::test_compiled_rgba_half_keeps_extended_range_in_packed_texture 6.260s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-images-v1] 6.754s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-all-v1] 6.962s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-images-v1] 6.456s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-all-v1] 6.804s
PASS tests.test_pipeline::test_legacy_quaternion_sign_jump_is_hold 1.620s
PASS tests.test_preview_state_edges::test_initially_inactive_preview_keeps_source_state 3.258s
PASS tests.test_recovery_reporting::test_missing_recovery_cli_reports_fix_and_does_not_start_worker 0.002s
PASS tests.test_recovery_reporting::test_successful_recovery_without_fbx_is_not_validation_pending 0.002s
PASS tests.test_recovery_reporting::test_recovered_candidates_remain_hold 0.003s
PASS tests.test_recovery_reporting::test_failed_recovery_mode_retains_exit_and_log 0.002s
PASS tests.test_reference_issue_evidence::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report 0.140s
PASS tests.test_reference_issue_evidence::test_ambiguity_reports_sorted_qualified_candidates_and_caps_list 0.000s
PASS tests.test_reference_issue_evidence::test_relative_resolution_keeps_exact_preference_and_separates_failure_types 0.000s
PASS tests.test_reference_issue_evidence::test_reference_audit_keeps_unique_records_only_and_bounds_per_asset 0.001s
PASS tests.test_reference_issue_evidence::test_candidate_identity_with_overlarge_chain_is_bounded_and_json_safe 0.000s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[4-Survey Beacon] 0.130s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[12-Calibration Beacon] 0.131s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-images-v1] 7.778s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-all-v1] 7.534s
PASS tests.test_retime_ownership_edges::test_retime_same_fps_still_requires_local_exclusive_scene_ownership 1.219s
PASS tests.test_retime_ownership_edges::test_nested_tagged_collections_do_not_retime_each_others_strips 1.169s
PASS tests.test_retime_ownership_edges::test_independent_collections_track_their_own_rates_across_repeated_retimes 1.227s
PASS tests.test_rgb48_edges::test_rgb48_texture_preserves_distinct_channels_and_lsb_in_exr 0.006s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07-0-needs 30 bytes] 0.005s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07\xe8\x03-1-requires a linear] 0.005s
PASS tests.test_rgb48_edges::test_rgb48_packed_image_pixels_survive_blender_reopen 2.242s
PASS tests.test_rgba64_decode::test_rgba64_preserves_every_u16_value_and_little_endian_channel_order 0.016s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[-0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[--1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-True] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-1.0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[source6-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[not bytes-1] 0.000s
PASS tests.test_rig_edges_0700::test_native_skin_reopens_appends_and_rejects_disabled_deformation 1.342s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_absent_or_competing_storage_is_not_guessed 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_exact_scalar_index_encoding 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_explicit_weights_are_preserved 0.000s
PASS tests.test_scene_mixed_scope::test_marked_scene_with_unclassified_ordinary_sibling_is_not_labeled_scene_only 0.277s
PASS tests.test_scene_mixed_scope::test_conflicting_explicit_flags_quarantine_scene_members 0.007s
PASS tests.test_setup::test_setup_rejects_altered_dotnet_installer 0.034s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[4-Survey Beacon] 0.141s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[12-Calibration Beacon] 0.142s
PASS tests.test_shadow_cast_edges::test_shadow_off_through_isolated_pipeline 5.400s
FAIL tests.test_shadow_cast_edges::test_shadow_off_after_reopen_and_append 1.275s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[run] 0.002s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[index] 0.002s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[run] 0.013s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[index] 0.003s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping0] 0.001s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping1] 0.001s
PASS tests.test_sort_cli::test_run_rejects_experience_db_at_override_file 0.002s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../b/dep.assets-b/dep.assets] 0.120s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[./nested/dep.assets-a/nested/dep.assets] 0.124s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[..\\b\\dep.assets-b/dep.assets] 0.121s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../missing/dep.assets-None] 0.270s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../../dep.assets-None] 0.125s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[dep.assets-a/dep.assets] 0.120s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[archive:/logical/dep.assets-a/dep.assets] 0.121s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[output] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[db] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[ancestor] 0.002s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[selected] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[hardlink] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[sibling_resource] 0.001s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[True] 0.002s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[False] 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_contradictory_renderer_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_duplicate_current_identity_rejected 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_explicit_coverage_accepts_a_different_source_scope 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_partial_mesh_coverage_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_pinned_fixture_and_exact_queue 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_raw_scene_filter_conflicts_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_reject_wrong_digest 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_stale_reason_rejected 0.000s
PASS tests.test_sprite_atlas::test_atlas_export_has_exact_color_alpha_and_source_ids 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[duplicate-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[missing-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tags-only-tags alone] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[invalid-atlas-incompatible reference] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[wrong-member-incompatible reference] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tight-packing] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[rotate-packing] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[out-of-bounds-beyond] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[variant-variant] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[trim-offset] 0.001s
PASS tests.test_sprite_atlas::test_atlas_keeps_embedded_alpha_without_split_texture 0.002s
PASS tests.test_sprite_atlas::test_atlas_rejects_wrong_sized_split_alpha 0.002s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1-FILE] 0.016s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[2-HOLD] 0.011s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[-1-HOLD] 0.011s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1.25-HOLD] 0.011s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[False] 0.137s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[True] 0.136s
PASS tests.test_streamed_scene_diagnostics::test_scene_filename_does_not_hide_native_errors 0.004s
PASS tests.test_streamed_scene_diagnostics::test_scene_only_diagnostic_is_published_without_fake_hold_or_recovery 0.018s
PASS tests.test_texture_precision::test_float_exr_stores_first_mip_top_down_and_keeps_original_channel_words 0.002s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides0-needs 80 bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides1-reports 65 payload bytes] 0.002s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides2-requires a linear] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_nonfinite_float_never_replaces_existing_output 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[nan] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[inf] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[-inf] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides0-needs 40 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides1-reports 31 payload bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides2-needs 32 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides3-no stripped mips] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides5-Invalid mip count] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides6-requires a declared mip count] 0.001s
PASS tests.test_texture_precision::test_half_exr_keeps_base_mip_channel_words_from_valid_chain 0.002s
PASS tests.test_thumbnail_framing::test_thumbnail_fits_both_orientations 3.239s
PASS tests.test_toolchain_identity::test_decoder_dependency_changes_invalidate_qualification 0.000s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error0] 0.002s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error1] 0.001s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_surfaces_unexpected_errors 0.001s
PASS tests.test_unity_discovery_errors::test_name_discovery_surfaces_unexpected_errors 0.001s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-False] 0.121s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-True] 0.146s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-False] 0.130s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-True] 0.112s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-False] 0.121s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-True] 0.109s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-False] 0.113s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-True] 0.232s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-False] 0.114s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-True] 0.108s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-False] 0.107s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-True] 0.104s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-False] 0.107s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-True] 0.104s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-False] 0.111s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-True] 0.104s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-False] 0.109s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-True] 0.105s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-False] 0.110s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-True] 0.125s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-False] 0.107s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-True] 0.104s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-False] 0.110s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-True] 0.215s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-False] 0.105s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-True] 0.116s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-False] 0.107s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-True] 0.108s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[7] 0.131s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[9] 0.132s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[False] 0.017s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[True] 0.015s
PASS tests.test_unityfs_intake::test_truncated_header[8] 0.015s
PASS tests.test_unityfs_intake::test_truncated_header[13] 0.021s
PASS tests.test_unityfs_intake::test_truncated_header[34] 0.018s
PASS tests.test_unityfs_intake::test_declared_size_exceeds_available_bytes 0.018s
PASS tests.test_unityfs_intake::test_other_bundle_signatures_delegated 0.001s
PASS tests.test_unityfs_intake::test_front_metadata_admitted 0.001s
PASS tests.test_unityfs_intake::test_worker_preflights_truncated_bundle_without_invoking_unitypy 0.148s
PASS tests.test_unityfs_intake::test_recovery_does_not_retry_rejected_bundle_with_another_parser 0.028s
PASS tests.test_unityfs_intake::test_recovery_waits_when_worker_produced_no_intake_verdict 0.027s
PASS tests.test_unityfs_intake::test_mixed_worker_preserves_good_inputs_and_rejection_evidence 0.182s
PASS tests.test_unityfs_intake::test_admitted_bundle_keeps_normal_recovery_route 0.158s
PASS tests.test_unitypackage::test_editor_package_to_blender[embedded] 7.394s
PASS tests.test_unitypackage::test_editor_package_to_blender[external] 7.708s
PASS tests.test_unitypackage::test_editor_package_to_blender[fbx-names] 7.246s
PASS tests.test_unitypackage::test_package_missing_texture_and_conflicting_slot_order 1.049s
PASS tests.test_unitypackage::test_mixed_directory_runs_both_adapters 8.402s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-ScannerSurface-PREVIEW] 7.025s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-UnmatchedSurface-HOLD] 4.327s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Unexpected)-ScannerSurface-HOLD] 4.038s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[oversized] 1.142s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[missing] 0.860s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[file-id] 0.839s
PASS tests.test_unitypackage::test_editor_package_keeps_original_texture_bytes 6.285s
PASS tests.test_unitypackage::test_package_rejects_duplicate_guid_member 0.003s
PASS tests.test_unitypackage::test_custom_material_ambiguous_base_texture_holds 0.000s
PASS tests.test_unitypackage::test_material_list_cannot_guess_between_same_named_fbx_files 0.908s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Standard-_METALLICGLOSSMAP-False] 6.487s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Universal Render Pipeline/Lit-_METALLICSPECGLOSSMAP-True] 6.813s
PASS tests.test_unitypackage::test_material_yaml_preserves_identifiers_and_rejects_duplicate_properties 0.001s
PASS tests.test_unitypackage::test_standard_scalar_ignores_obsolete_urp_smoothness_value 0.000s
PASS tests.test_unitypackage::test_urp_does_not_sample_obsolete_main_texture 0.000s
PASS tests.test_unitypackage::test_package_overflowing_material_scalar_does_not_poison_material_library 0.009s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[-1] 0.000s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[3000] 0.000s
PASS tests.test_unverified_effect_material::test_opaque_fallback_disclaimer_survives_blender_reopen 1.330s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[1-Front] 0.001s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[2-Back] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_off_unset_and_standard_do_not_gain_directional_preview 0.000s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[0-False-BUILD] 0.151s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-False-HOLD] 0.139s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-False-HOLD] 0.142s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-True-BUILD] 0.246s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-True-BUILD] 0.138s
FAIL tests.test_urp_cull_edges::test_reopened_materials_render_only_the_source_facing_sides 1.261s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[material-back] 0.155s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[inherited-back] 0.143s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[override] 0.139s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[inherited] 0.164s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-False] 0.144s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-True] 0.170s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-False] 0.159s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-True] 0.141s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[wrong-forward-binding] 0.141s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-gbuffer] 0.144s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-untagged-pass] 0.271s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-fixed-back] 0.184s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-different-property] 0.198s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-fixed-back] 0.133s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-different-property] 0.137s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_for_fixed_back_in_pass_with_disagreeing_color_tags 0.172s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[gbuffer] 0.131s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[untagged] 0.141s
PASS tests.test_urp_cull_inherited::test_explicit_off_does_not_need_shader_default_or_matching_shadow_pass 0.168s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-explicit] 0.135s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-inherited] 0.144s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-explicit] 0.260s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-inherited] 0.149s
PASS tests.test_urp_cull_inherited::test_urp_unlit_effective_off_still_builds_strict 0.193s
FAIL tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[lit] 1.913s
FAIL tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[unlit] 1.989s
PASS tests.test_uv_reopen_audit_edges::test_loose_vertex_normal_and_tangent_roundtrip 2.195s
PASS tests.test_visual_frontier_existing::test_exact_visible_same_root_find_validated_bytes 0.004s
PASS tests.test_visual_frontier_existing::test_wrong_source_texture_or_hash_cannot_suppress 0.003s
PASS tests.test_visual_frontier_existing::test_reject_nonlocal_artifact_paths_or_links 0.002s
PASS tests.test_visual_frontier_existing::test_unpinned_frontier_rejected 0.001s
PASS tests.test_visual_frontier_existing::test_explicit_scope_excludes_other_roots 0.002s
PASS tests.test_visual_hold_frontier::test_disjoint_root_does_not_create_ordinary_candidate 0.000s
PASS tests.test_visual_hold_frontier::test_intersection_matches_only_single_root_per_lane 0.000s
PASS tests.test_visual_hold_frontier::test_donor_duplicates_require_review_and_do_not_hide_other_root 0.000s
PASS tests.test_visual_hold_frontier::test_inactive_scene_hits_and_unchanged_reviews_are_not_prioritized 0.001s
PASS tests.test_visual_hold_frontier::test_no_cross_mesh_renderer_reuse_and_source_digest 0.000s
PASS tests.test_visual_hold_overlay::test_overlay_preserves_all_source_and_status_fields 0.001s
PASS tests.test_visual_hold_overlay::test_changed_reason_resurfaces 0.000s
PASS tests.test_visual_hold_overlay::test_missing_mark_resurfaces_and_impostors_fail 0.000s
PASS tests.test_visual_hold_queue::test_ordinary_donor_is_not_original_link_or_promotion 0.001s
PASS tests.test_visual_hold_queue::test_original_route_separate_and_existing_color_excluded 0.000s
PASS tests.test_visual_hold_queue::test_conflicting_authored_slots_not_selectable 0.001s
PASS tests.test_visual_hold_queue::test_duplicate_manifest_and_wrong_digest_rejected 0.000s
PASS tests.test_visual_hold_queue::test_nonscene_real_texture_with_exact_ownership_and_incomplete_rows 0.000s
PASS tests.test_visual_hold_queue::test_unresolved_and_non_contiguous_materials_do_not_prove_links 0.000s
PASS tests.test_visual_hold_queue::test_scene_witness_scope_and_archive_lineage_are_separate 0.001s
PASS tests.test_visual_hold_queue::test_reviewed_hold_is_deprioritized_without_dropping_counts 0.007s
PASS tests.test_visual_hold_queue::test_changed_ledger_reason_reopens_scope_and_stale_pins_reject 0.001s
PASS tests.test_visual_hold_queue::test_review_source_pin_and_duplicate_rows_fail_closed 0.000s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWar] 0.230s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWarNoFog] 0.157s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_EmissionMap-packed] 0.000s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_Emission_Texture-color] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_uses_declared_albedo_and_retains_unmapped_layer 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[None-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations1-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations2-False] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_does_not_promote_strict_or_opt_in_unverified_sibling 0.000s
PASS tests.test_wz_terrain_material::test_compiled_terrain_serialized_shader_controls_preview 0.433s
FAIL tests.test_wz_terrain_material::test_terrain_preview_rgb_survives_packing_reopen_and_an_alpha_zero_texel 1.257s
```

### tmp/gtb-audit/pytest53.xml

```text
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-images-v1] 5.203s
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-all-v1] 4.476s
PASS tests.test_action_override_ownership::test_conflicting_replacements_for_same_original_are_held 0.186s
PASS tests.test_action_override_ownership::test_distinct_originals_can_share_the_same_replacement 0.154s
PASS tests.test_action_timing_edges::test_packed_stream_preserves_authored_steps_close_to_clip_boundaries 0.000s
PASS tests.test_action_timing_edges::test_packed_dense_clip_does_not_duplicate_rounding_neighbor 0.001s
PASS tests.test_action_timing_edges::test_blender_round_trip_preserves_or_rejects_boundary_steps 0.774s
PASS tests.test_activation::test_activation_playback[pack-images-v1] 4.944s
PASS tests.test_activation::test_activation_playback[pack-all-v1] 4.619s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[source-index] 0.117s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[hold-report] 0.115s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque] 6.369s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout] 6.296s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness] 5.992s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Standard] 6.973s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit] 6.834s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Standard] 6.628s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit] 7.010s
PASS tests.test_analyzer_scan_edges::test_directory_scan_prunes_git_metadata_before_traversal 0.002s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[False] 0.138s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[True] 0.106s
PASS tests.test_ao_shadow_material::test_shadow_gate_does_not_apply_to_an_unrelated_surface 0.000s
PASS tests.test_audio_edge_cases::test_ogg_exports_original_bytes 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[magic-only] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-segment-table] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-final-packet] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[complete-pages-without-eos] 0.002s
PASS tests.test_audio_integrity::test_streamed_wav_exports_original_bytes_with_odd_metadata 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[truncated-stream] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-audio-data] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-format] 0.004s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[chunk-claims-more-than-container] 0.003s
PASS tests.test_bind_matrix_precision::test_near_axis_bind_pose_and_skin_match_after_reopen_and_append 0.669s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[asset.blend] 0.002s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[sheet.png] 0.002s
PASS tests.test_blend_publication::test_post_validation_source_change_is_rejected 0.002s
PASS tests.test_blend_publication::test_valid_pair_publishes_both_checksums 0.002s
PASS tests.test_blend_publication::test_preexisting_destination_is_not_destroyed_on_pair_conflict 0.002s
PASS tests.test_blend_publication::test_second_link_failure_rolls_back_first_candidate 0.002s
PASS tests.test_blend_publication::test_preview_created_during_copy_is_never_replaced 0.002s
PASS tests.test_blend_publication::test_publication_does_not_require_hardlinks_when_atomic_rename_is_supported 0.003s
PASS tests.test_blend_publication::test_atomic_rename_fallback_never_overwrites_a_destination 0.001s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_reopened_blender_capture_reads_evaluated_geometry_at_two_ticks 1.103s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_uninstrumented_evaluated_mesh_leaves_no_capture 1.004s
PASS tests.test_category_overrides::test_no_file_and_empty_object_are_legal 0.001s
PASS tests.test_category_overrides::test_exact_supported_labels_and_stable_ids_are_preserved 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","aaaaaaaaaaaaaaaaaaaaaaaa":"Objects"}-duplicate] 0.005s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","\\u0061aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":-JSON] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[["Animals"]-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[null-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"AAAAAAAAAAAAAAAAAAAAAAAA":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa*":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"folder/Chicken":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"animals"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Textures"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals "}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":["Animals"]}-category] 0.001s
PASS tests.test_category_overrides::test_invalid_utf8_is_rejected_with_filename 0.001s
PASS tests.test_category_overrides::test_even_whitespace_only_oversize_is_rejected 0.004s
PASS tests.test_category_overrides::test_missing_file_is_an_os_error_with_filename 0.001s
PASS tests.test_category_overrides::test_directory_is_rejected_as_not_a_regular_config_file 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChickenWhite-Animals] 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[01_AtlanticSalmon-LOD2-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[BirdBlue-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[VFXSmoke2-VFX] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[NPCGuard07-Characters] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ShedDoor-Objects] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[OakTree2-Nature] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Experimental_001-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChairChicken-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Sunfishery-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Cathedral-Unsorted] 0.000s
PASS tests.test_category_rules::test_closest_exact_directory_wins_over_name_and_outer_directory 0.000s
PASS tests.test_category_rules::test_path_basename_and_similar_segments_are_not_category_evidence 0.000s
PASS tests.test_category_rules::test_path_alias_conflict_is_order_independent_and_not_resolved_by_name 0.000s
PASS tests.test_category_rules::test_agreeing_path_aliases_win_over_name 0.000s
PASS tests.test_category_rules::test_explicit_override_wins_even_on_conflicting_paths 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Not a category] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[objects] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Textures] 0.000s
PASS tests.test_category_rules::test_compatibility_wrapper_returns_category_without_basis 0.000s
PASS tests.test_checkpoint_audit::test_manifest_reports_missing_changed_unexpected_paths 0.002s
PASS tests.test_checkpoint_audit::test_inventory_ignores_only_build_caches_and_rejects_symlink 0.001s
PASS tests.test_checkpoint_audit::test_verify_fails_on_forged_manifest_and_never_writes 0.003s
PASS tests.test_checkpoint_audit::test_verify_rejects_symlink_manifest 0.002s
PASS tests.test_checkpoint_audit::test_trusted_pin_rejects_self_consistent_replacement 0.002s
PASS tests.test_checkpoint_audit::test_record_does_not_write_manifest_with_unsupported_path 0.002s
PASS tests.test_cleanup_index::test_index_worker_request_and_enrichment_keep_existing_contract 0.016s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[index-required0-120] 0.001s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[run-required1-900] 0.001s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[False] 0.000s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[True] 0.000s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[17-H-H] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[20-I-I] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[74-H-f] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[73-H-f] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_index_positive_timeout_forwarded 0.001s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[hashes] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[file] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[preview] 0.003s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-missing] 0.010s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-hash] 0.011s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-missing] 0.010s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-hash] 0.012s
PASS tests.test_cull_default_policy::test_inherited_back_and_authored_back_share_the_rendered_visibility 0.000s
PASS tests.test_cull_default_policy::test_valid_override_wins_without_shader_default 0.000s
PASS tests.test_cull_default_policy::test_invalid_override_does_not_fall_back_to_supported_shader_default 0.000s
PASS tests.test_cull_default_policy::test_non_urp_material_ignores_urp_shader_evidence 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-2] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-2] 0.000s
PASS tests.test_decorative_shadow_preview::test_isolated_decorative_ao_leaf_becomes_explicit_partial_preview 0.143s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[False-standalone] 0.107s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-animated] 0.109s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-different-name] 0.193s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-mixed-materials] 0.108s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-shadow-only] 0.106s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-lod] 0.116s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-has-child] 0.107s
PASS tests.test_decorative_shadow_preview::test_omission_is_published_as_preview_not_ready 5.483s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[False] 0.112s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[True] 0.106s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[literal] 0.149s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[empty] 0.176s
PASS tests.test_effect_reference_compare.ComparisonTests::test_capture_contract_rejects_incompatible_metadata 0.003s
PASS tests.test_effect_reference_compare.ComparisonTests::test_cli_exit_codes_and_untrusted_provenance_disclaimer 0.098s
PASS tests.test_effect_reference_compare.ComparisonTests::test_empty_candidate_is_mismatch_not_a_match 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_keyed_match_with_tolerance 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_missing_ids_and_differences_in_geometry 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_empty_reference 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_incomplete_timing_or_geometry 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_sample_schedule_changes_even_when_samples_fit_new_step 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_trail_is_ordered_and_counts_points 0.001s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2021.3.34f1-None] 0.312s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2023.2.0f1-scale1] 0.270s
PASS tests.test_effect_source_spaces::test_nonfinite_line_uv_scale_holds_with_source_evidence 0.076s
PASS tests.test_effect_source_spaces::test_modern_line_uv_scale_after_reopen 2.784s
PASS tests.test_effects::test_unity_effect_source_evidence 1.412s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-27.5-27.5] 0.219s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-inf-Infinity] 0.210s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[False-27.5-None] 0.226s
PASS tests.test_effects::test_particle_mesh_renderer_serialized_evidence 0.198s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[True] 0.302s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[False] 0.240s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-images-v1] 4.066s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-all-v1] 3.812s
PASS tests.test_effects::test_disabled_line_renderer_preserves_viewport_state 4.534s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[0] 0.237s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[1] 0.201s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[2] 0.196s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-True] 0.228s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-False] 0.329s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-True] 0.193s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-False] 0.239s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[one-wide-UV0-1 components] 0.079s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[nonfinite-UV0-non-finite] 0.080s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[packed-truncated-UV0, UV2, UV7-truncated payload] 0.080s
PASS tests.test_extended_uv::test_packed_channel_offsets_are_cumulative 0.083s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[extended-pack-images-v1] 0.913s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[packed-pack-all-v1] 1.030s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[0] 0.014s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[124] 0.012s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[-9] 0.012s
PASS tests.test_fbx_append_takes::test_rigged_fbx_preserves_both_importer_takes_after_collection_append 0.758s
PASS tests.test_fbx_append_takes::test_fbx_stashed_take_preserves_fractional_and_negative_frame_coordinates 0.563s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[None-0-empty_fbx] 0.004s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic unvalidated candidate-0-validation_required] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic partial candidate-124-worker_failed] 0.004s
PASS tests.test_fbx_reopen_audit_edges::test_fbx_reopen_audit_detects_muted_motion_curve 0.532s
PASS tests.test_fbx_timing::test_fbx_keeps_source_frames_and_nonzero_take_start 1.129s
PASS tests.test_fbx_timing_edges::test_native_append_rejected_retime_preserves_trimmed_clip 0.520s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-half] 5.139s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-float] 5.430s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64] 5.471s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64-streamed] 5.248s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-images-v1] 4.671s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-all-v1] 5.139s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[root owner] 0.106s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[child] 0.105s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_wellformed_nonmatch_is_not_a_warning 0.205s
PASS tests.test_geometry_edges::test_loose_vertex_uv_survives_blend_reopen_and_asset_append 1.079s
PASS tests.test_gui_input_diagnostics::test_scene_only_index_shows_input_diagnostic_in_gui 0.001s
PASS tests.test_gui_open_edges::test_repeated_row_launch_shares_live_blender_but_distinct_asset_opens 0.002s
PASS tests.test_gui_open_edges::test_failed_launch_can_be_retried 0.002s
PASS tests.test_gui_open_edges::test_background_poll_reaps_exited_blender_windows_and_stops_when_empty 0.002s
PASS tests.test_gui_open_edges::test_missing_asset_does_not_launch_blender_or_block_future_open 0.002s
PASS tests.test_gui_result_batching::test_large_result_is_rendered_in_bounded_ui_ticks 0.001s
PASS tests.test_historic_color_archive::test_exact_full_ids_byte_hash_and_clear_limitations 0.003s
PASS tests.test_historic_color_archive::test_multiple_originals_can_point_to_one_asset 0.002s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts0] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts1] 0.002s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts2] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts3] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts4] 0.002s
PASS tests.test_historic_color_archive::test_pin_and_exact_allowlist_required 0.001s
PASS tests.test_historic_color_archive::test_scope_never_reads_unrelated_members 0.001s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[True] 0.113s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[False] 0.133s
PASS tests.test_hold_action_evidence::test_unsupported_loop_with_missing_source_binding_cannot_claim_samples 0.107s
PASS tests.test_hold_action_evidence::test_generic_root_local_transform_is_only_authored_source_evidence 0.107s
PASS tests.test_hold_action_evidence::test_motion_float_binding_is_not_treated_as_generic_root_evidence 0.110s
PASS tests.test_hold_action_evidence::test_shared_source_clip_retains_each_nested_animator_owner_separately 0.109s
PASS tests.test_hold_action_evidence::test_generic_root_flag_without_an_exact_root_euler_target_stays_unproved 0.107s
PASS tests.test_hold_action_evidence::test_unknown_visual_scalar_never_claims_root_clip_parity 0.105s
PASS tests.test_hold_publication::test_distinct_hold_entries_with_shared_id_prefix_keep_their_own_reports 0.002s
PASS tests.test_index_evidence_edges::test_index_routes_static_lod_as_preview_evidence 0.235s
PASS tests.test_index_evidence_edges::test_index_routes_material_and_animation_previews_without_reclassifying_holds 0.222s
PASS tests.test_index_evidence_edges::test_index_keeps_clean_source_pass_without_preview_diagnostic 0.103s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[direct] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[symlink] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[hardlink] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-database] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-database] 0.002s
PASS tests.test_input_integrity_audit::test_selected_native_bundle_protects_discovered_sibling_dependency 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[primary] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[companion] 0.002s
PASS tests.test_input_integrity_audit::test_game_folder_symlink_is_rejected_before_creating_database 0.002s
PASS tests.test_input_integrity_audit::test_single_selected_file_allows_separate_sibling_destinations 0.560s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary0-errors0-2] 0.003s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary1-errors1-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary2-errors2-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary3-errors3-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary4-errors4-0] 0.001s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-True] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-False] 0.006s
PASS tests.test_light_evidence::test_root_discovery_keeps_source_light_without_certifying_playback 0.010s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[True] 0.073s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[False] 0.086s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides0] 0.084s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides1] 0.082s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides2] 0.080s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[index] 0.225s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[export] 0.229s
PASS tests.test_lod::test_compiled_lod_source_provenance_and_hold 1.220s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-images-v1] 6.085s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-all-v1] 5.897s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-images-v1] 3.536s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-all-v1] 3.752s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-100] 0.092s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-200] 0.091s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-300] 0.088s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-400] 0.089s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-100] 0.093s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-200] 0.089s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-300] 0.090s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-400] 0.114s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[False] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[True] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_hdr_product_after_blender_reopen 0.575s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords0] 0.001s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords1] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[1-keywords2] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_metallic_preview_keeps_expected_metallic_inputs 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_fallback_survives_blender_reopen 0.493s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWar] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[nan] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[-inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[color] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[scale] 0.001s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[offset] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Texture-expected_tint0-expected_slots0] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Color-expected_tint1-expected_slots1] 0.000s
PASS tests.test_material_socket_edges::test_muted_base_tint_changes_render_and_fails_reopen_verification 0.587s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-False] 0.003s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-True] 0.009s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-False] 0.005s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-True] 0.003s
PASS tests.test_media_publication::test_file_copy_publishes_verified_bytes_and_deduplicates 0.002s
PASS tests.test_media_publication::test_conflicting_media_keeps_first_verified_record_and_bytes 0.003s
PASS tests.test_media_publication::test_media_can_publish_without_hardlinks 0.002s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid16-None] 0.286s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid32-None] 0.092s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[short_triangle-not a multiple of 3] 0.137s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned-2-byte index offset] 0.079s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned32-4-byte index offset] 0.130s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[past_end-exceed the 180-index buffer] 0.170s
PASS tests.test_morph_reopen_edges::test_native_morph_reopens_and_appends_with_live_relative_deformation 0.689s
PASS tests.test_native_animation_boundaries::test_dense_authored_start_and_next_sample_survive_append 1.701s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[0-True] 3.402s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[1-False] 2.089s
PASS tests.test_native_animation_boundaries::test_legacy_unsupported_inherited_wrap_holds_before_build 0.119s
PASS tests.test_native_append_retime::test_native_collection_append_retimes_from_seconds 0.724s
PASS tests.test_native_asset_categories::test_native_category_path_name_override_and_spec_agree 0.340s
PASS tests.test_native_asset_categories::test_native_effect_name_and_manual_override_preserve_metadata 0.478s
PASS tests.test_native_asset_categories::test_native_authored_effect_path_wins_over_name 0.218s
PASS tests.test_next_action_bindings::test_distinct_dense_frames_that_collapse_to_same_time_are_held 0.000s
PASS tests.test_next_action_bindings::test_dense_position_keeps_sample_major_bindings_at_nonzero_clip_origin 0.000s
PASS tests.test_next_action_fidelity::test_duplicate_streamed_initial_channel_is_not_resolved_last_writer_wins 0.000s
PASS tests.test_next_action_fidelity::test_disjoint_streamed_initial_records_preserve_pose_until_first_authored_key 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_accepts_tiny_step_and_small_numeric_noise 0.001s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_adjacent_tick_even_if_times_still_increase 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_falsely_matching_geometry_at_different_ticks 0.000s
PASS tests.test_normal_precision::test_recover_normal_encoding_without_relaxing_comparison 0.610s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[launch] 0.120s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[copy] 0.122s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Signal Tone-FILE] 0.121s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Survey Beacon-HOLD] 0.120s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Signal Tone-FILE] 0.132s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Survey Beacon-HOLD] 0.123s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Signal Tone-FILE] 0.127s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Survey Beacon-HOLD] 0.252s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Signal Tone-FILE] 0.122s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Survey Beacon-HOLD] 0.143s
PASS tests.test_operational_outcomes::test_recovery_reports_streamed_scene_exclusion_without_touching_ordinary_outputs 0.117s
PASS tests.test_operational_outcomes::test_gui_shows_recovery_as_a_separate_clickable_diagnostic 0.000s
PASS tests.test_operational_outcomes::test_recovery_sidecar_failure_keeps_core_output_and_links_to_index 0.144s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[miniature] 2.294s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[large] 2.060s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[True] 0.017s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[False] 0.015s
PASS tests.test_package_asset_categories::test_package_override_preserves_stable_identity_and_existing_alias 0.017s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[True] 0.009s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[False] 0.010s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-True] 0.008s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-False] 0.009s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-True] 0.011s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-False] 0.018s
PASS tests.test_package_fbx_intake::test_package_with_unrelated_external_fbx_publishes_both_models 4.952s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[True] 0.013s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[False] 0.012s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-False] 0.004s
PASS tests.test_package_limits::test_package_binary_member_limit 0.001s
PASS tests.test_package_limits::test_package_total_limit_counts_unselected_payloads 0.001s
PASS tests.test_package_limits::test_package_text_read_budget 0.001s
PASS tests.test_package_limits::test_package_accepts_inclusive_limits_and_keeps_bytes 0.001s
PASS tests.test_package_limits::test_package_rechecks_payload_limit_before_copy 0.002s
PASS tests.test_package_limits::test_package_limits_number_of_empty_entries 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[1] 0.002s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_limits_total_tar_metadata 0.001s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-False] 0.012s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-True] 0.012s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-False] 0.009s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-True] 0.010s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-images-v1] 4.231s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-all-v1] 4.220s
PASS tests.test_packed_animation::test_blend_shape_shading_deltas_use_preview_status 3.725s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-images-v1] 4.363s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-all-v1] 4.312s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-images-v1] 4.069s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-all-v1] 4.422s
PASS tests.test_packed_animation::test_morph_only_unresolved_bone_hash_is_hold 1.614s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[False] 0.145s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[True] 0.129s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[partial] 0.108s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[no-good] 0.105s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[bad-attribute] 0.108s
PASS tests.test_packed_clip_isolation::test_class95_binding_has_exact_runtime_validation_diagnostic 0.108s
PASS tests.test_packed_clip_isolation::test_partial_preview_publishes_verified_playback_only 3.758s
PASS tests.test_pipeline::test_unity_round_trip[pack-images-v1] 6.014s
PASS tests.test_pipeline::test_unity_round_trip[pack-all-v1] 5.740s
PASS tests.test_pipeline::test_unknown_and_selected_file 0.585s
PASS tests.test_pipeline::test_qualified_methods_reuse_training 0.026s
PASS tests.test_pipeline::test_input_permission_and_output_location 0.031s
PASS tests.test_pipeline::test_source_index_preserves_clip_links_without_exports 1.102s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Beacon Body-Survey Beacon-Beacon Body-Mesh] 1.222s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Lift Signal-Calibration Beacon-Lift Signal-AnimationClip] 1.113s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Slider-Calibration Beacon-None-None] 1.209s
PASS tests.test_pipeline::test_native_renderer_and_filter_ownership 5.924s
PASS tests.test_pipeline::test_native_preview_counts_as_cli_success 5.771s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-images-v1] 6.024s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-all-v1] 6.026s
PASS tests.test_pipeline::test_corrupt_history_keeps_original_and_allows_conversion 5.436s
PASS tests.test_pipeline::test_isolation_startup_error_is_not_an_asset_hold 0.630s
PASS tests.test_pipeline::test_interrupted_blender_worker_resumes_unstarted_assets 0.003s
PASS tests.test_pipeline::test_category_matches_mongolian_source_labels 0.000s
PASS tests.test_pipeline::test_installed_cli_defaults_use_xdg_paths 0.055s
PASS tests.test_pipeline::test_custom_material_preview_has_explicit_status 8.855s
PASS tests.test_pipeline::test_compiled_unity_packed_metallic_preview 5.238s
PASS tests.test_pipeline::test_wzcorewar_preview_preserves_declared_tint_and_emission_after_append 7.926s
PASS tests.test_pipeline::test_compiled_cutout_uses_texture_alpha_times_tint_after_reload 5.982s
PASS tests.test_pipeline::test_preview_uses_enabled_mesh_bounds_and_preserves_source_pivot 6.000s
PASS tests.test_pipeline::test_compiled_rgba_half_keeps_extended_range_in_packed_texture 5.180s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-images-v1] 5.868s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-all-v1] 6.044s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-images-v1] 5.924s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-all-v1] 6.208s
PASS tests.test_pipeline::test_legacy_quaternion_sign_jump_is_hold 1.701s
PASS tests.test_preview_state_edges::test_initially_inactive_preview_keeps_source_state 2.303s
PASS tests.test_recovery_reporting::test_missing_recovery_cli_reports_fix_and_does_not_start_worker 0.002s
PASS tests.test_recovery_reporting::test_successful_recovery_without_fbx_is_not_validation_pending 0.002s
PASS tests.test_recovery_reporting::test_recovered_candidates_remain_hold 0.002s
PASS tests.test_recovery_reporting::test_failed_recovery_mode_retains_exit_and_log 0.002s
PASS tests.test_reference_issue_evidence::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report 0.108s
PASS tests.test_reference_issue_evidence::test_ambiguity_reports_sorted_qualified_candidates_and_caps_list 0.000s
PASS tests.test_reference_issue_evidence::test_relative_resolution_keeps_exact_preference_and_separates_failure_types 0.000s
PASS tests.test_reference_issue_evidence::test_reference_audit_keeps_unique_records_only_and_bounds_per_asset 0.001s
PASS tests.test_reference_issue_evidence::test_candidate_identity_with_overlarge_chain_is_bounded_and_json_safe 0.000s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[4-Survey Beacon] 0.107s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[12-Calibration Beacon] 0.117s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-images-v1] 6.643s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-all-v1] 7.100s
PASS tests.test_retime_ownership_edges::test_retime_same_fps_still_requires_local_exclusive_scene_ownership 0.620s
PASS tests.test_retime_ownership_edges::test_nested_tagged_collections_do_not_retime_each_others_strips 0.568s
PASS tests.test_retime_ownership_edges::test_independent_collections_track_their_own_rates_across_repeated_retimes 0.519s
PASS tests.test_rgb48_edges::test_rgb48_texture_preserves_distinct_channels_and_lsb_in_exr 0.004s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07-0-needs 30 bytes] 0.003s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07\xe8\x03-1-requires a linear] 0.004s
PASS tests.test_rgb48_edges::test_rgb48_packed_image_pixels_survive_blender_reopen 1.088s
PASS tests.test_rgba64_decode::test_rgba64_preserves_every_u16_value_and_little_endian_channel_order 0.024s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[-0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[--1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-True] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-1.0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[source6-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[not bytes-1] 0.000s
PASS tests.test_rig_edges_0700::test_native_skin_reopens_appends_and_rejects_disabled_deformation 0.604s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_absent_or_competing_storage_is_not_guessed 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_exact_scalar_index_encoding 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_explicit_weights_are_preserved 0.000s
PASS tests.test_scene_mixed_scope::test_marked_scene_with_unclassified_ordinary_sibling_is_not_labeled_scene_only 0.294s
PASS tests.test_scene_mixed_scope::test_conflicting_explicit_flags_quarantine_scene_members 0.006s
PASS tests.test_setup::test_setup_rejects_altered_dotnet_installer 0.030s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[4-Survey Beacon] 0.154s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[12-Calibration Beacon] 0.114s
PASS tests.test_shadow_cast_edges::test_shadow_off_through_isolated_pipeline 5.320s
PASS tests.test_shadow_cast_edges::test_shadow_off_after_reopen_and_append 55.855s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[run] 0.003s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[index] 0.003s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[run] 0.014s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[index] 0.003s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping0] 0.001s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping1] 0.001s
PASS tests.test_sort_cli::test_run_rejects_experience_db_at_override_file 0.003s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../b/dep.assets-b/dep.assets] 0.107s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[./nested/dep.assets-a/nested/dep.assets] 0.106s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[..\\b\\dep.assets-b/dep.assets] 0.100s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../missing/dep.assets-None] 0.210s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../../dep.assets-None] 0.098s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[dep.assets-a/dep.assets] 0.103s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[archive:/logical/dep.assets-a/dep.assets] 0.097s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[output] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[db] 0.001s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[ancestor] 0.002s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[selected] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[hardlink] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[sibling_resource] 0.001s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[True] 0.007s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[False] 0.005s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_contradictory_renderer_rejected_even_with_valid_digest 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_duplicate_current_identity_rejected 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_explicit_coverage_accepts_a_different_source_scope 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_partial_mesh_coverage_rejected_even_with_valid_digest 0.004s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_pinned_fixture_and_exact_queue 0.005s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_raw_scene_filter_conflicts_even_with_valid_digest 0.009s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_reject_wrong_digest 0.003s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_stale_reason_rejected 0.008s
PASS tests.test_sprite_atlas::test_atlas_export_has_exact_color_alpha_and_source_ids 0.023s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[duplicate-exactly once] 0.023s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[missing-exactly once] 0.015s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tags-only-tags alone] 0.014s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[invalid-atlas-incompatible reference] 0.076s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[wrong-member-incompatible reference] 0.014s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tight-packing] 0.003s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[rotate-packing] 0.044s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[out-of-bounds-beyond] 0.004s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[variant-variant] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[trim-offset] 0.003s
PASS tests.test_sprite_atlas::test_atlas_keeps_embedded_alpha_without_split_texture 0.006s
PASS tests.test_sprite_atlas::test_atlas_rejects_wrong_sized_split_alpha 0.003s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1-FILE] 0.020s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[2-HOLD] 0.009s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[-1-HOLD] 0.011s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1.25-HOLD] 0.008s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[False] 0.109s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[True] 0.109s
PASS tests.test_streamed_scene_diagnostics::test_scene_filename_does_not_hide_native_errors 0.004s
PASS tests.test_streamed_scene_diagnostics::test_scene_only_diagnostic_is_published_without_fake_hold_or_recovery 0.014s
PASS tests.test_texture_precision::test_float_exr_stores_first_mip_top_down_and_keeps_original_channel_words 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides0-needs 80 bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides1-reports 65 payload bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides2-requires a linear] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_nonfinite_float_never_replaces_existing_output 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[nan] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[inf] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[-inf] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides0-needs 40 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides1-reports 31 payload bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides2-needs 32 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides5-Invalid mip count] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides6-requires a declared mip count] 0.001s
PASS tests.test_texture_precision::test_half_exr_keeps_base_mip_channel_words_from_valid_chain 0.001s
PASS tests.test_thumbnail_framing::test_thumbnail_fits_both_orientations 2.087s
PASS tests.test_toolchain_identity::test_decoder_dependency_changes_invalidate_qualification 0.000s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error0] 0.001s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error1] 0.002s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_surfaces_unexpected_errors 0.001s
PASS tests.test_unity_discovery_errors::test_name_discovery_surfaces_unexpected_errors 0.002s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-False] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-False] 0.093s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-True] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-True] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-False] 0.193s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-True] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-False] 0.090s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-False] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-False] 0.322s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-True] 0.093s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-False] 0.092s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-True] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-False] 0.090s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-False] 0.175s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-False] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-True] 0.082s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[7] 0.103s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[9] 0.103s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[False] 0.015s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[True] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[8] 0.013s
PASS tests.test_unityfs_intake::test_truncated_header[13] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[34] 0.013s
PASS tests.test_unityfs_intake::test_declared_size_exceeds_available_bytes 0.014s
PASS tests.test_unityfs_intake::test_other_bundle_signatures_delegated 0.001s
PASS tests.test_unityfs_intake::test_front_metadata_admitted 0.001s
PASS tests.test_unityfs_intake::test_worker_preflights_truncated_bundle_without_invoking_unitypy 0.104s
PASS tests.test_unityfs_intake::test_recovery_does_not_retry_rejected_bundle_with_another_parser 0.026s
PASS tests.test_unityfs_intake::test_recovery_waits_when_worker_produced_no_intake_verdict 0.024s
PASS tests.test_unityfs_intake::test_mixed_worker_preserves_good_inputs_and_rejection_evidence 0.112s
PASS tests.test_unityfs_intake::test_admitted_bundle_keeps_normal_recovery_route 0.114s
PASS tests.test_unitypackage::test_editor_package_to_blender[embedded] 6.037s
PASS tests.test_unitypackage::test_editor_package_to_blender[external] 5.629s
PASS tests.test_unitypackage::test_editor_package_to_blender[fbx-names] 5.504s
PASS tests.test_unitypackage::test_package_missing_texture_and_conflicting_slot_order 0.897s
PASS tests.test_unitypackage::test_mixed_directory_runs_both_adapters 7.031s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-ScannerSurface-PREVIEW] 5.337s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-UnmatchedSurface-HOLD] 2.424s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Unexpected)-ScannerSurface-HOLD] 2.632s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[oversized] 1.074s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[missing] 0.738s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[file-id] 0.788s
PASS tests.test_unitypackage::test_editor_package_keeps_original_texture_bytes 4.239s
PASS tests.test_unitypackage::test_package_rejects_duplicate_guid_member 0.001s
PASS tests.test_unitypackage::test_custom_material_ambiguous_base_texture_holds 0.000s
PASS tests.test_unitypackage::test_material_list_cannot_guess_between_same_named_fbx_files 0.787s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Standard-_METALLICGLOSSMAP-False] 4.629s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Universal Render Pipeline/Lit-_METALLICSPECGLOSSMAP-True] 4.867s
PASS tests.test_unitypackage::test_material_yaml_preserves_identifiers_and_rejects_duplicate_properties 0.001s
PASS tests.test_unitypackage::test_standard_scalar_ignores_obsolete_urp_smoothness_value 0.000s
PASS tests.test_unitypackage::test_urp_does_not_sample_obsolete_main_texture 0.000s
PASS tests.test_unitypackage::test_package_overflowing_material_scalar_does_not_poison_material_library 0.010s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[-1] 0.000s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[3000] 0.000s
PASS tests.test_unverified_effect_material::test_opaque_fallback_disclaimer_survives_blender_reopen 0.477s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[1-Front] 0.001s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[2-Back] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_off_unset_and_standard_do_not_gain_directional_preview 0.000s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[0-False-BUILD] 0.110s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-False-HOLD] 0.123s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-False-HOLD] 0.107s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-True-BUILD] 0.232s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-True-BUILD] 0.109s
PASS tests.test_urp_cull_edges::test_reopened_materials_render_only_the_source_facing_sides 28.047s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[material-back] 0.132s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[inherited-back] 0.112s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[override] 0.106s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[inherited] 0.110s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-False] 0.105s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-True] 0.107s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-False] 0.229s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-True] 0.169s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[wrong-forward-binding] 0.113s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-gbuffer] 0.109s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-untagged-pass] 0.242s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-fixed-back] 0.106s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-different-property] 0.106s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-fixed-back] 0.106s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-different-property] 0.107s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_for_fixed_back_in_pass_with_disagreeing_color_tags 0.112s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[gbuffer] 0.107s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[untagged] 0.105s
PASS tests.test_urp_cull_inherited::test_explicit_off_does_not_need_shader_default_or_matching_shadow_pass 0.107s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-explicit] 0.105s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-inherited] 0.105s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-explicit] 0.109s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-inherited] 0.218s
PASS tests.test_urp_cull_inherited::test_urp_unlit_effective_off_still_builds_strict 0.264s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[lit] 26.829s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[unlit] 23.256s
PASS tests.test_uv_reopen_audit_edges::test_loose_vertex_normal_and_tangent_roundtrip 0.880s
PASS tests.test_visual_frontier_existing::test_exact_visible_same_root_find_validated_bytes 0.005s
PASS tests.test_visual_frontier_existing::test_wrong_source_texture_or_hash_cannot_suppress 0.002s
PASS tests.test_visual_frontier_existing::test_reject_nonlocal_artifact_paths_or_links 0.002s
PASS tests.test_visual_frontier_existing::test_unpinned_frontier_rejected 0.001s
PASS tests.test_visual_frontier_existing::test_explicit_scope_excludes_other_roots 0.004s
PASS tests.test_visual_hold_frontier::test_disjoint_root_does_not_create_ordinary_candidate 0.000s
PASS tests.test_visual_hold_frontier::test_intersection_matches_only_single_root_per_lane 0.000s
PASS tests.test_visual_hold_frontier::test_donor_duplicates_require_review_and_do_not_hide_other_root 0.000s
PASS tests.test_visual_hold_frontier::test_inactive_scene_hits_and_unchanged_reviews_are_not_prioritized 0.000s
PASS tests.test_visual_hold_frontier::test_no_cross_mesh_renderer_reuse_and_source_digest 0.000s
PASS tests.test_visual_hold_overlay::test_overlay_preserves_all_source_and_status_fields 0.000s
PASS tests.test_visual_hold_overlay::test_changed_reason_resurfaces 0.000s
PASS tests.test_visual_hold_overlay::test_missing_mark_resurfaces_and_impostors_fail 0.000s
PASS tests.test_visual_hold_queue::test_ordinary_donor_is_not_original_link_or_promotion 0.001s
PASS tests.test_visual_hold_queue::test_original_route_separate_and_existing_color_excluded 0.000s
PASS tests.test_visual_hold_queue::test_conflicting_authored_slots_not_selectable 0.000s
PASS tests.test_visual_hold_queue::test_duplicate_manifest_and_wrong_digest_rejected 0.001s
PASS tests.test_visual_hold_queue::test_nonscene_real_texture_with_exact_ownership_and_incomplete_rows 0.000s
PASS tests.test_visual_hold_queue::test_unresolved_and_non_contiguous_materials_do_not_prove_links 0.002s
PASS tests.test_visual_hold_queue::test_scene_witness_scope_and_archive_lineage_are_separate 0.001s
PASS tests.test_visual_hold_queue::test_reviewed_hold_is_deprioritized_without_dropping_counts 0.001s
PASS tests.test_visual_hold_queue::test_changed_ledger_reason_reopens_scope_and_stale_pins_reject 0.000s
PASS tests.test_visual_hold_queue::test_review_source_pin_and_duplicate_rows_fail_closed 0.000s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWar] 0.126s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWarNoFog] 0.117s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_EmissionMap-packed] 0.000s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_Emission_Texture-color] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_uses_declared_albedo_and_retains_unmapped_layer 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[None-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations1-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations2-False] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_does_not_promote_strict_or_opt_in_unverified_sibling 0.000s
PASS tests.test_wz_terrain_material::test_compiled_terrain_serialized_shader_controls_preview 0.447s
PASS tests.test_wz_terrain_material::test_terrain_preview_rgb_survives_packing_reopen_and_an_alpha_zero_texel 0.654s
```

### tmp/gtb-audit/bpy53-check.xml

```text
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque] 6.604s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout] 5.981s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness] 6.003s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Standard] 6.686s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit] 6.495s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Standard] 6.802s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit] 6.437s
FAIL tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-half] 5.205s
FAIL tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-float] 5.099s
```

### tmp/gtb-audit/compare/sub.xml

```text
PASS tests.test_effect_reference_compare.ComparisonTests::test_capture_contract_rejects_incompatible_metadata 0.005s
PASS tests.test_effect_reference_compare.ComparisonTests::test_cli_exit_codes_and_untrusted_provenance_disclaimer 0.082s
PASS tests.test_effect_reference_compare.ComparisonTests::test_empty_candidate_is_mismatch_not_a_match 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_keyed_match_with_tolerance 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_missing_ids_and_differences_in_geometry 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_empty_reference 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_incomplete_timing_or_geometry 0.006s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_sample_schedule_changes_even_when_samples_fit_new_step 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_trail_is_ordered_and_counts_points 0.001s
```

### tmp/gtb-fixed43.xml

```text
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-images-v1] 6.967s
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-all-v1] 9.215s
PASS tests.test_action_override_ownership::test_conflicting_replacements_for_same_original_are_held 0.236s
PASS tests.test_action_override_ownership::test_distinct_originals_can_share_the_same_replacement 0.152s
PASS tests.test_action_timing_edges::test_packed_stream_preserves_authored_steps_close_to_clip_boundaries 0.000s
PASS tests.test_action_timing_edges::test_packed_dense_clip_does_not_duplicate_rounding_neighbor 0.000s
PASS tests.test_action_timing_edges::test_blender_round_trip_preserves_or_rejects_boundary_steps 1.531s
PASS tests.test_activation::test_activation_playback[pack-images-v1] 7.126s
PASS tests.test_activation::test_activation_playback[pack-all-v1] 8.506s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[source-index] 0.136s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[hold-report] 0.114s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque] 7.255s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout] 7.074s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness] 6.902s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Standard] 8.446s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit] 9.545s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Standard] 9.777s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit] 8.897s
PASS tests.test_analyzer_scan_edges::test_directory_scan_prunes_git_metadata_before_traversal 0.002s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[False] 0.166s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[True] 0.102s
PASS tests.test_ao_shadow_material::test_shadow_gate_does_not_apply_to_an_unrelated_surface 0.000s
PASS tests.test_audio_edge_cases::test_ogg_exports_original_bytes 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[magic-only] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-segment-table] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-final-packet] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[complete-pages-without-eos] 0.002s
PASS tests.test_audio_integrity::test_streamed_wav_exports_original_bytes_with_odd_metadata 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[truncated-stream] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-audio-data] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-format] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[chunk-claims-more-than-container] 0.003s
PASS tests.test_bind_matrix_precision::test_near_axis_bind_pose_and_skin_match_after_reopen_and_append 1.468s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[asset.blend] 0.003s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[sheet.png] 0.002s
PASS tests.test_blend_publication::test_post_validation_source_change_is_rejected 0.002s
PASS tests.test_blend_publication::test_valid_pair_publishes_both_checksums 0.002s
PASS tests.test_blend_publication::test_preexisting_destination_is_not_destroyed_on_pair_conflict 0.002s
PASS tests.test_blend_publication::test_second_link_failure_rolls_back_first_candidate 0.002s
PASS tests.test_blend_publication::test_preview_created_during_copy_is_never_replaced 0.002s
PASS tests.test_blend_publication::test_publication_does_not_require_hardlinks_when_atomic_rename_is_supported 0.002s
PASS tests.test_blend_publication::test_atomic_rename_fallback_never_overwrites_a_destination 0.001s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_reopened_blender_capture_reads_evaluated_geometry_at_two_ticks 2.369s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_uninstrumented_evaluated_mesh_leaves_no_capture 2.668s
PASS tests.test_category_overrides::test_no_file_and_empty_object_are_legal 0.001s
PASS tests.test_category_overrides::test_exact_supported_labels_and_stable_ids_are_preserved 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","aaaaaaaaaaaaaaaaaaaaaaaa":"Objects"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","\\u0061aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":-JSON] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[["Animals"]-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[null-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"AAAAAAAAAAAAAAAAAAAAAAAA":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa*":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"folder/Chicken":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"animals"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Textures"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals "}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":["Animals"]}-category] 0.001s
PASS tests.test_category_overrides::test_invalid_utf8_is_rejected_with_filename 0.001s
PASS tests.test_category_overrides::test_even_whitespace_only_oversize_is_rejected 0.005s
PASS tests.test_category_overrides::test_missing_file_is_an_os_error_with_filename 0.001s
PASS tests.test_category_overrides::test_directory_is_rejected_as_not_a_regular_config_file 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChickenWhite-Animals] 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[01_AtlanticSalmon-LOD2-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[BirdBlue-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[VFXSmoke2-VFX] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[NPCGuard07-Characters] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ShedDoor-Objects] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[OakTree2-Nature] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Experimental_001-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChairChicken-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Sunfishery-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Cathedral-Unsorted] 0.000s
PASS tests.test_category_rules::test_closest_exact_directory_wins_over_name_and_outer_directory 0.000s
PASS tests.test_category_rules::test_path_basename_and_similar_segments_are_not_category_evidence 0.000s
PASS tests.test_category_rules::test_path_alias_conflict_is_order_independent_and_not_resolved_by_name 0.000s
PASS tests.test_category_rules::test_agreeing_path_aliases_win_over_name 0.000s
PASS tests.test_category_rules::test_explicit_override_wins_even_on_conflicting_paths 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Not a category] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[objects] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Textures] 0.000s
PASS tests.test_category_rules::test_compatibility_wrapper_returns_category_without_basis 0.000s
PASS tests.test_checkpoint_audit::test_manifest_reports_missing_changed_unexpected_paths 0.002s
PASS tests.test_checkpoint_audit::test_inventory_ignores_only_build_caches_and_rejects_symlink 0.002s
PASS tests.test_checkpoint_audit::test_verify_fails_on_forged_manifest_and_never_writes 0.003s
PASS tests.test_checkpoint_audit::test_verify_rejects_symlink_manifest 0.002s
PASS tests.test_checkpoint_audit::test_trusted_pin_rejects_self_consistent_replacement 0.002s
PASS tests.test_checkpoint_audit::test_record_does_not_write_manifest_with_unsupported_path 0.002s
PASS tests.test_cleanup_index::test_index_worker_request_and_enrichment_keep_existing_contract 0.022s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[index-required0-900] 0.002s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[run-required1-900] 0.001s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[False] 0.000s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[True] 0.000s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[17-H-H] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[20-I-I] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[74-H-f] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[73-H-f] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-index-options0-source_index] 0.002s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-run-options1-run] 0.002s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-run-options1-run] 0.002s
PASS tests.test_cli_timeout::test_index_positive_timeout_forwarded 0.001s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[hashes] 0.004s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[file] 0.004s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[preview] 0.004s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-missing] 0.014s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-hash] 0.012s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-missing] 0.012s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-hash] 0.012s
PASS tests.test_creator_variants::test_fbxs_and_prefabs_use_exact_mesh_set_and_keep_distinct_slots 0.000s
PASS tests.test_creator_variants::test_owner_lookup_passes_public_index_and_retains_renderer_slots 1.307s
PASS tests.test_cull_default_policy::test_inherited_back_and_authored_back_share_the_rendered_visibility 0.000s
PASS tests.test_cull_default_policy::test_valid_override_wins_without_shader_default 0.000s
PASS tests.test_cull_default_policy::test_invalid_override_does_not_fall_back_to_supported_shader_default 0.000s
PASS tests.test_cull_default_policy::test_non_urp_material_ignores_urp_shader_evidence 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-2] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-2] 0.000s
PASS tests.test_decorative_shadow_preview::test_isolated_decorative_ao_leaf_becomes_explicit_partial_preview 0.175s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[False-standalone] 0.115s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-animated] 0.245s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-different-name] 0.167s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-mixed-materials] 0.145s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-shadow-only] 0.129s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-lod] 0.134s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-has-child] 0.103s
PASS tests.test_decorative_shadow_preview::test_omission_is_published_as_preview_not_ready 6.483s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[False] 0.137s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[True] 0.122s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[literal] 0.113s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[empty] 0.138s
PASS tests.test_effect_reference_compare.ComparisonTests::test_capture_contract_rejects_incompatible_metadata 0.002s
PASS tests.test_effect_reference_compare.ComparisonTests::test_cli_exit_codes_and_untrusted_provenance_disclaimer 0.077s
PASS tests.test_effect_reference_compare.ComparisonTests::test_empty_candidate_is_mismatch_not_a_match 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_keyed_match_with_tolerance 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_missing_ids_and_differences_in_geometry 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_empty_reference 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_incomplete_timing_or_geometry 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_sample_schedule_changes_even_when_samples_fit_new_step 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_trail_is_ordered_and_counts_points 0.000s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2021.3.34f1-None] 0.136s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2023.2.0f1-scale1] 0.243s
PASS tests.test_effect_source_spaces::test_nonfinite_line_uv_scale_holds_with_source_evidence 0.077s
PASS tests.test_effect_source_spaces::test_modern_line_uv_scale_after_reopen 2.941s
PASS tests.test_effects::test_unity_effect_source_evidence 1.450s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-27.5-27.5] 0.204s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-inf-Infinity] 0.206s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[False-27.5-None] 0.209s
PASS tests.test_effects::test_particle_mesh_renderer_serialized_evidence 0.232s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[True] 0.332s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[False] 0.210s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-images-v1] 5.631s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-all-v1] 5.194s
PASS tests.test_effects::test_disabled_line_renderer_preserves_viewport_state 6.978s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[0] 0.218s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[1] 0.194s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[2] 0.228s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-True] 0.293s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-False] 0.327s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-True] 0.245s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-False] 0.194s
PASS tests.test_exact_root::test_asset_id_selects_only_one_root 1.428s
PASS tests.test_exact_root::test_unknown_root_is_never_a_broad_build 1.506s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[one-wide-UV0-1 components] 0.095s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[nonfinite-UV0-non-finite] 0.089s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[packed-truncated-UV0, UV2, UV7-truncated payload] 0.107s
PASS tests.test_extended_uv::test_packed_channel_offsets_are_cumulative 0.098s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[extended-pack-images-v1] 1.799s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[packed-pack-all-v1] 1.821s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[0] 0.016s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[124] 0.014s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[-9] 0.013s
PASS tests.test_fbx_append_takes::test_rigged_fbx_preserves_both_importer_takes_after_collection_append 1.513s
PASS tests.test_fbx_append_takes::test_fbx_stashed_take_preserves_fractional_and_negative_frame_coordinates 1.229s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[None-0-empty_fbx] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic unvalidated candidate-0-validation_required] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic partial candidate-124-worker_failed] 0.003s
PASS tests.test_fbx_reopen_audit_edges::test_fbx_reopen_audit_detects_muted_motion_curve 1.476s
PASS tests.test_fbx_timing::test_fbx_keeps_source_frames_and_nonzero_take_start 2.111s
PASS tests.test_fbx_timing_edges::test_native_append_rejected_retime_preserves_trimmed_clip 1.462s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-half] 7.132s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-float] 6.646s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64] 7.609s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64-streamed] 7.699s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-images-v1] 7.337s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-all-v1] 7.490s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[root owner] 0.120s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[child] 0.304s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_wellformed_nonmatch_is_not_a_warning 0.116s
PASS tests.test_geometry_edges::test_loose_vertex_uv_survives_blend_reopen_and_asset_append 1.976s
PASS tests.test_gui_input_diagnostics::test_scene_only_index_shows_input_diagnostic_in_gui 0.001s
PASS tests.test_gui_open_edges::test_repeated_row_launch_shares_live_blender_but_distinct_asset_opens 0.001s
PASS tests.test_gui_open_edges::test_failed_launch_can_be_retried 0.001s
PASS tests.test_gui_open_edges::test_background_poll_reaps_exited_blender_windows_and_stops_when_empty 0.001s
PASS tests.test_gui_open_edges::test_missing_asset_does_not_launch_blender_or_block_future_open 0.001s
PASS tests.test_gui_result_batching::test_large_result_is_rendered_in_bounded_ui_ticks 0.001s
PASS tests.test_historic_color_archive::test_exact_full_ids_byte_hash_and_clear_limitations 0.002s
PASS tests.test_historic_color_archive::test_multiple_originals_can_point_to_one_asset 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts0] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts1] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts2] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts3] 0.004s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts4] 0.004s
PASS tests.test_historic_color_archive::test_pin_and_exact_allowlist_required 0.002s
PASS tests.test_historic_color_archive::test_scope_never_reads_unrelated_members 0.001s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[True] 0.144s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[False] 0.142s
PASS tests.test_hold_action_evidence::test_unsupported_loop_with_missing_source_binding_cannot_claim_samples 0.134s
PASS tests.test_hold_action_evidence::test_generic_root_local_transform_is_only_authored_source_evidence 0.112s
PASS tests.test_hold_action_evidence::test_motion_float_binding_is_not_treated_as_generic_root_evidence 0.115s
PASS tests.test_hold_action_evidence::test_shared_source_clip_retains_each_nested_animator_owner_separately 0.122s
PASS tests.test_hold_action_evidence::test_generic_root_flag_without_an_exact_root_euler_target_stays_unproved 0.116s
PASS tests.test_hold_action_evidence::test_unknown_visual_scalar_never_claims_root_clip_parity 0.108s
PASS tests.test_hold_publication::test_distinct_hold_entries_with_shared_id_prefix_keep_their_own_reports 0.001s
PASS tests.test_index_evidence_edges::test_index_routes_static_lod_as_preview_evidence 0.530s
PASS tests.test_index_evidence_edges::test_index_routes_material_and_animation_previews_without_reclassifying_holds 0.130s
PASS tests.test_index_evidence_edges::test_index_keeps_clean_source_pass_without_preview_diagnostic 0.166s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[direct] 0.003s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[symlink] 0.003s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[hardlink] 0.004s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-database] 0.003s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-output] 0.003s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-database] 0.003s
PASS tests.test_input_integrity_audit::test_selected_native_bundle_protects_discovered_sibling_dependency 0.003s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[primary] 0.003s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[companion] 0.004s
PASS tests.test_input_integrity_audit::test_game_folder_symlink_is_rejected_before_creating_database 0.002s
PASS tests.test_input_integrity_audit::test_single_selected_file_allows_separate_sibling_destinations 0.377s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary0-errors0-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary1-errors1-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary2-errors2-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary3-errors3-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary4-errors4-0] 0.002s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-True] 0.011s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-False] 0.011s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-True] 0.010s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-False] 0.010s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-True] 0.010s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-False] 0.011s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-True] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-False] 0.007s
PASS tests.test_light_evidence::test_root_discovery_keeps_source_light_without_certifying_playback 0.016s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[True] 0.081s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[False] 0.110s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides0] 0.081s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides1] 0.087s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides2] 0.075s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[index] 0.224s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[export] 0.498s
PASS tests.test_lod::test_compiled_lod_source_provenance_and_hold 1.555s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-images-v1] 11.314s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-all-v1] 15.522s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-images-v1] 8.180s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-all-v1] 9.514s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-100] 0.157s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-200] 0.116s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-300] 0.101s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-400] 0.126s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-100] 0.146s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-200] 0.415s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-300] 0.108s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-400] 0.107s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[False] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[True] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_hdr_product_after_blender_reopen 1.557s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords0] 0.001s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords1] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[1-keywords2] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_metallic_preview_keeps_expected_metallic_inputs 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_fallback_survives_blender_reopen 1.605s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWar] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWarNoFog] 0.005s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWar] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[nan] 0.001s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[-inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[color] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[scale] 0.009s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[offset] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Texture-expected_tint0-expected_slots0] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Color-expected_tint1-expected_slots1] 0.000s
PASS tests.test_material_socket_edges::test_muted_base_tint_changes_render_and_fails_reopen_verification 1.524s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-False] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-True] 0.006s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-False] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-True] 0.002s
PASS tests.test_media_publication::test_file_copy_publishes_verified_bytes_and_deduplicates 0.001s
PASS tests.test_media_publication::test_conflicting_media_keeps_first_verified_record_and_bytes 0.002s
PASS tests.test_media_publication::test_media_can_publish_without_hardlinks 0.001s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid16-None] 0.156s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid32-None] 0.131s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[short_triangle-not a multiple of 3] 0.084s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned-2-byte index offset] 0.086s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned32-4-byte index offset] 0.086s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[past_end-exceed the 180-index buffer] 0.089s
PASS tests.test_morph_reopen_edges::test_native_morph_reopens_and_appends_with_live_relative_deformation 1.412s
PASS tests.test_native_animation_boundaries::test_dense_authored_start_and_next_sample_survive_append 3.917s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[0-True] 3.521s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[1-False] 3.060s
PASS tests.test_native_animation_boundaries::test_legacy_unsupported_inherited_wrap_holds_before_build 0.112s
PASS tests.test_native_append_retime::test_native_collection_append_retimes_from_seconds 1.474s
PASS tests.test_native_asset_categories::test_native_category_path_name_override_and_spec_agree 0.418s
PASS tests.test_native_asset_categories::test_native_effect_name_and_manual_override_preserve_metadata 0.392s
PASS tests.test_native_asset_categories::test_native_authored_effect_path_wins_over_name 0.205s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-../b/paint.resS-b/paint.resS] 0.079s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-..\\b\\paint.resS-b/paint.resS] 0.082s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-./nested/paint.resS-a/nested/paint.resS] 0.080s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-nested/paint.resS-a/nested/paint.resS] 0.081s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-paint.resS-a/paint.resS] 0.156s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-../b/paint.resS-b/paint.resS] 0.085s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-..\\b\\paint.resS-b/paint.resS] 0.241s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-./nested/paint.resS-a/nested/paint.resS] 0.127s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-nested/paint.resS-a/nested/paint.resS] 0.105s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-paint.resS-a/paint.resS] 0.082s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../missing/paint.resS-0-64] 0.088s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../../paint.resS-0-64] 0.102s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-..\\missing\\paint.resS-0-64] 0.090s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-/a/paint.resS-0-64] 0.082s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-C:/a/paint.resS-0-64] 0.088s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-archive:/unknown/paint.resS-0-64] 0.101s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-1-64] 0.132s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-0-0] 0.076s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../missing/paint.resS-0-64] 0.077s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../../paint.resS-0-64] 0.077s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-..\\missing\\paint.resS-0-64] 0.076s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-/a/paint.resS-0-64] 0.078s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-C:/a/paint.resS-0-64] 0.103s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-archive:/unknown/paint.resS-0-64] 0.198s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-1-64] 0.092s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-0-0] 0.092s
PASS tests.test_native_payload_integrity::test_nonlocal_bare_stream_is_ambiguous 0.112s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-True] 0.004s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-False] 0.004s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[wrong-CAB-True] 0.003s
PASS tests.test_native_payload_integrity::test_texture_index_checks_bounds_without_reading_the_range 0.003s
PASS tests.test_native_payload_integrity::test_mesh_and_audio_use_exact_relative_payloads 0.087s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-False] 0.081s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-True] 0.081s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-False] 0.144s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-True] 0.097s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Floats-_Glossiness-0.5] 0.077s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Colors-_Color-value1] 0.078s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Mode-1] 0.080s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Metallic-1] 0.079s
PASS tests.test_native_payload_integrity::test_normalized_property_names_cannot_silently_repeat 0.000s
PASS tests.test_native_payload_integrity::test_single_null_texture_and_consistent_mixed_scalar_are_valid 0.083s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-False] 0.081s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-True] 0.080s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-False] 0.190s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-True] 0.096s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-False] 0.082s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-True] 0.083s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-False] 0.083s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-True] 0.083s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-False] 0.080s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-True] 0.085s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-False] 0.081s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-True] 0.084s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-False] 0.097s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-True] 0.076s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-4] 0.078s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-1] 0.077s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-4] 0.077s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-1] 0.077s
PASS tests.test_native_payload_integrity::test_valid_block_compressed_texture_uses_its_own_decoder 0.194s
PASS tests.test_native_payload_integrity::test_r16_roundtrip_payload_keeps_adjacent_unorm_values 0.080s
PASS tests.test_next_action_bindings::test_distinct_dense_frames_that_collapse_to_same_time_are_held 0.000s
PASS tests.test_next_action_bindings::test_dense_position_keeps_sample_major_bindings_at_nonzero_clip_origin 0.000s
PASS tests.test_next_action_fidelity::test_duplicate_streamed_initial_channel_is_not_resolved_last_writer_wins 0.000s
PASS tests.test_next_action_fidelity::test_disjoint_streamed_initial_records_preserve_pose_until_first_authored_key 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_accepts_tiny_step_and_small_numeric_noise 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_adjacent_tick_even_if_times_still_increase 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_falsely_matching_geometry_at_different_ticks 0.000s
PASS tests.test_normal_precision::test_recover_normal_encoding_without_relaxing_comparison 1.448s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[launch] 0.123s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[copy] 0.124s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Signal Tone-FILE] 0.125s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Survey Beacon-HOLD] 0.124s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Signal Tone-FILE] 0.123s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Survey Beacon-HOLD] 0.132s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Signal Tone-FILE] 0.124s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Survey Beacon-HOLD] 0.125s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Signal Tone-FILE] 0.156s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Survey Beacon-HOLD] 0.124s
PASS tests.test_operational_outcomes::test_recovery_reports_streamed_scene_exclusion_without_touching_ordinary_outputs 0.118s
PASS tests.test_operational_outcomes::test_gui_shows_recovery_as_a_separate_clickable_diagnostic 0.000s
PASS tests.test_operational_outcomes::test_recovery_sidecar_failure_keeps_core_output_and_links_to_index 0.232s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[miniature] 3.396s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[large] 3.470s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[True] 0.010s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[False] 0.012s
PASS tests.test_package_asset_categories::test_package_override_preserves_stable_identity_and_existing_alias 0.016s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[True] 0.009s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[False] 0.012s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-True] 0.008s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-False] 0.010s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-True] 0.015s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-False] 0.014s
PASS tests.test_package_fbx_intake::test_package_with_unrelated_external_fbx_publishes_both_models 9.210s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[True] 0.013s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[False] 0.013s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-True] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-False] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-True] 0.008s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-False] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-False] 0.004s
PASS tests.test_package_limits::test_package_binary_member_limit 0.001s
PASS tests.test_package_limits::test_package_total_limit_counts_unselected_payloads 0.002s
PASS tests.test_package_limits::test_package_text_read_budget 0.001s
PASS tests.test_package_limits::test_package_accepts_inclusive_limits_and_keeps_bytes 0.001s
PASS tests.test_package_limits::test_package_rechecks_payload_limit_before_copy 0.001s
PASS tests.test_package_limits::test_package_limits_number_of_empty_entries 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_limits_total_tar_metadata 0.001s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-False] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-True] 0.009s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-False] 0.009s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-True] 0.008s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Lit Panel-expected_materials0-expected_images0] 0.021s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[PanelSurface.mat-expected_materials1-expected_images1] 0.020s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Glow.png-expected_materials2-expected_images2] 0.018s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Casing-expected_materials3-expected_images3] 0.017s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Absent-expected_materials4-expected_images4] 0.016s
PASS tests.test_package_selection::test_selected_path_preserves_duplicate_material_and_error 0.015s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-False] 2.644s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-True] 2.328s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-False] 1.873s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-True] 1.492s
PASS tests.test_package_selection::test_filtered_model_does_not_suppress_cross_source_collision 0.021s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[gone] 0.009s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[duplicate] 0.010s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[same-size-path] 0.011s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-images-v1] 7.694s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-all-v1] 7.363s
PASS tests.test_packed_animation::test_blend_shape_shading_deltas_use_preview_status 5.725s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-images-v1] 7.469s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-all-v1] 8.574s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-images-v1] 10.007s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-all-v1] 10.975s
PASS tests.test_packed_animation::test_morph_only_unresolved_bone_hash_is_hold 2.051s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[False] 0.273s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[True] 0.216s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[partial] 0.173s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[no-good] 0.136s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[bad-attribute] 0.160s
PASS tests.test_packed_clip_isolation::test_class95_binding_has_exact_runtime_validation_diagnostic 0.133s
PASS tests.test_packed_clip_isolation::test_partial_preview_publishes_verified_playback_only 7.343s
PASS tests.test_pipeline::test_unity_round_trip[pack-images-v1] 8.030s
PASS tests.test_pipeline::test_unity_round_trip[pack-all-v1] 7.786s
PASS tests.test_pipeline::test_unknown_and_selected_file 0.516s
PASS tests.test_pipeline::test_qualified_methods_reuse_training 0.014s
PASS tests.test_pipeline::test_input_permission_and_output_location 0.036s
PASS tests.test_pipeline::test_source_index_preserves_clip_links_without_exports 1.665s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Beacon Body-Survey Beacon-Beacon Body-Mesh] 1.799s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Lift Signal-Calibration Beacon-Lift Signal-AnimationClip] 1.692s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Slider-Calibration Beacon-None-None] 1.600s
PASS tests.test_pipeline::test_native_renderer_and_filter_ownership 9.530s
PASS tests.test_pipeline::test_native_preview_counts_as_cli_success 8.034s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-images-v1] 12.938s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-all-v1] 13.996s
PASS tests.test_pipeline::test_corrupt_history_keeps_original_and_allows_conversion 14.570s
PASS tests.test_pipeline::test_isolation_startup_error_is_not_an_asset_hold 0.575s
PASS tests.test_pipeline::test_interrupted_blender_worker_resumes_unstarted_assets 0.004s
PASS tests.test_pipeline::test_category_matches_mongolian_source_labels 0.000s
PASS tests.test_pipeline::test_installed_cli_defaults_use_xdg_paths 0.108s
PASS tests.test_pipeline::test_custom_material_preview_has_explicit_status 12.743s
PASS tests.test_pipeline::test_compiled_unity_packed_metallic_preview 8.305s
PASS tests.test_pipeline::test_wzcorewar_preview_preserves_declared_tint_and_emission_after_append 16.989s
PASS tests.test_pipeline::test_compiled_cutout_uses_texture_alpha_times_tint_after_reload 14.548s
PASS tests.test_pipeline::test_preview_uses_enabled_mesh_bounds_and_preserves_source_pivot 12.142s
PASS tests.test_pipeline::test_compiled_rgba_half_keeps_extended_range_in_packed_texture 15.019s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-images-v1] 11.378s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-all-v1] 14.567s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-images-v1] 13.800s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-all-v1] 10.657s
PASS tests.test_pipeline::test_legacy_quaternion_sign_jump_is_hold 2.467s
PASS tests.test_preview_state_edges::test_initially_inactive_preview_keeps_source_state 4.619s
PASS tests.test_publication_requirements::test_valid_hashes_do_not_mask_partial_worker_checks 0.002s
PASS tests.test_publication_requirements::test_feature_specific_checks_include_layer_mappings_and_fbx_owners 0.000s
PASS tests.test_recovery_reporting::test_missing_recovery_cli_reports_fix_and_does_not_start_worker 0.006s
PASS tests.test_recovery_reporting::test_successful_recovery_without_fbx_is_not_validation_pending 0.006s
PASS tests.test_recovery_reporting::test_recovered_candidates_remain_hold 0.003s
PASS tests.test_recovery_reporting::test_failed_recovery_mode_retains_exit_and_log 0.004s
FAIL tests.test_reference_issue_evidence::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report 0.199s
PASS tests.test_reference_issue_evidence::test_ambiguity_reports_sorted_qualified_candidates_and_caps_list 0.000s
PASS tests.test_reference_issue_evidence::test_relative_resolution_keeps_exact_preference_and_separates_failure_types 0.000s
PASS tests.test_reference_issue_evidence::test_reference_audit_keeps_unique_records_only_and_bounds_per_asset 0.001s
PASS tests.test_reference_issue_evidence::test_candidate_identity_with_overlarge_chain_is_bounded_and_json_safe 0.000s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[4-Survey Beacon] 0.104s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[12-Calibration Beacon] 0.140s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-images-v1] 10.080s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-all-v1] 8.564s
PASS tests.test_retime_ownership_edges::test_retime_same_fps_still_requires_local_exclusive_scene_ownership 1.420s
PASS tests.test_retime_ownership_edges::test_nested_tagged_collections_do_not_retime_each_others_strips 1.169s
PASS tests.test_retime_ownership_edges::test_independent_collections_track_their_own_rates_across_repeated_retimes 1.629s
PASS tests.test_rgb48_edges::test_rgb48_texture_preserves_distinct_channels_and_lsb_in_exr 0.005s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07-0-needs 30 bytes] 0.004s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07\xe8\x03-1-requires a linear] 0.004s
PASS tests.test_rgb48_edges::test_rgb48_packed_image_pixels_survive_blender_reopen 2.554s
PASS tests.test_rgba64_decode::test_rgba64_preserves_every_u16_value_and_little_endian_channel_order 0.035s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[-0] 0.001s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[--1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-True] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-1.0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[source6-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[not bytes-1] 0.000s
PASS tests.test_rig_edges_0700::test_native_skin_reopens_appends_and_rejects_disabled_deformation 2.159s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_absent_or_competing_storage_is_not_guessed 0.001s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_exact_scalar_index_encoding 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_explicit_weights_are_preserved 0.000s
PASS tests.test_scene_mixed_scope::test_marked_scene_with_unclassified_ordinary_sibling_is_not_labeled_scene_only 0.411s
PASS tests.test_scene_mixed_scope::test_conflicting_explicit_flags_quarantine_scene_members 0.005s
PASS tests.test_setup::test_setup_rejects_altered_dotnet_installer 0.036s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[4-Survey Beacon] 0.109s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[12-Calibration Beacon] 0.110s
PASS tests.test_shadow_cast_edges::test_shadow_off_through_isolated_pipeline 8.539s
PASS tests.test_shadow_cast_edges::test_shadow_off_after_reopen_and_append 42.752s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[run] 0.005s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[index] 0.004s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[run] 0.030s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[index] 0.006s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping0] 0.001s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping1] 0.002s
PASS tests.test_sort_cli::test_run_rejects_experience_db_at_override_file 0.004s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../b/dep.assets-b/dep.assets] 0.142s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[./nested/dep.assets-a/nested/dep.assets] 0.105s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[..\\b\\dep.assets-b/dep.assets] 0.097s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../missing/dep.assets-None] 0.101s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../../dep.assets-None] 0.097s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[dep.assets-a/dep.assets] 0.145s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[archive:/logical/dep.assets-a/dep.assets] 0.098s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[output] 0.003s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[db] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[ancestor] 0.003s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[selected] 0.002s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[hardlink] 0.002s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[sibling_resource] 0.002s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[True] 0.002s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[False] 0.003s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_contradictory_renderer_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_duplicate_current_identity_rejected 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_explicit_coverage_accepts_a_different_source_scope 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_partial_mesh_coverage_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_pinned_fixture_and_exact_queue 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_raw_scene_filter_conflicts_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_reject_wrong_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_stale_reason_rejected 0.001s
PASS tests.test_sprite_atlas::test_atlas_export_has_exact_color_alpha_and_source_ids 0.003s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[duplicate-exactly once] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[missing-exactly once] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tags-only-tags alone] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[invalid-atlas-incompatible reference] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[wrong-member-incompatible reference] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tight-packing] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[rotate-packing] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[out-of-bounds-beyond] 0.003s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[variant-variant] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[trim-offset] 0.002s
PASS tests.test_sprite_atlas::test_atlas_keeps_embedded_alpha_without_split_texture 0.002s
PASS tests.test_sprite_atlas::test_atlas_rejects_wrong_sized_split_alpha 0.002s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1-FILE] 0.015s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[2-HOLD] 0.011s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[-1-HOLD] 0.014s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1.25-HOLD] 0.017s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[False] 0.172s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[True] 0.224s
PASS tests.test_streamed_scene_diagnostics::test_scene_filename_does_not_hide_native_errors 0.005s
PASS tests.test_streamed_scene_diagnostics::test_scene_only_diagnostic_is_published_without_fake_hold_or_recovery 0.026s
PASS tests.test_texture_precision::test_float_exr_stores_first_mip_top_down_and_keeps_original_channel_words 0.002s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides0-needs 80 bytes] 0.002s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides1-reports 65 payload bytes] 0.002s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides2-requires a linear] 0.002s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides3-no stripped mips] 0.002s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides4-unswizzled] 0.002s
PASS tests.test_texture_precision::test_nonfinite_float_never_replaces_existing_output 0.002s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[nan] 0.002s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[inf] 0.002s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[-inf] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides0-needs 40 bytes] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides1-reports 31 payload bytes] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides2-needs 32 bytes] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides3-no stripped mips] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides4-unswizzled] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides5-Invalid mip count] 0.002s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides6-requires a declared mip count] 0.002s
PASS tests.test_texture_precision::test_half_exr_keeps_base_mip_channel_words_from_valid_chain 0.002s
PASS tests.test_thumbnail_framing::test_thumbnail_fits_both_orientations 3.559s
PASS tests.test_toolchain_identity::test_decoder_dependency_changes_invalidate_qualification 0.000s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error0] 0.002s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error1] 0.002s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_surfaces_unexpected_errors 0.002s
PASS tests.test_unity_discovery_errors::test_name_discovery_surfaces_unexpected_errors 0.002s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-False] 0.091s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-True] 0.132s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-True] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-False] 0.119s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-True] 0.091s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-False] 0.095s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-True] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-False] 0.091s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-True] 0.098s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-False] 0.131s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-True] 0.093s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-False] 0.237s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-True] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-False] 0.090s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-True] 0.159s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-False] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-True] 0.093s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-False] 0.098s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-False] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-True] 0.086s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[7] 0.108s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[9] 0.244s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[False] 0.023s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[True] 0.024s
PASS tests.test_unityfs_intake::test_truncated_header[8] 0.023s
PASS tests.test_unityfs_intake::test_truncated_header[13] 0.023s
PASS tests.test_unityfs_intake::test_truncated_header[34] 0.016s
PASS tests.test_unityfs_intake::test_declared_size_exceeds_available_bytes 0.022s
PASS tests.test_unityfs_intake::test_other_bundle_signatures_delegated 0.002s
PASS tests.test_unityfs_intake::test_front_metadata_admitted 0.001s
PASS tests.test_unityfs_intake::test_worker_preflights_truncated_bundle_without_invoking_unitypy 0.117s
PASS tests.test_unityfs_intake::test_recovery_does_not_retry_rejected_bundle_with_another_parser 0.032s
PASS tests.test_unityfs_intake::test_recovery_waits_when_worker_produced_no_intake_verdict 0.030s
PASS tests.test_unityfs_intake::test_mixed_worker_preserves_good_inputs_and_rejection_evidence 0.120s
PASS tests.test_unityfs_intake::test_admitted_bundle_keeps_normal_recovery_route 0.129s
PASS tests.test_unitypackage::test_editor_package_to_blender[embedded] 9.991s
PASS tests.test_unitypackage::test_editor_package_to_blender[external] 9.189s
PASS tests.test_unitypackage::test_editor_package_to_blender[fbx-names] 10.248s
PASS tests.test_unitypackage::test_package_missing_texture_and_conflicting_slot_order 1.169s
PASS tests.test_unitypackage::test_mixed_directory_runs_both_adapters 12.144s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-ScannerSurface-PREVIEW] 11.137s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-UnmatchedSurface-HOLD] 4.703s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Unexpected)-ScannerSurface-HOLD] 6.379s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[oversized] 2.222s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[missing] 0.895s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[file-id] 0.895s
PASS tests.test_unitypackage::test_editor_package_keeps_original_texture_bytes 8.638s
PASS tests.test_unitypackage::test_package_rejects_duplicate_guid_member 0.002s
PASS tests.test_unitypackage::test_custom_material_ambiguous_base_texture_holds 0.000s
PASS tests.test_unitypackage::test_material_list_cannot_guess_between_same_named_fbx_files 1.617s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Standard-_METALLICGLOSSMAP-False] 7.811s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Universal Render Pipeline/Lit-_METALLICSPECGLOSSMAP-True] 8.560s
PASS tests.test_unitypackage::test_material_yaml_preserves_identifiers_and_rejects_duplicate_properties 0.001s
PASS tests.test_unitypackage::test_standard_scalar_ignores_obsolete_urp_smoothness_value 0.000s
PASS tests.test_unitypackage::test_urp_does_not_sample_obsolete_main_texture 0.000s
PASS tests.test_unitypackage::test_package_overflowing_material_scalar_does_not_poison_material_library 0.012s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[-1] 0.001s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[3000] 0.000s
PASS tests.test_unverified_effect_material::test_opaque_fallback_disclaimer_survives_blender_reopen 1.514s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[1-Front] 0.001s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[2-Back] 0.001s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats0-ints0] 0.001s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_off_unset_and_standard_do_not_gain_directional_preview 0.000s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[0-False-BUILD] 0.133s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-False-HOLD] 0.156s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-False-HOLD] 0.126s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-True-BUILD] 0.132s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-True-BUILD] 0.197s
PASS tests.test_urp_cull_edges::test_reopened_materials_render_only_the_source_facing_sides 29.367s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[material-back] 0.113s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[inherited-back] 0.108s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[override] 0.109s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[inherited] 0.232s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-False] 0.112s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-True] 0.114s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-False] 0.121s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-True] 0.172s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[wrong-forward-binding] 0.190s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-gbuffer] 0.129s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-untagged-pass] 0.105s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-fixed-back] 0.106s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-different-property] 0.106s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-fixed-back] 0.105s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-different-property] 0.105s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_for_fixed_back_in_pass_with_disagreeing_color_tags 0.284s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[gbuffer] 0.107s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[untagged] 0.104s
PASS tests.test_urp_cull_inherited::test_explicit_off_does_not_need_shader_default_or_matching_shadow_pass 0.112s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-explicit] 0.107s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-inherited] 0.106s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-explicit] 0.106s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-inherited] 0.106s
PASS tests.test_urp_cull_inherited::test_urp_unlit_effective_off_still_builds_strict 0.108s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[lit] 28.453s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[unlit] 26.675s
PASS tests.test_uv_reopen_audit_edges::test_loose_vertex_normal_and_tangent_roundtrip 1.985s
PASS tests.test_verified_reuse::test_index_cache_is_invalidated_by_source_changes 2.136s
PASS tests.test_verified_reuse::test_verified_reuse_checks_pair_hashes_and_source 17.746s
PASS tests.test_visual_frontier_existing::test_exact_visible_same_root_find_validated_bytes 0.002s
PASS tests.test_visual_frontier_existing::test_wrong_source_texture_or_hash_cannot_suppress 0.002s
PASS tests.test_visual_frontier_existing::test_reject_nonlocal_artifact_paths_or_links 0.002s
PASS tests.test_visual_frontier_existing::test_unpinned_frontier_rejected 0.001s
PASS tests.test_visual_frontier_existing::test_explicit_scope_excludes_other_roots 0.002s
PASS tests.test_visual_hold_frontier::test_disjoint_root_does_not_create_ordinary_candidate 0.000s
PASS tests.test_visual_hold_frontier::test_intersection_matches_only_single_root_per_lane 0.000s
PASS tests.test_visual_hold_frontier::test_donor_duplicates_require_review_and_do_not_hide_other_root 0.000s
PASS tests.test_visual_hold_frontier::test_inactive_scene_hits_and_unchanged_reviews_are_not_prioritized 0.000s
PASS tests.test_visual_hold_frontier::test_no_cross_mesh_renderer_reuse_and_source_digest 0.000s
PASS tests.test_visual_hold_overlay::test_overlay_preserves_all_source_and_status_fields 0.000s
PASS tests.test_visual_hold_overlay::test_changed_reason_resurfaces 0.000s
PASS tests.test_visual_hold_overlay::test_missing_mark_resurfaces_and_impostors_fail 0.000s
PASS tests.test_visual_hold_queue::test_ordinary_donor_is_not_original_link_or_promotion 0.001s
PASS tests.test_visual_hold_queue::test_original_route_separate_and_existing_color_excluded 0.000s
PASS tests.test_visual_hold_queue::test_conflicting_authored_slots_not_selectable 0.000s
PASS tests.test_visual_hold_queue::test_duplicate_manifest_and_wrong_digest_rejected 0.000s
PASS tests.test_visual_hold_queue::test_nonscene_real_texture_with_exact_ownership_and_incomplete_rows 0.001s
PASS tests.test_visual_hold_queue::test_unresolved_and_non_contiguous_materials_do_not_prove_links 0.001s
PASS tests.test_visual_hold_queue::test_scene_witness_scope_and_archive_lineage_are_separate 0.001s
PASS tests.test_visual_hold_queue::test_reviewed_hold_is_deprioritized_without_dropping_counts 0.001s
PASS tests.test_visual_hold_queue::test_changed_ledger_reason_reopens_scope_and_stale_pins_reject 0.000s
PASS tests.test_visual_hold_queue::test_review_source_pin_and_duplicate_rows_fail_closed 0.000s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWar] 0.112s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWarNoFog] 0.122s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_EmissionMap-packed] 0.000s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_Emission_Texture-color] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_uses_declared_albedo_and_retains_unmapped_layer 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[None-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations1-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations2-False] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_does_not_promote_strict_or_opt_in_unverified_sibling 0.000s
PASS tests.test_wz_terrain_material::test_compiled_terrain_serialized_shader_controls_preview 0.207s
PASS tests.test_wz_terrain_material::test_terrain_preview_rgb_survives_packing_reopen_and_an_alpha_zero_texel 1.517s
PASS tests.test_wz_terrain_material::test_reviewed_terrain_pass_maps_independent_uv2_red_layer 0.005s
```

### tmp/gtb-fixed53.xml

```text
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-images-v1] 5.099s
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-all-v1] 4.549s
PASS tests.test_action_override_ownership::test_conflicting_replacements_for_same_original_are_held 0.197s
PASS tests.test_action_override_ownership::test_distinct_originals_can_share_the_same_replacement 0.117s
PASS tests.test_action_timing_edges::test_packed_stream_preserves_authored_steps_close_to_clip_boundaries 0.000s
PASS tests.test_action_timing_edges::test_packed_dense_clip_does_not_duplicate_rounding_neighbor 0.000s
PASS tests.test_action_timing_edges::test_blender_round_trip_preserves_or_rejects_boundary_steps 0.630s
PASS tests.test_activation::test_activation_playback[pack-images-v1] 4.460s
PASS tests.test_activation::test_activation_playback[pack-all-v1] 4.815s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[source-index] 0.130s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[hold-report] 0.164s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque] 6.352s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout] 5.986s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness] 5.998s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Standard] 6.337s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit] 6.803s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Standard] 6.859s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit] 6.696s
PASS tests.test_analyzer_scan_edges::test_directory_scan_prunes_git_metadata_before_traversal 0.002s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[False] 0.158s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[True] 0.146s
PASS tests.test_ao_shadow_material::test_shadow_gate_does_not_apply_to_an_unrelated_surface 0.000s
PASS tests.test_audio_edge_cases::test_ogg_exports_original_bytes 0.010s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[magic-only] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-segment-table] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-final-packet] 0.002s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[complete-pages-without-eos] 0.002s
PASS tests.test_audio_integrity::test_streamed_wav_exports_original_bytes_with_odd_metadata 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[truncated-stream] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-audio-data] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-format] 0.003s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[chunk-claims-more-than-container] 0.003s
PASS tests.test_bind_matrix_precision::test_near_axis_bind_pose_and_skin_match_after_reopen_and_append 0.659s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[asset.blend] 0.002s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[sheet.png] 0.002s
PASS tests.test_blend_publication::test_post_validation_source_change_is_rejected 0.001s
PASS tests.test_blend_publication::test_valid_pair_publishes_both_checksums 0.002s
PASS tests.test_blend_publication::test_preexisting_destination_is_not_destroyed_on_pair_conflict 0.001s
PASS tests.test_blend_publication::test_second_link_failure_rolls_back_first_candidate 0.002s
PASS tests.test_blend_publication::test_preview_created_during_copy_is_never_replaced 0.002s
PASS tests.test_blend_publication::test_publication_does_not_require_hardlinks_when_atomic_rename_is_supported 0.002s
PASS tests.test_blend_publication::test_atomic_rename_fallback_never_overwrites_a_destination 0.001s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_reopened_blender_capture_reads_evaluated_geometry_at_two_ticks 1.250s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_uninstrumented_evaluated_mesh_leaves_no_capture 1.110s
PASS tests.test_category_overrides::test_no_file_and_empty_object_are_legal 0.001s
PASS tests.test_category_overrides::test_exact_supported_labels_and_stable_ids_are_preserved 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","aaaaaaaaaaaaaaaaaaaaaaaa":"Objects"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","\\u0061aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":-JSON] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[["Animals"]-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[null-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"AAAAAAAAAAAAAAAAAAAAAAAA":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa*":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"folder/Chicken":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"animals"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Textures"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals "}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":["Animals"]}-category] 0.001s
PASS tests.test_category_overrides::test_invalid_utf8_is_rejected_with_filename 0.001s
PASS tests.test_category_overrides::test_even_whitespace_only_oversize_is_rejected 0.002s
PASS tests.test_category_overrides::test_missing_file_is_an_os_error_with_filename 0.001s
PASS tests.test_category_overrides::test_directory_is_rejected_as_not_a_regular_config_file 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChickenWhite-Animals] 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[01_AtlanticSalmon-LOD2-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[BirdBlue-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[VFXSmoke2-VFX] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[NPCGuard07-Characters] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ShedDoor-Objects] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[OakTree2-Nature] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Experimental_001-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChairChicken-Unsorted] 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Sunfishery-Unsorted] 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Cathedral-Unsorted] 0.001s
PASS tests.test_category_rules::test_closest_exact_directory_wins_over_name_and_outer_directory 0.000s
PASS tests.test_category_rules::test_path_basename_and_similar_segments_are_not_category_evidence 0.000s
PASS tests.test_category_rules::test_path_alias_conflict_is_order_independent_and_not_resolved_by_name 0.000s
PASS tests.test_category_rules::test_agreeing_path_aliases_win_over_name 0.000s
PASS tests.test_category_rules::test_explicit_override_wins_even_on_conflicting_paths 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Not a category] 0.001s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[objects] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Textures] 0.000s
PASS tests.test_category_rules::test_compatibility_wrapper_returns_category_without_basis 0.000s
PASS tests.test_checkpoint_audit::test_manifest_reports_missing_changed_unexpected_paths 0.003s
PASS tests.test_checkpoint_audit::test_inventory_ignores_only_build_caches_and_rejects_symlink 0.002s
PASS tests.test_checkpoint_audit::test_verify_fails_on_forged_manifest_and_never_writes 0.005s
PASS tests.test_checkpoint_audit::test_verify_rejects_symlink_manifest 0.003s
PASS tests.test_checkpoint_audit::test_trusted_pin_rejects_self_consistent_replacement 0.002s
PASS tests.test_checkpoint_audit::test_record_does_not_write_manifest_with_unsupported_path 0.002s
PASS tests.test_cleanup_index::test_index_worker_request_and_enrichment_keep_existing_contract 0.026s
FAIL tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[index-required0-120] 0.003s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[run-required1-900] 0.002s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[False] 0.000s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[True] 0.000s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[17-H-H] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[20-I-I] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[74-H-f] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[73-H-f] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-index-options0-source_index] 0.002s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_index_positive_timeout_forwarded 0.001s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[hashes] 0.004s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[file] 0.004s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[preview] 0.002s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-missing] 0.024s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-hash] 0.009s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-missing] 0.009s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-hash] 0.011s
PASS tests.test_cull_default_policy::test_inherited_back_and_authored_back_share_the_rendered_visibility 0.001s
PASS tests.test_cull_default_policy::test_valid_override_wins_without_shader_default 0.000s
PASS tests.test_cull_default_policy::test_invalid_override_does_not_fall_back_to_supported_shader_default 0.000s
PASS tests.test_cull_default_policy::test_non_urp_material_ignores_urp_shader_evidence 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-None] 0.001s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-2] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-2] 0.000s
PASS tests.test_decorative_shadow_preview::test_isolated_decorative_ao_leaf_becomes_explicit_partial_preview 0.166s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[False-standalone] 0.116s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-animated] 0.194s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-different-name] 0.110s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-mixed-materials] 0.142s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-shadow-only] 0.170s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-lod] 0.117s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-has-child] 0.125s
PASS tests.test_decorative_shadow_preview::test_omission_is_published_as_preview_not_ready 7.441s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[False] 0.151s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[True] 0.112s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[literal] 0.110s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[empty] 0.109s
PASS tests.test_effect_reference_compare.ComparisonTests::test_capture_contract_rejects_incompatible_metadata 0.002s
PASS tests.test_effect_reference_compare.ComparisonTests::test_cli_exit_codes_and_untrusted_provenance_disclaimer 0.089s
PASS tests.test_effect_reference_compare.ComparisonTests::test_empty_candidate_is_mismatch_not_a_match 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_keyed_match_with_tolerance 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_missing_ids_and_differences_in_geometry 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_empty_reference 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_incomplete_timing_or_geometry 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_sample_schedule_changes_even_when_samples_fit_new_step 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_trail_is_ordered_and_counts_points 0.000s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2021.3.34f1-None] 0.146s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2023.2.0f1-scale1] 0.244s
PASS tests.test_effect_source_spaces::test_nonfinite_line_uv_scale_holds_with_source_evidence 0.135s
PASS tests.test_effect_source_spaces::test_modern_line_uv_scale_after_reopen 2.162s
PASS tests.test_effects::test_unity_effect_source_evidence 1.703s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-27.5-27.5] 0.204s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-inf-Infinity] 0.201s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[False-27.5-None] 0.204s
PASS tests.test_effects::test_particle_mesh_renderer_serialized_evidence 0.275s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[True] 0.411s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[False] 0.204s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-images-v1] 4.302s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-all-v1] 4.359s
PASS tests.test_effects::test_disabled_line_renderer_preserves_viewport_state 4.502s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[0] 0.223s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[1] 0.192s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[2] 0.196s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-True] 0.197s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-False] 0.393s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-True] 0.220s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-False] 0.203s
PASS tests.test_exact_root::test_asset_id_selects_only_one_root 1.308s
PASS tests.test_exact_root::test_unknown_root_is_never_a_broad_build 1.548s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[one-wide-UV0-1 components] 0.083s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[nonfinite-UV0-non-finite] 0.108s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[packed-truncated-UV0, UV2, UV7-truncated payload] 0.080s
PASS tests.test_extended_uv::test_packed_channel_offsets_are_cumulative 0.083s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[extended-pack-images-v1] 1.239s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[packed-pack-all-v1] 1.044s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[0] 0.017s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[124] 0.014s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[-9] 0.013s
PASS tests.test_fbx_append_takes::test_rigged_fbx_preserves_both_importer_takes_after_collection_append 0.734s
PASS tests.test_fbx_append_takes::test_fbx_stashed_take_preserves_fractional_and_negative_frame_coordinates 0.537s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[None-0-empty_fbx] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic unvalidated candidate-0-validation_required] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic partial candidate-124-worker_failed] 0.003s
PASS tests.test_fbx_reopen_audit_edges::test_fbx_reopen_audit_detects_muted_motion_curve 0.605s
PASS tests.test_fbx_timing::test_fbx_keeps_source_frames_and_nonzero_take_start 1.147s
PASS tests.test_fbx_timing_edges::test_native_append_rejected_retime_preserves_trimmed_clip 0.554s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-half] 5.679s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-float] 5.811s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64] 5.902s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64-streamed] 5.791s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-images-v1] 4.875s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-all-v1] 5.166s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[root owner] 0.109s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[child] 0.210s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_wellformed_nonmatch_is_not_a_warning 0.256s
PASS tests.test_geometry_edges::test_loose_vertex_uv_survives_blend_reopen_and_asset_append 1.026s
PASS tests.test_gui_input_diagnostics::test_scene_only_index_shows_input_diagnostic_in_gui 0.001s
PASS tests.test_gui_open_edges::test_repeated_row_launch_shares_live_blender_but_distinct_asset_opens 0.001s
PASS tests.test_gui_open_edges::test_failed_launch_can_be_retried 0.001s
PASS tests.test_gui_open_edges::test_background_poll_reaps_exited_blender_windows_and_stops_when_empty 0.001s
PASS tests.test_gui_open_edges::test_missing_asset_does_not_launch_blender_or_block_future_open 0.001s
PASS tests.test_gui_result_batching::test_large_result_is_rendered_in_bounded_ui_ticks 0.001s
PASS tests.test_historic_color_archive::test_exact_full_ids_byte_hash_and_clear_limitations 0.002s
PASS tests.test_historic_color_archive::test_multiple_originals_can_point_to_one_asset 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts0] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts1] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts2] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts3] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts4] 0.001s
PASS tests.test_historic_color_archive::test_pin_and_exact_allowlist_required 0.001s
PASS tests.test_historic_color_archive::test_scope_never_reads_unrelated_members 0.001s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[True] 0.109s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[False] 0.157s
PASS tests.test_hold_action_evidence::test_unsupported_loop_with_missing_source_binding_cannot_claim_samples 0.109s
PASS tests.test_hold_action_evidence::test_generic_root_local_transform_is_only_authored_source_evidence 0.107s
PASS tests.test_hold_action_evidence::test_motion_float_binding_is_not_treated_as_generic_root_evidence 0.112s
PASS tests.test_hold_action_evidence::test_shared_source_clip_retains_each_nested_animator_owner_separately 0.104s
PASS tests.test_hold_action_evidence::test_generic_root_flag_without_an_exact_root_euler_target_stays_unproved 0.145s
PASS tests.test_hold_action_evidence::test_unknown_visual_scalar_never_claims_root_clip_parity 0.125s
PASS tests.test_hold_publication::test_distinct_hold_entries_with_shared_id_prefix_keep_their_own_reports 0.001s
PASS tests.test_index_evidence_edges::test_index_routes_static_lod_as_preview_evidence 0.452s
PASS tests.test_index_evidence_edges::test_index_routes_material_and_animation_previews_without_reclassifying_holds 0.162s
PASS tests.test_index_evidence_edges::test_index_keeps_clean_source_pass_without_preview_diagnostic 0.124s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[direct] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[symlink] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[hardlink] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-database] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-database] 0.002s
PASS tests.test_input_integrity_audit::test_selected_native_bundle_protects_discovered_sibling_dependency 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[primary] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[companion] 0.002s
PASS tests.test_input_integrity_audit::test_game_folder_symlink_is_rejected_before_creating_database 0.002s
PASS tests.test_input_integrity_audit::test_single_selected_file_allows_separate_sibling_destinations 0.508s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary0-errors0-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary1-errors1-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary2-errors2-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary3-errors3-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary4-errors4-0] 0.001s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-True] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-False] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-True] 0.007s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-False] 0.006s
PASS tests.test_light_evidence::test_root_discovery_keeps_source_light_without_certifying_playback 0.010s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[True] 0.070s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[False] 0.074s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides0] 0.072s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides1] 0.072s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides2] 0.072s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[index] 0.215s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[export] 0.377s
PASS tests.test_lod::test_compiled_lod_source_provenance_and_hold 1.398s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-images-v1] 6.545s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-all-v1] 6.930s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-images-v1] 3.952s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-all-v1] 3.391s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-100] 0.172s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-200] 0.139s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-300] 0.124s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-400] 0.091s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-100] 0.091s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-200] 0.213s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-300] 0.094s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-400] 0.099s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[False] 0.001s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[True] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_hdr_product_after_blender_reopen 0.457s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords0] 0.001s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords1] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[1-keywords2] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_metallic_preview_keeps_expected_metallic_inputs 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_fallback_survives_blender_reopen 0.502s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWar] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[nan] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[-inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[color] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[scale] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[offset] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Texture-expected_tint0-expected_slots0] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Color-expected_tint1-expected_slots1] 0.000s
PASS tests.test_material_socket_edges::test_muted_base_tint_changes_render_and_fails_reopen_verification 0.795s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-False] 0.003s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-True] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-False] 0.002s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-True] 0.008s
PASS tests.test_media_publication::test_file_copy_publishes_verified_bytes_and_deduplicates 0.002s
PASS tests.test_media_publication::test_conflicting_media_keeps_first_verified_record_and_bytes 0.002s
PASS tests.test_media_publication::test_media_can_publish_without_hardlinks 0.002s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid16-None] 0.097s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid32-None] 0.088s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[short_triangle-not a multiple of 3] 0.145s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned-2-byte index offset] 0.092s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned32-4-byte index offset] 0.081s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[past_end-exceed the 180-index buffer] 0.088s
PASS tests.test_morph_reopen_edges::test_native_morph_reopens_and_appends_with_live_relative_deformation 0.746s
PASS tests.test_native_animation_boundaries::test_dense_authored_start_and_next_sample_survive_append 1.766s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[0-True] 1.897s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[1-False] 1.774s
PASS tests.test_native_animation_boundaries::test_legacy_unsupported_inherited_wrap_holds_before_build 0.155s
PASS tests.test_native_append_retime::test_native_collection_append_retimes_from_seconds 1.041s
PASS tests.test_native_asset_categories::test_native_category_path_name_override_and_spec_agree 0.554s
PASS tests.test_native_asset_categories::test_native_effect_name_and_manual_override_preserve_metadata 0.455s
PASS tests.test_native_asset_categories::test_native_authored_effect_path_wins_over_name 0.201s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-../b/paint.resS-b/paint.resS] 0.078s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-..\\b\\paint.resS-b/paint.resS] 0.080s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-./nested/paint.resS-a/nested/paint.resS] 0.077s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-nested/paint.resS-a/nested/paint.resS] 0.076s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-paint.resS-a/paint.resS] 0.077s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-../b/paint.resS-b/paint.resS] 0.081s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-..\\b\\paint.resS-b/paint.resS] 0.191s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-./nested/paint.resS-a/nested/paint.resS] 0.082s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-nested/paint.resS-a/nested/paint.resS] 0.081s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-paint.resS-a/paint.resS] 0.081s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../missing/paint.resS-0-64] 0.079s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../../paint.resS-0-64] 0.102s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-..\\missing\\paint.resS-0-64] 0.076s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-/a/paint.resS-0-64] 0.078s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-C:/a/paint.resS-0-64] 0.075s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-archive:/unknown/paint.resS-0-64] 0.076s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-1-64] 0.076s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-0-0] 0.076s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../missing/paint.resS-0-64] 0.077s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../../paint.resS-0-64] 0.075s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-..\\missing\\paint.resS-0-64] 0.075s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-/a/paint.resS-0-64] 0.077s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-C:/a/paint.resS-0-64] 0.181s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-archive:/unknown/paint.resS-0-64] 0.075s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-1-64] 0.077s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-0-0] 0.076s
PASS tests.test_native_payload_integrity::test_nonlocal_bare_stream_is_ambiguous 0.076s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-True] 0.004s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-False] 0.004s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[wrong-CAB-True] 0.004s
PASS tests.test_native_payload_integrity::test_texture_index_checks_bounds_without_reading_the_range 0.003s
PASS tests.test_native_payload_integrity::test_mesh_and_audio_use_exact_relative_payloads 0.081s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-False] 0.077s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-True] 0.076s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-False] 0.077s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-True] 0.077s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Floats-_Glossiness-0.5] 0.075s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Colors-_Color-value1] 0.077s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Mode-1] 0.077s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Metallic-1] 0.076s
PASS tests.test_native_payload_integrity::test_normalized_property_names_cannot_silently_repeat 0.000s
PASS tests.test_native_payload_integrity::test_single_null_texture_and_consistent_mixed_scalar_are_valid 0.079s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-False] 0.114s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-True] 0.113s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-False] 0.242s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-True] 0.087s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-False] 0.088s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-True] 0.111s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-False] 0.141s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-True] 0.147s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-False] 0.119s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-True] 0.138s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-False] 0.152s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-True] 0.150s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-False] 0.135s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-True] 0.131s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-4] 0.146s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-1] 0.140s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-4] 0.135s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-1] 0.136s
PASS tests.test_native_payload_integrity::test_valid_block_compressed_texture_uses_its_own_decoder 0.296s
PASS tests.test_next_action_bindings::test_distinct_dense_frames_that_collapse_to_same_time_are_held 0.000s
PASS tests.test_next_action_bindings::test_dense_position_keeps_sample_major_bindings_at_nonzero_clip_origin 0.000s
PASS tests.test_next_action_fidelity::test_duplicate_streamed_initial_channel_is_not_resolved_last_writer_wins 0.000s
PASS tests.test_next_action_fidelity::test_disjoint_streamed_initial_records_preserve_pose_until_first_authored_key 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_accepts_tiny_step_and_small_numeric_noise 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_adjacent_tick_even_if_times_still_increase 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_falsely_matching_geometry_at_different_ticks 0.000s
PASS tests.test_normal_precision::test_recover_normal_encoding_without_relaxing_comparison 0.591s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[launch] 0.132s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[copy] 0.153s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Signal Tone-FILE] 0.175s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Survey Beacon-HOLD] 0.144s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Signal Tone-FILE] 0.123s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Survey Beacon-HOLD] 0.158s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Signal Tone-FILE] 0.131s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Survey Beacon-HOLD] 0.130s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Signal Tone-FILE] 0.138s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Survey Beacon-HOLD] 0.139s
PASS tests.test_operational_outcomes::test_recovery_reports_streamed_scene_exclusion_without_touching_ordinary_outputs 0.132s
PASS tests.test_operational_outcomes::test_gui_shows_recovery_as_a_separate_clickable_diagnostic 0.000s
PASS tests.test_operational_outcomes::test_recovery_sidecar_failure_keeps_core_output_and_links_to_index 0.204s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[miniature] 2.755s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[large] 2.393s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[True] 0.145s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[False] 0.018s
PASS tests.test_package_asset_categories::test_package_override_preserves_stable_identity_and_existing_alias 0.023s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[True] 0.013s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[False] 0.016s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-True] 0.009s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-False] 0.011s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-True] 0.009s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-False] 0.010s
PASS tests.test_package_fbx_intake::test_package_with_unrelated_external_fbx_publishes_both_models 5.883s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[True] 0.011s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[False] 0.013s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-True] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-False] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-False] 0.005s
PASS tests.test_package_limits::test_package_binary_member_limit 0.001s
PASS tests.test_package_limits::test_package_total_limit_counts_unselected_payloads 0.001s
PASS tests.test_package_limits::test_package_text_read_budget 0.001s
PASS tests.test_package_limits::test_package_accepts_inclusive_limits_and_keeps_bytes 0.001s
PASS tests.test_package_limits::test_package_rechecks_payload_limit_before_copy 0.002s
PASS tests.test_package_limits::test_package_limits_number_of_empty_entries 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_limits_total_tar_metadata 0.001s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-False] 0.011s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-True] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-False] 0.009s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-True] 0.009s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Lit Panel-expected_materials0-expected_images0] 0.024s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[PanelSurface.mat-expected_materials1-expected_images1] 0.022s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Glow.png-expected_materials2-expected_images2] 0.028s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Casing-expected_materials3-expected_images3] 0.027s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Absent-expected_materials4-expected_images4] 0.046s
PASS tests.test_package_selection::test_selected_path_preserves_duplicate_material_and_error 0.017s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-False] 0.903s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-True] 1.063s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-False] 0.829s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-True] 0.874s
PASS tests.test_package_selection::test_filtered_model_does_not_suppress_cross_source_collision 0.033s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[gone] 0.011s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[duplicate] 0.010s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[same-size-path] 0.010s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-images-v1] 6.935s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-all-v1] 4.754s
PASS tests.test_packed_animation::test_blend_shape_shading_deltas_use_preview_status 4.963s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-images-v1] 5.729s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-all-v1] 5.031s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-images-v1] 4.586s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-all-v1] 5.079s
PASS tests.test_packed_animation::test_morph_only_unresolved_bone_hash_is_hold 1.899s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[False] 0.136s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[True] 0.105s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[partial] 0.105s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[no-good] 0.106s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[bad-attribute] 0.122s
PASS tests.test_packed_clip_isolation::test_class95_binding_has_exact_runtime_validation_diagnostic 0.106s
PASS tests.test_packed_clip_isolation::test_partial_preview_publishes_verified_playback_only 4.031s
PASS tests.test_pipeline::test_unity_round_trip[pack-images-v1] 5.581s
PASS tests.test_pipeline::test_unity_round_trip[pack-all-v1] 6.593s
PASS tests.test_pipeline::test_unknown_and_selected_file 0.798s
PASS tests.test_pipeline::test_qualified_methods_reuse_training 0.019s
PASS tests.test_pipeline::test_input_permission_and_output_location 0.018s
PASS tests.test_pipeline::test_source_index_preserves_clip_links_without_exports 1.274s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Beacon Body-Survey Beacon-Beacon Body-Mesh] 1.900s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Lift Signal-Calibration Beacon-Lift Signal-AnimationClip] 1.120s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Slider-Calibration Beacon-None-None] 1.478s
PASS tests.test_pipeline::test_native_renderer_and_filter_ownership 8.173s
PASS tests.test_pipeline::test_native_preview_counts_as_cli_success 6.390s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-images-v1] 6.091s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-all-v1] 7.484s
PASS tests.test_pipeline::test_corrupt_history_keeps_original_and_allows_conversion 5.902s
PASS tests.test_pipeline::test_isolation_startup_error_is_not_an_asset_hold 0.690s
PASS tests.test_pipeline::test_interrupted_blender_worker_resumes_unstarted_assets 0.003s
PASS tests.test_pipeline::test_category_matches_mongolian_source_labels 0.000s
PASS tests.test_pipeline::test_installed_cli_defaults_use_xdg_paths 0.071s
PASS tests.test_pipeline::test_custom_material_preview_has_explicit_status 8.999s
PASS tests.test_pipeline::test_compiled_unity_packed_metallic_preview 6.119s
PASS tests.test_pipeline::test_wzcorewar_preview_preserves_declared_tint_and_emission_after_append 8.409s
PASS tests.test_pipeline::test_compiled_cutout_uses_texture_alpha_times_tint_after_reload 6.686s
PASS tests.test_pipeline::test_preview_uses_enabled_mesh_bounds_and_preserves_source_pivot 6.486s
PASS tests.test_pipeline::test_compiled_rgba_half_keeps_extended_range_in_packed_texture 5.893s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-images-v1] 7.113s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-all-v1] 6.662s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-images-v1] 7.184s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-all-v1] 7.741s
PASS tests.test_pipeline::test_legacy_quaternion_sign_jump_is_hold 2.118s
PASS tests.test_preview_state_edges::test_initially_inactive_preview_keeps_source_state 2.694s
PASS tests.test_publication_requirements::test_valid_hashes_do_not_mask_partial_worker_checks 0.001s
PASS tests.test_publication_requirements::test_feature_specific_checks_include_layer_mappings_and_fbx_owners 0.000s
PASS tests.test_recovery_reporting::test_missing_recovery_cli_reports_fix_and_does_not_start_worker 0.002s
PASS tests.test_recovery_reporting::test_successful_recovery_without_fbx_is_not_validation_pending 0.003s
PASS tests.test_recovery_reporting::test_recovered_candidates_remain_hold 0.003s
PASS tests.test_recovery_reporting::test_failed_recovery_mode_retains_exit_and_log 0.003s
FAIL tests.test_reference_issue_evidence::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report 0.111s
PASS tests.test_reference_issue_evidence::test_ambiguity_reports_sorted_qualified_candidates_and_caps_list 0.000s
PASS tests.test_reference_issue_evidence::test_relative_resolution_keeps_exact_preference_and_separates_failure_types 0.000s
PASS tests.test_reference_issue_evidence::test_reference_audit_keeps_unique_records_only_and_bounds_per_asset 0.001s
PASS tests.test_reference_issue_evidence::test_candidate_identity_with_overlarge_chain_is_bounded_and_json_safe 0.000s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[4-Survey Beacon] 0.108s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[12-Calibration Beacon] 0.109s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-images-v1] 7.034s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-all-v1] 7.394s
PASS tests.test_retime_ownership_edges::test_retime_same_fps_still_requires_local_exclusive_scene_ownership 0.584s
PASS tests.test_retime_ownership_edges::test_nested_tagged_collections_do_not_retime_each_others_strips 0.616s
PASS tests.test_retime_ownership_edges::test_independent_collections_track_their_own_rates_across_repeated_retimes 0.745s
PASS tests.test_rgb48_edges::test_rgb48_texture_preserves_distinct_channels_and_lsb_in_exr 0.014s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07-0-needs 30 bytes] 0.009s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07\xe8\x03-1-requires a linear] 0.005s
PASS tests.test_rgb48_edges::test_rgb48_packed_image_pixels_survive_blender_reopen 1.091s
PASS tests.test_rgba64_decode::test_rgba64_preserves_every_u16_value_and_little_endian_channel_order 0.031s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[-0] 0.001s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[--1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-True] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-1.0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[source6-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[not bytes-1] 0.000s
PASS tests.test_rig_edges_0700::test_native_skin_reopens_appends_and_rejects_disabled_deformation 0.645s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_absent_or_competing_storage_is_not_guessed 0.001s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_exact_scalar_index_encoding 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_explicit_weights_are_preserved 0.000s
PASS tests.test_scene_mixed_scope::test_marked_scene_with_unclassified_ordinary_sibling_is_not_labeled_scene_only 0.375s
PASS tests.test_scene_mixed_scope::test_conflicting_explicit_flags_quarantine_scene_members 0.007s
PASS tests.test_setup::test_setup_rejects_altered_dotnet_installer 0.038s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[4-Survey Beacon] 0.122s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[12-Calibration Beacon] 0.124s
PASS tests.test_shadow_cast_edges::test_shadow_off_through_isolated_pipeline 6.341s
PASS tests.test_shadow_cast_edges::test_shadow_off_after_reopen_and_append 49.072s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[run] 0.004s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[index] 0.003s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[run] 0.086s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[index] 0.003s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping0] 0.001s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping1] 0.001s
PASS tests.test_sort_cli::test_run_rejects_experience_db_at_override_file 0.002s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../b/dep.assets-b/dep.assets] 0.100s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[./nested/dep.assets-a/nested/dep.assets] 0.128s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[..\\b\\dep.assets-b/dep.assets] 0.095s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../missing/dep.assets-None] 0.093s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../../dep.assets-None] 0.094s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[dep.assets-a/dep.assets] 0.093s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[archive:/logical/dep.assets-a/dep.assets] 0.095s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[output] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[db] 0.001s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[ancestor] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[selected] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[hardlink] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[sibling_resource] 0.001s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[True] 0.002s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[False] 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_contradictory_renderer_rejected_even_with_valid_digest 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_duplicate_current_identity_rejected 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_explicit_coverage_accepts_a_different_source_scope 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_partial_mesh_coverage_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_pinned_fixture_and_exact_queue 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_raw_scene_filter_conflicts_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_reject_wrong_digest 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_stale_reason_rejected 0.000s
PASS tests.test_sprite_atlas::test_atlas_export_has_exact_color_alpha_and_source_ids 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[duplicate-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[missing-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tags-only-tags alone] 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[invalid-atlas-incompatible reference] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[wrong-member-incompatible reference] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tight-packing] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[rotate-packing] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[out-of-bounds-beyond] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[variant-variant] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[trim-offset] 0.001s
PASS tests.test_sprite_atlas::test_atlas_keeps_embedded_alpha_without_split_texture 0.002s
PASS tests.test_sprite_atlas::test_atlas_rejects_wrong_sized_split_alpha 0.002s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1-FILE] 0.016s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[2-HOLD] 0.009s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[-1-HOLD] 0.016s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1.25-HOLD] 0.016s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[False] 0.160s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[True] 0.431s
PASS tests.test_streamed_scene_diagnostics::test_scene_filename_does_not_hide_native_errors 0.004s
PASS tests.test_streamed_scene_diagnostics::test_scene_only_diagnostic_is_published_without_fake_hold_or_recovery 0.101s
PASS tests.test_texture_precision::test_float_exr_stores_first_mip_top_down_and_keeps_original_channel_words 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides0-needs 80 bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides1-reports 65 payload bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides2-requires a linear] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_nonfinite_float_never_replaces_existing_output 0.002s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[nan] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[inf] 0.002s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[-inf] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides0-needs 40 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides1-reports 31 payload bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides2-needs 32 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides5-Invalid mip count] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides6-requires a declared mip count] 0.001s
PASS tests.test_texture_precision::test_half_exr_keeps_base_mip_channel_words_from_valid_chain 0.001s
PASS tests.test_thumbnail_framing::test_thumbnail_fits_both_orientations 2.385s
PASS tests.test_toolchain_identity::test_decoder_dependency_changes_invalidate_qualification 0.000s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error0] 0.002s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error1] 0.001s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_surfaces_unexpected_errors 0.001s
PASS tests.test_unity_discovery_errors::test_name_discovery_surfaces_unexpected_errors 0.001s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-False] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-False] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-True] 0.092s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-False] 0.092s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-True] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-False] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-False] 0.090s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-True] 0.083s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-True] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-False] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-True] 0.346s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-True] 0.125s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-False] 0.101s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-True] 0.122s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-False] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-True] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-True] 0.107s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-False] 0.101s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-True] 0.082s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[7] 0.105s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[9] 0.102s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[False] 0.015s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[True] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[8] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[13] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[34] 0.014s
PASS tests.test_unityfs_intake::test_declared_size_exceeds_available_bytes 0.014s
PASS tests.test_unityfs_intake::test_other_bundle_signatures_delegated 0.001s
PASS tests.test_unityfs_intake::test_front_metadata_admitted 0.001s
PASS tests.test_unityfs_intake::test_worker_preflights_truncated_bundle_without_invoking_unitypy 0.223s
PASS tests.test_unityfs_intake::test_recovery_does_not_retry_rejected_bundle_with_another_parser 0.029s
PASS tests.test_unityfs_intake::test_recovery_waits_when_worker_produced_no_intake_verdict 0.029s
PASS tests.test_unityfs_intake::test_mixed_worker_preserves_good_inputs_and_rejection_evidence 0.121s
PASS tests.test_unityfs_intake::test_admitted_bundle_keeps_normal_recovery_route 0.227s
PASS tests.test_unitypackage::test_editor_package_to_blender[embedded] 6.305s
PASS tests.test_unitypackage::test_editor_package_to_blender[external] 6.141s
PASS tests.test_unitypackage::test_editor_package_to_blender[fbx-names] 7.922s
PASS tests.test_unitypackage::test_package_missing_texture_and_conflicting_slot_order 1.274s
PASS tests.test_unitypackage::test_mixed_directory_runs_both_adapters 10.857s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-ScannerSurface-PREVIEW] 6.549s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-UnmatchedSurface-HOLD] 3.337s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Unexpected)-ScannerSurface-HOLD] 3.074s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[oversized] 1.320s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[missing] 1.207s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[file-id] 1.106s
PASS tests.test_unitypackage::test_editor_package_keeps_original_texture_bytes 5.562s
PASS tests.test_unitypackage::test_package_rejects_duplicate_guid_member 0.002s
PASS tests.test_unitypackage::test_custom_material_ambiguous_base_texture_holds 0.000s
PASS tests.test_unitypackage::test_material_list_cannot_guess_between_same_named_fbx_files 0.845s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Standard-_METALLICGLOSSMAP-False] 6.455s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Universal Render Pipeline/Lit-_METALLICSPECGLOSSMAP-True] 7.029s
PASS tests.test_unitypackage::test_material_yaml_preserves_identifiers_and_rejects_duplicate_properties 0.001s
PASS tests.test_unitypackage::test_standard_scalar_ignores_obsolete_urp_smoothness_value 0.000s
PASS tests.test_unitypackage::test_urp_does_not_sample_obsolete_main_texture 0.000s
PASS tests.test_unitypackage::test_package_overflowing_material_scalar_does_not_poison_material_library 0.011s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[-1] 0.000s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[3000] 0.000s
PASS tests.test_unverified_effect_material::test_opaque_fallback_disclaimer_survives_blender_reopen 0.953s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[1-Front] 0.001s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[2-Back] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_off_unset_and_standard_do_not_gain_directional_preview 0.000s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[0-False-BUILD] 0.133s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-False-HOLD] 0.187s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-False-HOLD] 0.244s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-True-BUILD] 0.129s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-True-BUILD] 0.161s
PASS tests.test_urp_cull_edges::test_reopened_materials_render_only_the_source_facing_sides 42.001s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[material-back] 0.142s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[inherited-back] 0.215s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[override] 0.217s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[inherited] 0.261s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-False] 0.326s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-True] 0.349s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-False] 0.232s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-True] 0.165s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[wrong-forward-binding] 0.230s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-gbuffer] 0.229s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-untagged-pass] 0.256s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-fixed-back] 0.129s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-different-property] 0.158s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-fixed-back] 0.152s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-different-property] 0.155s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_for_fixed_back_in_pass_with_disagreeing_color_tags 0.393s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[gbuffer] 0.138s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[untagged] 0.144s
PASS tests.test_urp_cull_inherited::test_explicit_off_does_not_need_shader_default_or_matching_shadow_pass 0.122s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-explicit] 0.135s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-inherited] 0.152s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-explicit] 0.132s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-inherited] 0.156s
PASS tests.test_urp_cull_inherited::test_urp_unlit_effective_off_still_builds_strict 0.171s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[lit] 44.641s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[unlit] 43.506s
PASS tests.test_uv_reopen_audit_edges::test_loose_vertex_normal_and_tangent_roundtrip 2.314s
PASS tests.test_verified_reuse::test_index_cache_is_invalidated_by_source_changes 3.165s
PASS tests.test_verified_reuse::test_verified_reuse_checks_pair_hashes_and_source 30.564s
PASS tests.test_visual_frontier_existing::test_exact_visible_same_root_find_validated_bytes 0.002s
PASS tests.test_visual_frontier_existing::test_wrong_source_texture_or_hash_cannot_suppress 0.002s
PASS tests.test_visual_frontier_existing::test_reject_nonlocal_artifact_paths_or_links 0.002s
PASS tests.test_visual_frontier_existing::test_unpinned_frontier_rejected 0.001s
PASS tests.test_visual_frontier_existing::test_explicit_scope_excludes_other_roots 0.028s
PASS tests.test_visual_hold_frontier::test_disjoint_root_does_not_create_ordinary_candidate 0.000s
PASS tests.test_visual_hold_frontier::test_intersection_matches_only_single_root_per_lane 0.004s
PASS tests.test_visual_hold_frontier::test_donor_duplicates_require_review_and_do_not_hide_other_root 0.000s
PASS tests.test_visual_hold_frontier::test_inactive_scene_hits_and_unchanged_reviews_are_not_prioritized 0.000s
PASS tests.test_visual_hold_frontier::test_no_cross_mesh_renderer_reuse_and_source_digest 0.000s
PASS tests.test_visual_hold_overlay::test_overlay_preserves_all_source_and_status_fields 0.000s
PASS tests.test_visual_hold_overlay::test_changed_reason_resurfaces 0.000s
PASS tests.test_visual_hold_overlay::test_missing_mark_resurfaces_and_impostors_fail 0.004s
PASS tests.test_visual_hold_queue::test_ordinary_donor_is_not_original_link_or_promotion 0.001s
PASS tests.test_visual_hold_queue::test_original_route_separate_and_existing_color_excluded 0.000s
PASS tests.test_visual_hold_queue::test_conflicting_authored_slots_not_selectable 0.000s
PASS tests.test_visual_hold_queue::test_duplicate_manifest_and_wrong_digest_rejected 0.000s
PASS tests.test_visual_hold_queue::test_nonscene_real_texture_with_exact_ownership_and_incomplete_rows 0.000s
PASS tests.test_visual_hold_queue::test_unresolved_and_non_contiguous_materials_do_not_prove_links 0.000s
PASS tests.test_visual_hold_queue::test_scene_witness_scope_and_archive_lineage_are_separate 0.001s
PASS tests.test_visual_hold_queue::test_reviewed_hold_is_deprioritized_without_dropping_counts 0.001s
PASS tests.test_visual_hold_queue::test_changed_ledger_reason_reopens_scope_and_stale_pins_reject 0.000s
PASS tests.test_visual_hold_queue::test_review_source_pin_and_duplicate_rows_fail_closed 0.000s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWar] 0.375s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWarNoFog] 0.334s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_EmissionMap-packed] 0.000s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_Emission_Texture-color] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_uses_declared_albedo_and_retains_unmapped_layer 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[None-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations1-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations2-False] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_does_not_promote_strict_or_opt_in_unverified_sibling 0.000s
PASS tests.test_wz_terrain_material::test_compiled_terrain_serialized_shader_controls_preview 0.381s
PASS tests.test_wz_terrain_material::test_terrain_preview_rgb_survives_packing_reopen_and_an_alpha_zero_texel 1.118s
```

### tmp/gtb-official53.xml

```text
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-images-v1] 9.324s
PASS tests.test_action_audit::test_packed_euler_door_first_frame_and_long_loop_after_append[pack-all-v1] 8.831s
PASS tests.test_action_override_ownership::test_conflicting_replacements_for_same_original_are_held 0.743s
PASS tests.test_action_override_ownership::test_distinct_originals_can_share_the_same_replacement 0.117s
PASS tests.test_action_timing_edges::test_packed_stream_preserves_authored_steps_close_to_clip_boundaries 0.000s
PASS tests.test_action_timing_edges::test_packed_dense_clip_does_not_duplicate_rounding_neighbor 0.000s
PASS tests.test_action_timing_edges::test_blender_round_trip_preserves_or_rejects_boundary_steps 1.554s
PASS tests.test_activation::test_activation_playback[pack-images-v1] 5.729s
PASS tests.test_activation::test_activation_playback[pack-all-v1] 4.713s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[source-index] 0.116s
PASS tests.test_activation::test_held_object_retains_bound_activation_evidence[hold-report] 0.115s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[opaque] 7.392s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[cutout] 6.672s
PASS tests.test_albedo_channels::test_albedo_rgb_and_alpha_survive_reopened_blend[smoothness] 6.970s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Standard] 8.710s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[shared-map-Universal Render Pipeline/Lit] 10.096s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Standard] 8.935s
PASS tests.test_albedo_channels::test_emission_rgb_is_independent_of_alpha[separate-map-Universal Render Pipeline/Lit] 9.364s
PASS tests.test_analyzer_scan_edges::test_directory_scan_prunes_git_metadata_before_traversal 0.006s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[False] 0.175s
PASS tests.test_ao_shadow_material::test_procedural_ao_shadow_is_held_in_both_modes[True] 0.167s
PASS tests.test_ao_shadow_material::test_shadow_gate_does_not_apply_to_an_unrelated_surface 0.000s
PASS tests.test_audio_edge_cases::test_ogg_exports_original_bytes 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[magic-only] 0.023s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-segment-table] 0.005s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[truncated-final-packet] 0.003s
PASS tests.test_audio_edge_cases::test_incomplete_ogg_does_not_get_published[complete-pages-without-eos] 0.004s
PASS tests.test_audio_integrity::test_streamed_wav_exports_original_bytes_with_odd_metadata 0.005s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[truncated-stream] 0.005s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-audio-data] 0.005s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[no-format] 0.005s
PASS tests.test_audio_integrity::test_malformed_original_wav_does_not_get_published[chunk-claims-more-than-container] 0.005s
PASS tests.test_bind_matrix_precision::test_near_axis_bind_pose_and_skin_match_after_reopen_and_append 0.852s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[asset.blend] 0.018s
PASS tests.test_blend_publication::test_silent_short_copy_cannot_publish_blend_or_thumbnail[sheet.png] 0.004s
PASS tests.test_blend_publication::test_post_validation_source_change_is_rejected 0.003s
PASS tests.test_blend_publication::test_valid_pair_publishes_both_checksums 0.003s
PASS tests.test_blend_publication::test_preexisting_destination_is_not_destroyed_on_pair_conflict 0.003s
PASS tests.test_blend_publication::test_second_link_failure_rolls_back_first_candidate 0.003s
PASS tests.test_blend_publication::test_preview_created_during_copy_is_never_replaced 0.003s
PASS tests.test_blend_publication::test_publication_does_not_require_hardlinks_when_atomic_rename_is_supported 0.004s
PASS tests.test_blend_publication::test_atomic_rename_fallback_never_overwrites_a_destination 0.002s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_reopened_blender_capture_reads_evaluated_geometry_at_two_ticks 1.663s
PASS tests.test_blender_trail_capture.BlenderTrailCapture::test_uninstrumented_evaluated_mesh_leaves_no_capture 1.327s
PASS tests.test_category_overrides::test_no_file_and_empty_object_are_legal 0.001s
PASS tests.test_category_overrides::test_exact_supported_labels_and_stable_ids_are_preserved 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","aaaaaaaaaaaaaaaaaaaaaaaa":"Objects"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals","\\u0061aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-duplicate] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":-JSON] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[["Animals"]-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[null-object] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"AAAAAAAAAAAAAAAAAAAAAAAA":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaa*":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"folder/Chicken":"Animals"}-stable ID] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"animals"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Textures"}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":"Animals "}-category] 0.001s
PASS tests.test_category_overrides::test_rejected_files_name_the_file_and_problem[{"aaaaaaaaaaaaaaaaaaaaaaaa":["Animals"]}-category] 0.001s
PASS tests.test_category_overrides::test_invalid_utf8_is_rejected_with_filename 0.001s
PASS tests.test_category_overrides::test_even_whitespace_only_oversize_is_rejected 0.002s
PASS tests.test_category_overrides::test_missing_file_is_an_os_error_with_filename 0.001s
PASS tests.test_category_overrides::test_directory_is_rejected_as_not_a_regular_config_file 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChickenWhite-Animals] 0.001s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[01_AtlanticSalmon-LOD2-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[BirdBlue-Animals] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[VFXSmoke2-VFX] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[NPCGuard07-Characters] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ShedDoor-Objects] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[OakTree2-Nature] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Experimental_001-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[ChairChicken-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Sunfishery-Unsorted] 0.000s
PASS tests.test_category_rules::test_asset_names_use_whole_tokens[Cathedral-Unsorted] 0.000s
PASS tests.test_category_rules::test_closest_exact_directory_wins_over_name_and_outer_directory 0.000s
PASS tests.test_category_rules::test_path_basename_and_similar_segments_are_not_category_evidence 0.000s
PASS tests.test_category_rules::test_path_alias_conflict_is_order_independent_and_not_resolved_by_name 0.000s
PASS tests.test_category_rules::test_agreeing_path_aliases_win_over_name 0.000s
PASS tests.test_category_rules::test_explicit_override_wins_even_on_conflicting_paths 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Not a category] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[objects] 0.000s
PASS tests.test_category_rules::test_invalid_explicit_override_is_not_ignored[Textures] 0.000s
PASS tests.test_category_rules::test_compatibility_wrapper_returns_category_without_basis 0.000s
PASS tests.test_checkpoint_audit::test_manifest_reports_missing_changed_unexpected_paths 0.014s
PASS tests.test_checkpoint_audit::test_inventory_ignores_only_build_caches_and_rejects_symlink 0.002s
PASS tests.test_checkpoint_audit::test_verify_fails_on_forged_manifest_and_never_writes 0.004s
PASS tests.test_checkpoint_audit::test_verify_rejects_symlink_manifest 0.002s
PASS tests.test_checkpoint_audit::test_trusted_pin_rejects_self_consistent_replacement 0.002s
PASS tests.test_checkpoint_audit::test_record_does_not_write_manifest_with_unsupported_path 0.002s
PASS tests.test_cleanup_index::test_index_worker_request_and_enrichment_keep_existing_contract 0.017s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[index-required0-900] 0.001s
PASS tests.test_cleanup_interfaces::test_shared_cli_source_options_keep_types_and_defaults[run-required1-900] 0.001s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[False] 0.000s
PASS tests.test_cleanup_interfaces::test_gui_worker_publishes_progress_before_terminal_event[True] 0.000s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[17-H-H] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[20-I-I] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[74-H-f] 0.001s
PASS tests.test_cleanup_materials::test_scanline_offsets_and_channel_words[73-H-f] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[0-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-index-options0-source_index] 0.001s
PASS tests.test_cli_timeout::test_nonpositive_timeout_rejected_before_work[-1-run-options1-run] 0.001s
PASS tests.test_cli_timeout::test_index_positive_timeout_forwarded 0.001s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[hashes] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[file] 0.003s
PASS tests.test_compile_completion_edges::test_incomplete_success_record_retries_next_recipe[preview] 0.003s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-missing] 0.011s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[blend-hash] 0.013s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-missing] 0.023s
PASS tests.test_compile_completion_edges::test_invalid_candidate_pair_retries_qualified_recipe[preview-hash] 0.012s
PASS tests.test_creator_variants::test_fbxs_and_prefabs_use_exact_mesh_set_and_keep_distinct_slots 0.000s
PASS tests.test_creator_variants::test_owner_lookup_passes_public_index_and_retains_renderer_slots 1.746s
PASS tests.test_cull_default_policy::test_inherited_back_and_authored_back_share_the_rendered_visibility 0.000s
PASS tests.test_cull_default_policy::test_valid_override_wins_without_shader_default 0.000s
PASS tests.test_cull_default_policy::test_invalid_override_does_not_fall_back_to_supported_shader_default 0.000s
PASS tests.test_cull_default_policy::test_non_urp_material_ignores_urp_shader_evidence 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[False-2] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-None] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-3] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-nan] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-True] 0.000s
PASS tests.test_cull_default_policy::test_inconclusive_culling_evidence_is_held[True-2] 0.000s
PASS tests.test_decorative_shadow_preview::test_isolated_decorative_ao_leaf_becomes_explicit_partial_preview 0.241s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[False-standalone] 0.195s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-animated] 0.260s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-different-name] 0.149s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-mixed-materials] 0.128s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-shadow-only] 0.131s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-lod] 0.170s
PASS tests.test_decorative_shadow_preview::test_uncertain_or_incomplete_shadow_stays_held[True-has-child] 0.157s
PASS tests.test_decorative_shadow_preview::test_omission_is_published_as_preview_not_ready 8.176s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[False] 0.145s
PASS tests.test_door_action_edges::test_paired_packed_door_actions_bind_to_exact_hinge[True] 0.131s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[literal] 0.152s
PASS tests.test_door_action_edges::test_packed_hinge_path_cannot_bind_aliased_name_segments[empty] 0.200s
PASS tests.test_effect_reference_compare.ComparisonTests::test_capture_contract_rejects_incompatible_metadata 0.003s
PASS tests.test_effect_reference_compare.ComparisonTests::test_cli_exit_codes_and_untrusted_provenance_disclaimer 0.114s
PASS tests.test_effect_reference_compare.ComparisonTests::test_empty_candidate_is_mismatch_not_a_match 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_keyed_match_with_tolerance 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_particle_missing_ids_and_differences_in_geometry 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_empty_reference 0.000s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_incomplete_timing_or_geometry 0.002s
PASS tests.test_effect_reference_compare.ComparisonTests::test_rejects_sample_schedule_changes_even_when_samples_fit_new_step 0.001s
PASS tests.test_effect_reference_compare.ComparisonTests::test_trail_is_ordered_and_counts_points 0.001s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2021.3.34f1-None] 0.219s
PASS tests.test_effect_source_spaces::test_stretch_line_keeps_serialized_uv_scale[2023.2.0f1-scale1] 0.351s
PASS tests.test_effect_source_spaces::test_nonfinite_line_uv_scale_holds_with_source_evidence 0.100s
PASS tests.test_effect_source_spaces::test_modern_line_uv_scale_after_reopen 2.541s
PASS tests.test_effects::test_unity_effect_source_evidence 2.102s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-27.5-27.5] 0.498s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[True-inf-Infinity] 0.547s
PASS tests.test_effects::test_particle_shape_serialized_evidence_stays_held[False-27.5-None] 0.658s
PASS tests.test_effects::test_particle_mesh_renderer_serialized_evidence 0.340s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[True] 0.519s
PASS tests.test_effects::test_particle_mesh_name_selects_held_effect_owner[False] 0.232s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-images-v1] 5.733s
PASS tests.test_effects::test_effect_line_round_trip_and_hold_report[pack-all-v1] 5.131s
PASS tests.test_effects::test_disabled_line_renderer_preserves_viewport_state 7.749s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[0] 0.665s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[1] 0.670s
PASS tests.test_effects::test_line_shadow_mode_propagates_to_build_spec[2] 0.744s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-True] 0.266s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[3-ShadowsOnly-False] 0.731s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-True] 0.451s
PASS tests.test_effects::test_unsupported_line_shadow_mode_stays_held[7-unknown m_CastShadows=7-False] 0.304s
PASS tests.test_exact_root::test_asset_id_selects_only_one_root 1.911s
PASS tests.test_exact_root::test_unknown_root_is_never_a_broad_build 2.709s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[one-wide-UV0-1 components] 0.464s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[nonfinite-UV0-non-finite] 0.349s
PASS tests.test_extended_uv::test_unsupported_or_nonfinite_uv_has_precise_hold[packed-truncated-UV0, UV2, UV7-truncated payload] 0.270s
PASS tests.test_extended_uv::test_packed_channel_offsets_are_cumulative 0.283s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[extended-pack-images-v1] 2.955s
PASS tests.test_extended_uv::test_serialized_uv_zw_survive_pack_reopen_and_asset_only_append[packed-pack-all-v1] 1.958s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[0] 0.022s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[124] 0.024s
PASS tests.test_extraction_completion::test_only_completed_extraction_can_publish_file[-9] 0.022s
PASS tests.test_fbx_append_takes::test_rigged_fbx_preserves_both_importer_takes_after_collection_append 2.237s
PASS tests.test_fbx_append_takes::test_fbx_stashed_take_preserves_fractional_and_negative_frame_coordinates 0.693s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[None-0-empty_fbx] 0.007s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic unvalidated candidate-0-validation_required] 0.003s
PASS tests.test_fbx_recovery_status_edges::test_recovery_does_not_count_empty_output_as_fbx[synthetic partial candidate-124-worker_failed] 0.003s
PASS tests.test_fbx_reopen_audit_edges::test_fbx_reopen_audit_detects_muted_motion_curve 1.351s
PASS tests.test_fbx_timing::test_fbx_keeps_source_frames_and_nonzero_take_start 1.936s
PASS tests.test_fbx_timing_edges::test_native_append_rejected_retime_preserves_trimmed_clip 1.742s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-half] 14.056s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba-float] 7.343s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64] 7.347s
PASS tests.test_fidelity_audit::test_texture_precision_after_reopen[rgba64-streamed] 9.020s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-images-v1] 7.390s
PASS tests.test_fidelity_audit::test_rig_and_face_after_collection_append[pack-all-v1] 7.543s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[root owner] 0.293s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_unreadable_hierarchy_is_diagnostic_not_asset[child] 0.847s
PASS tests.test_filtered_discovery_diagnostics::test_filtered_wellformed_nonmatch_is_not_a_warning 0.297s
PASS tests.test_geometry_edges::test_loose_vertex_uv_survives_blend_reopen_and_asset_append 1.912s
PASS tests.test_gui_input_diagnostics::test_scene_only_index_shows_input_diagnostic_in_gui 0.001s
PASS tests.test_gui_open_edges::test_repeated_row_launch_shares_live_blender_but_distinct_asset_opens 0.006s
PASS tests.test_gui_open_edges::test_failed_launch_can_be_retried 0.001s
PASS tests.test_gui_open_edges::test_background_poll_reaps_exited_blender_windows_and_stops_when_empty 0.001s
PASS tests.test_gui_open_edges::test_missing_asset_does_not_launch_blender_or_block_future_open 0.001s
PASS tests.test_gui_result_batching::test_large_result_is_rendered_in_bounded_ui_ticks 0.001s
PASS tests.test_historic_color_archive::test_exact_full_ids_byte_hash_and_clear_limitations 0.022s
PASS tests.test_historic_color_archive::test_multiple_originals_can_point_to_one_asset 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts0] 0.003s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts1] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts2] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts3] 0.001s
PASS tests.test_historic_color_archive::test_malformed_or_unverified_selected_member_is_rejected[opts4] 0.001s
PASS tests.test_historic_color_archive::test_pin_and_exact_allowlist_required 0.010s
PASS tests.test_historic_color_archive::test_scope_never_reads_unrelated_members 0.001s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[True] 0.319s
PASS tests.test_hold_action_evidence::test_loop_pose_blend_remains_hold_with_source_binding_and_samples[False] 0.261s
PASS tests.test_hold_action_evidence::test_unsupported_loop_with_missing_source_binding_cannot_claim_samples 0.226s
PASS tests.test_hold_action_evidence::test_generic_root_local_transform_is_only_authored_source_evidence 0.129s
PASS tests.test_hold_action_evidence::test_motion_float_binding_is_not_treated_as_generic_root_evidence 0.155s
PASS tests.test_hold_action_evidence::test_shared_source_clip_retains_each_nested_animator_owner_separately 0.210s
PASS tests.test_hold_action_evidence::test_generic_root_flag_without_an_exact_root_euler_target_stays_unproved 0.148s
PASS tests.test_hold_action_evidence::test_unknown_visual_scalar_never_claims_root_clip_parity 0.198s
PASS tests.test_hold_publication::test_distinct_hold_entries_with_shared_id_prefix_keep_their_own_reports 0.001s
PASS tests.test_index_evidence_edges::test_index_routes_static_lod_as_preview_evidence 0.475s
PASS tests.test_index_evidence_edges::test_index_routes_material_and_animation_previews_without_reclassifying_holds 0.168s
PASS tests.test_index_evidence_edges::test_index_keeps_clean_source_pass_without_preview_diagnostic 0.142s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[direct] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[symlink] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_overwrite_selected_file[hardlink] 0.003s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[primary-database] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-output] 0.002s
PASS tests.test_input_integrity_audit::test_reject_nested_destinations_before_writing[companion-database] 0.002s
PASS tests.test_input_integrity_audit::test_selected_native_bundle_protects_discovered_sibling_dependency 0.022s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[primary] 0.002s
PASS tests.test_input_integrity_audit::test_history_cannot_hardlink_unrecognized_file_in_input_tree[companion] 0.002s
PASS tests.test_input_integrity_audit::test_game_folder_symlink_is_rejected_before_creating_database 0.002s
PASS tests.test_input_integrity_audit::test_single_selected_file_allows_separate_sibling_destinations 0.197s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary0-errors0-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary1-errors1-2] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary2-errors2-0] 0.006s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary3-errors3-0] 0.002s
PASS tests.test_input_integrity_audit::test_index_exit_status_keeps_structured_diagnostics[summary4-errors4-0] 0.006s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-True] 0.017s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-1-True-True-True-False] 0.015s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-True] 0.018s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-0-False-True-False-False] 0.037s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-True] 0.017s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[False-True-1-True-False-False-False] 0.017s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-True] 0.019s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-False-1-True-False-False-False] 0.035s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-True] 0.023s
PASS tests.test_light_edge_cases::test_serialized_light_gates_remain_distinct[True-True-2-None-True-None-False] 0.017s
PASS tests.test_light_evidence::test_root_discovery_keeps_source_light_without_certifying_playback 0.053s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[True] 0.195s
PASS tests.test_line_fidelity_edges::test_constant_weighted_line_width_is_supported[False] 0.326s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides0] 0.328s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides1] 0.342s
PASS tests.test_line_fidelity_edges::test_weighting_does_not_admit_unproven_line_width[overrides2] 0.163s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[index] 0.595s
PASS tests.test_lod::test_effect_lod_holds_but_preserves_source_links[export] 0.906s
PASS tests.test_lod::test_compiled_lod_source_provenance_and_hold 2.598s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-images-v1] 13.042s
PASS tests.test_lod::test_compiled_lod_preview_reopen_and_append[pack-all-v1] 12.449s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-images-v1] 7.014s
PASS tests.test_lod::test_synthetic_lod_worker_round_trip[pack-all-v1] 6.540s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-100] 0.131s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-200] 0.107s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-300] 0.113s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[index-400] 0.166s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-100] 0.223s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-200] 0.301s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-300] 0.112s
PASS tests.test_lod_native_edges::test_lod_preview_requires_an_actually_visible_source_mesh[export-400] 0.135s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[False] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_uses_already_resolved_hdr_color[True] 0.000s
PASS tests.test_material_fidelity_edges::test_urp_lit_emission_hdr_product_after_blender_reopen 0.873s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords0] 0.001s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[0-keywords1] 0.016s
PASS tests.test_material_identity_edges::test_urp_lit_specular_preview_does_not_apply_stale_metallic[1-keywords2] 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_metallic_preview_keeps_expected_metallic_inputs 0.000s
PASS tests.test_material_identity_edges::test_urp_lit_specular_fallback_survives_blender_reopen 0.957s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWar] 0.003s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[None-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWar] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations1-Custom/Standalone/WzCoreWarNoFog] 0.001s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWar] 0.000s
PASS tests.test_material_policy::test_wzcorewar_preview_rejects_unverified_property_schema[declarations2-Custom/Standalone/WzCoreWarNoFog] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[nan] 0.001s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_scalar_is_held_before_publication[-inf] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[color] 0.001s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[scale] 0.000s
PASS tests.test_material_policy::test_nonfinite_material_vectors_are_held_before_publication[offset] 0.001s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Texture-expected_tint0-expected_slots0] 0.000s
PASS tests.test_material_policy::test_builtin_unlit_uses_only_shader_declared_base_inputs[Unlit/Color-expected_tint1-expected_slots1] 0.000s
PASS tests.test_material_socket_edges::test_muted_base_tint_changes_render_and_fails_reopen_verification 0.859s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-False] 0.004s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[False-True] 0.003s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-False] 0.007s
PASS tests.test_media_publication::test_failed_file_copy_leaves_no_partial_media[True-True] 0.002s
PASS tests.test_media_publication::test_file_copy_publishes_verified_bytes_and_deduplicates 0.004s
PASS tests.test_media_publication::test_conflicting_media_keeps_first_verified_record_and_bytes 0.005s
PASS tests.test_media_publication::test_media_can_publish_without_hardlinks 0.007s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid16-None] 0.242s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[valid32-None] 0.213s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[short_triangle-not a multiple of 3] 0.273s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned-2-byte index offset] 0.298s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[unaligned32-4-byte index offset] 0.747s
PASS tests.test_mesh_index_ranges::test_serialized_submesh_index_ranges[past_end-exceed the 180-index buffer] 0.303s
PASS tests.test_morph_reopen_edges::test_native_morph_reopens_and_appends_with_live_relative_deformation 1.287s
PASS tests.test_native_animation_boundaries::test_dense_authored_start_and_next_sample_survive_append 4.482s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[0-True] 6.025s
PASS tests.test_native_animation_boundaries::test_legacy_loop_inherits_component_only_for_default_clip[1-False] 3.489s
PASS tests.test_native_animation_boundaries::test_legacy_unsupported_inherited_wrap_holds_before_build 0.110s
PASS tests.test_native_append_retime::test_native_collection_append_retimes_from_seconds 0.819s
PASS tests.test_native_asset_categories::test_native_category_path_name_override_and_spec_agree 1.303s
PASS tests.test_native_asset_categories::test_native_effect_name_and_manual_override_preserve_metadata 0.498s
PASS tests.test_native_asset_categories::test_native_authored_effect_path_wins_over_name 0.266s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-../b/paint.resS-b/paint.resS] 0.084s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-..\\b\\paint.resS-b/paint.resS] 0.080s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-./nested/paint.resS-a/nested/paint.resS] 0.092s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-nested/paint.resS-a/nested/paint.resS] 0.083s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[True-paint.resS-a/paint.resS] 0.082s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-../b/paint.resS-b/paint.resS] 0.140s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-..\\b\\paint.resS-b/paint.resS] 0.324s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-./nested/paint.resS-a/nested/paint.resS] 0.473s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-nested/paint.resS-a/nested/paint.resS] 0.408s
PASS tests.test_native_payload_integrity::test_stream_selects_authored_payload_and_reports_source_bytes[False-paint.resS-a/paint.resS] 0.165s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../missing/paint.resS-0-64] 0.086s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-../../paint.resS-0-64] 0.148s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-..\\missing\\paint.resS-0-64] 0.130s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-/a/paint.resS-0-64] 0.099s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-C:/a/paint.resS-0-64] 0.085s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-archive:/unknown/paint.resS-0-64] 0.108s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-1-64] 0.139s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[True-./paint.resS-0-0] 0.091s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../missing/paint.resS-0-64] 0.089s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-../../paint.resS-0-64] 0.088s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-..\\missing\\paint.resS-0-64] 0.079s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-/a/paint.resS-0-64] 0.092s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-C:/a/paint.resS-0-64] 0.185s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-archive:/unknown/paint.resS-0-64] 0.287s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-1-64] 0.315s
PASS tests.test_native_payload_integrity::test_explicit_stream_never_falls_back_or_reads_past_end[False-./paint.resS-0-0] 0.506s
PASS tests.test_native_payload_integrity::test_nonlocal_bare_stream_is_ambiguous 0.161s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-True] 0.012s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[CAB-0c9f696b740b4429b91b24e2568e73fc-False] 0.007s
PASS tests.test_native_payload_integrity::test_archive_alias_only_resolves_inside_owning_chain[wrong-CAB-True] 0.006s
PASS tests.test_native_payload_integrity::test_texture_index_checks_bounds_without_reading_the_range 0.005s
PASS tests.test_native_payload_integrity::test_mesh_and_audio_use_exact_relative_payloads 0.175s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-False] 0.082s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[False-True] 0.077s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-False] 0.080s
PASS tests.test_native_payload_integrity::test_duplicate_texture_slot_preserves_both_pointer_identities[True-True] 0.080s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Floats-_Glossiness-0.5] 0.076s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Colors-_Color-value1] 0.080s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Mode-1] 0.078s
PASS tests.test_native_payload_integrity::test_repeated_or_conflicting_typed_keys_hold_before_shader_planning[m_Ints-_Metallic-1] 0.077s
PASS tests.test_native_payload_integrity::test_normalized_property_names_cannot_silently_repeat 0.000s
PASS tests.test_native_payload_integrity::test_single_null_texture_and_consistent_mixed_scalar_are_valid 0.079s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-False] 0.076s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides0-63-True] 0.077s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-False] 0.193s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides1-80-True] 0.077s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-False] 0.075s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides2-mip count-True] 0.090s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-False] 0.089s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides3-2D-True] 0.075s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-False] 0.077s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides4-2D-True] 0.160s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-False] 0.408s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides5-stripped-True] 0.418s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-False] 0.142s
PASS tests.test_native_payload_integrity::test_unverified_rgba32_layout_is_never_silently_decoded[overrides6-unswizzled-True] 0.111s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-4] 0.078s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[False-1] 0.079s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-4] 0.080s
PASS tests.test_native_payload_integrity::test_empty_records_have_actionable_holds_before_unitypy_lookup[True-1] 0.077s
PASS tests.test_native_payload_integrity::test_valid_block_compressed_texture_uses_its_own_decoder 0.202s
PASS tests.test_native_payload_integrity::test_r16_roundtrip_payload_keeps_adjacent_unorm_values 0.082s
PASS tests.test_next_action_bindings::test_distinct_dense_frames_that_collapse_to_same_time_are_held 0.000s
PASS tests.test_next_action_bindings::test_dense_position_keeps_sample_major_bindings_at_nonzero_clip_origin 0.000s
PASS tests.test_next_action_fidelity::test_duplicate_streamed_initial_channel_is_not_resolved_last_writer_wins 0.000s
PASS tests.test_next_action_fidelity::test_disjoint_streamed_initial_records_preserve_pose_until_first_authored_key 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_accepts_tiny_step_and_small_numeric_noise 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_adjacent_tick_even_if_times_still_increase 0.000s
PASS tests.test_next_effect_capture_validation.CaptureTimingTests::test_rejects_falsely_matching_geometry_at_different_ticks 0.000s
PASS tests.test_normal_precision::test_recover_normal_encoding_without_relaxing_comparison 0.861s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[launch] 0.422s
PASS tests.test_operational_outcomes::test_optional_recovery_failure_does_not_discard_media_or_completed_recovery_logs[copy] 0.427s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Signal Tone-FILE] 0.279s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 7-Survey Beacon-HOLD] 0.198s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Signal Tone-FILE] 0.182s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[exit 0-Survey Beacon-HOLD] 0.126s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Signal Tone-FILE] 0.179s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377'-Survey Beacon-HOLD] 0.139s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Signal Tone-FILE] 0.194s
PASS tests.test_operational_outcomes::test_broken_blender_probe_blocks_builds_but_keeps_core_index[printf '\\377' >&2-Survey Beacon-HOLD] 0.156s
PASS tests.test_operational_outcomes::test_recovery_reports_streamed_scene_exclusion_without_touching_ordinary_outputs 0.129s
PASS tests.test_operational_outcomes::test_gui_shows_recovery_as_a_separate_clickable_diagnostic 0.000s
PASS tests.test_operational_outcomes::test_recovery_sidecar_failure_keeps_core_output_and_links_to_index 0.297s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[miniature] 3.350s
PASS tests.test_overlay_camera_edges::test_camera_respects_source_asset_scale[large] 2.997s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[True] 0.017s
PASS tests.test_package_asset_categories::test_package_and_companion_use_authored_folder_before_model_name[False] 0.015s
PASS tests.test_package_asset_categories::test_package_override_preserves_stable_identity_and_existing_alias 0.023s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[True] 0.012s
PASS tests.test_package_fbx_intake::test_embedded_and_distinct_external_fbx_both_survive[False] 0.014s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-True] 0.011s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[True-False] 0.010s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-True] 0.009s
PASS tests.test_package_fbx_intake::test_cross_source_same_name_dedupes_only_for_exact_bytes[False-False] 0.010s
PASS tests.test_package_fbx_intake::test_package_with_unrelated_external_fbx_publishes_both_models 7.636s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[True] 0.014s
PASS tests.test_package_fbx_intake::test_missing_embedded_payload_does_not_hide_same_named_companion[False] 0.013s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-True] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC-Universal Render Pipeline/Lit-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[2100000-cccccccccccccccccccccccccccccccc-cccccccccccccccccccccccccccccccc-FileID 2100000-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-True] 0.006s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-33333333333333333333333333333333-Shader metadata GUID disagrees-False] 0.005s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[4800000-cccccccccccccccccccccccccccccccc-None-has no readable asset.meta payload-False] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-True] 0.004s
PASS tests.test_package_identity_edges::test_editor_shader_mapping_requires_exact_source_identity[46-0000000000000000f000000000000000-None-Standard-False] 0.005s
PASS tests.test_package_limits::test_package_binary_member_limit 0.001s
PASS tests.test_package_limits::test_package_total_limit_counts_unselected_payloads 0.001s
PASS tests.test_package_limits::test_package_text_read_budget 0.001s
PASS tests.test_package_limits::test_package_accepts_inclusive_limits_and_keeps_bytes 0.001s
PASS tests.test_package_limits::test_package_rechecks_payload_limit_before_copy 0.002s
PASS tests.test_package_limits::test_package_limits_number_of_empty_entries 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_limits_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[2] 0.001s
PASS tests.test_package_limits::test_package_accepts_ordinary_long_name_metadata[1] 0.001s
PASS tests.test_package_limits::test_package_limits_total_tar_metadata 0.001s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-False] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[False-True] 0.010s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-False] 0.009s
PASS tests.test_package_path_edges::test_case_renamed_exact_companion_with_shared_material_list[True-True] 0.010s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Lit Panel-expected_materials0-expected_images0] 0.022s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[PanelSurface.mat-expected_materials1-expected_images1] 0.022s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Glow.png-expected_materials2-expected_images2] 0.019s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Casing-expected_materials3-expected_images3] 0.019s
PASS tests.test_package_selection::test_filtered_package_stages_only_required_payloads[Absent-expected_materials4-expected_images4] 0.016s
PASS tests.test_package_selection::test_selected_path_preserves_duplicate_material_and_error 0.014s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-False] 1.007s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[False-True] 0.686s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-False] 1.211s
PASS tests.test_package_selection::test_model_filter_keeps_exact_fbx_and_material_list_candidates[True-True] 0.887s
PASS tests.test_package_selection::test_filtered_model_does_not_suppress_cross_source_collision 0.013s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[gone] 0.007s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[duplicate] 0.006s
PASS tests.test_package_selection::test_filtered_pass_checks_all_members[same-size-path] 0.006s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-images-v1] 4.432s
PASS tests.test_packed_animation::test_packed_clip_and_in_between_shapes_play_after_reopen[pack-all-v1] 4.861s
PASS tests.test_packed_animation::test_blend_shape_shading_deltas_use_preview_status 4.488s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-images-v1] 4.467s
PASS tests.test_packed_animation::test_streamed_polynomial_snap_survives_blender_reload[pack-all-v1] 6.044s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-images-v1] 6.648s
PASS tests.test_packed_animation::test_morph_only_renderer_playback[pack-all-v1] 6.723s
PASS tests.test_packed_animation::test_morph_only_unresolved_bone_hash_is_hold 4.149s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[False] 0.196s
PASS tests.test_packed_clip_isolation::test_fully_unbound_take_is_reported_and_verified_peer_is_retained[True] 0.141s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[partial] 0.140s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[no-good] 0.151s
PASS tests.test_packed_clip_isolation::test_unverified_or_no_surviving_take_stays_hold[bad-attribute] 0.120s
PASS tests.test_packed_clip_isolation::test_class95_binding_has_exact_runtime_validation_diagnostic 0.131s
PASS tests.test_packed_clip_isolation::test_partial_preview_publishes_verified_playback_only 5.353s
PASS tests.test_pipeline::test_unity_round_trip[pack-images-v1] 8.723s
PASS tests.test_pipeline::test_unity_round_trip[pack-all-v1] 10.524s
PASS tests.test_pipeline::test_unknown_and_selected_file 0.219s
PASS tests.test_pipeline::test_qualified_methods_reuse_training 0.029s
PASS tests.test_pipeline::test_input_permission_and_output_location 0.022s
PASS tests.test_pipeline::test_source_index_preserves_clip_links_without_exports 1.585s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Beacon Body-Survey Beacon-Beacon Body-Mesh] 1.670s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Lift Signal-Calibration Beacon-Lift Signal-AnimationClip] 1.711s
PASS tests.test_pipeline::test_filter_discovers_source_owners[Slider-Calibration Beacon-None-None] 1.578s
PASS tests.test_pipeline::test_native_renderer_and_filter_ownership 6.402s
PASS tests.test_pipeline::test_native_preview_counts_as_cli_success 6.104s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-images-v1] 8.474s
PASS tests.test_pipeline::test_legacy_clamp_forever_holds_evaluated_last_pose[pack-all-v1] 7.125s
PASS tests.test_pipeline::test_corrupt_history_keeps_original_and_allows_conversion 6.946s
PASS tests.test_pipeline::test_isolation_startup_error_is_not_an_asset_hold 0.239s
PASS tests.test_pipeline::test_interrupted_blender_worker_resumes_unstarted_assets 0.003s
PASS tests.test_pipeline::test_category_matches_mongolian_source_labels 0.000s
PASS tests.test_pipeline::test_installed_cli_defaults_use_xdg_paths 0.062s
PASS tests.test_pipeline::test_custom_material_preview_has_explicit_status 11.991s
PASS tests.test_pipeline::test_compiled_unity_packed_metallic_preview 8.920s
PASS tests.test_pipeline::test_wzcorewar_preview_preserves_declared_tint_and_emission_after_append 9.343s
PASS tests.test_pipeline::test_compiled_cutout_uses_texture_alpha_times_tint_after_reload 9.429s
PASS tests.test_pipeline::test_preview_uses_enabled_mesh_bounds_and_preserves_source_pivot 7.473s
PASS tests.test_pipeline::test_compiled_rgba_half_keeps_extended_range_in_packed_texture 7.033s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-images-v1] 6.394s
PASS tests.test_pipeline::test_unmapped_material_textures_are_packed_without_guessing_shader[pack-all-v1] 7.634s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-images-v1] 7.277s
PASS tests.test_pipeline::test_legacy_quaternion_rotation_after_append[pack-all-v1] 6.731s
PASS tests.test_pipeline::test_legacy_quaternion_sign_jump_is_hold 1.482s
PASS tests.test_preview_state_edges::test_initially_inactive_preview_keeps_source_state 2.795s
PASS tests.test_publication_requirements::test_valid_hashes_do_not_mask_partial_worker_checks 0.002s
PASS tests.test_publication_requirements::test_feature_specific_checks_include_layer_mappings_and_fbx_owners 0.000s
PASS tests.test_recovery_reporting::test_missing_recovery_cli_reports_fix_and_does_not_start_worker 0.002s
PASS tests.test_recovery_reporting::test_successful_recovery_without_fbx_is_not_validation_pending 0.003s
PASS tests.test_recovery_reporting::test_recovered_candidates_remain_hold 0.003s
PASS tests.test_recovery_reporting::test_failed_recovery_mode_retains_exit_and_log 0.002s
PASS tests.test_reference_issue_evidence::test_unresolved_texture_gets_structured_evidence_in_index_and_hold_report 0.115s
PASS tests.test_reference_issue_evidence::test_ambiguity_reports_sorted_qualified_candidates_and_caps_list 0.000s
PASS tests.test_reference_issue_evidence::test_relative_resolution_keeps_exact_preference_and_separates_failure_types 0.000s
PASS tests.test_reference_issue_evidence::test_reference_audit_keeps_unique_records_only_and_bounds_per_asset 0.001s
PASS tests.test_reference_issue_evidence::test_candidate_identity_with_overlarge_chain_is_bounded_and_json_safe 0.000s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[4-Survey Beacon] 0.109s
PASS tests.test_renderer_visibility::test_compiled_shadows_only_is_not_an_ordinary_camera_visible_renderer[12-Calibration Beacon] 0.109s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-images-v1] 6.404s
PASS tests.test_renderer_visibility::test_disabled_skinned_renderer_visibility_reopen_and_collection_append[pack-all-v1] 6.508s
PASS tests.test_retime_ownership_edges::test_retime_same_fps_still_requires_local_exclusive_scene_ownership 0.566s
PASS tests.test_retime_ownership_edges::test_nested_tagged_collections_do_not_retime_each_others_strips 0.874s
PASS tests.test_retime_ownership_edges::test_independent_collections_track_their_own_rates_across_repeated_retimes 0.516s
PASS tests.test_rgb48_edges::test_rgb48_texture_preserves_distinct_channels_and_lsb_in_exr 0.004s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07-0-needs 30 bytes] 0.003s
PASS tests.test_rgb48_edges::test_rgb48_texture_rejects_unverified_payload[\xff\xff\x00\x80\x00\x00\x01\x00\x01\x80\xe8\x03d\x00\xe8\xfd\x14\x00`\xea\xf4\x010u\xb8\x0b\xd0\x07\xe8\x03-1-requires a linear] 0.003s
PASS tests.test_rgb48_edges::test_rgb48_packed_image_pixels_survive_blender_reopen 1.035s
PASS tests.test_rgba64_decode::test_rgba64_preserves_every_u16_value_and_little_endian_channel_order 0.019s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[-0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[--1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-True] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00-1.0] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[\x00\x00\x00\x00\x00\x00\x00\x00\x00-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[source6-1] 0.000s
PASS tests.test_rgba64_decode::test_rgba64_rejects_malformed_rows[not bytes-1] 0.000s
PASS tests.test_rig_edges_0700::test_native_skin_reopens_appends_and_rejects_disabled_deformation 0.868s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_absent_or_competing_storage_is_not_guessed 0.001s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_exact_scalar_index_encoding 0.000s
PASS tests.test_rigid_skin_encoding.RigidSkinEncodingTests::test_explicit_weights_are_preserved 0.000s
PASS tests.test_scene_mixed_scope::test_marked_scene_with_unclassified_ordinary_sibling_is_not_labeled_scene_only 0.410s
PASS tests.test_scene_mixed_scope::test_conflicting_explicit_flags_quarantine_scene_members 0.005s
PASS tests.test_setup::test_setup_rejects_altered_dotnet_installer 0.032s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[4-Survey Beacon] 0.111s
PASS tests.test_shadow_cast_edges::test_compiled_shadow_off_is_preserved_in_spec[12-Calibration Beacon] 0.110s
PASS tests.test_shadow_cast_edges::test_shadow_off_through_isolated_pipeline 5.869s
PASS tests.test_shadow_cast_edges::test_shadow_off_after_reopen_and_append 39.551s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[run] 0.003s
PASS tests.test_sort_cli::test_bad_overrides_fail_before_worker_or_output[index] 0.002s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[run] 0.014s
PASS tests.test_sort_cli::test_cli_stages_validated_mapping_not_config_path[index] 0.003s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping0] 0.001s
PASS tests.test_sort_cli::test_extract_worker_forwards_map_to_both_adapters_only_if_nonempty[mapping1] 0.001s
PASS tests.test_sort_cli::test_run_rejects_experience_db_at_override_file 0.002s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../b/dep.assets-b/dep.assets] 0.101s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[./nested/dep.assets-a/nested/dep.assets] 0.100s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[..\\b\\dep.assets-b/dep.assets] 0.097s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../missing/dep.assets-None] 0.098s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[../../dep.assets-None] 0.142s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[dep.assets-a/dep.assets] 0.093s
PASS tests.test_source_graph_relative_paths::test_loose_external_mesh_identity[archive:/logical/dep.assets-a/dep.assets] 0.094s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[output] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[db] 0.002s
PASS tests.test_source_output_separation::test_companion_sourcefiles_remain_read_only[ancestor] 0.002s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[selected] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[hardlink] 0.001s
PASS tests.test_source_output_separation::test_file_input_cannot_be_initialized_as_experience_db[sibling_resource] 0.001s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[True] 0.002s
PASS tests.test_source_output_separation::test_directory_input_rejects_database_alias_of_classified_resource[False] 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_contradictory_renderer_rejected_even_with_valid_digest 0.002s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_duplicate_current_identity_rejected 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_explicit_coverage_accepts_a_different_source_scope 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_partial_mesh_coverage_rejected_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_pinned_fixture_and_exact_queue 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_raw_scene_filter_conflicts_even_with_valid_digest 0.001s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_reject_wrong_digest 0.000s
PASS tests.test_source_use_queue.SourceUseQueueTests::test_stale_reason_rejected 0.001s
PASS tests.test_sprite_atlas::test_atlas_export_has_exact_color_alpha_and_source_ids 0.002s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[duplicate-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[missing-exactly once] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tags-only-tags alone] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[invalid-atlas-incompatible reference] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[wrong-member-incompatible reference] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[tight-packing] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[rotate-packing] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[out-of-bounds-beyond] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[variant-variant] 0.001s
PASS tests.test_sprite_atlas::test_unsupported_atlas_export_fails_before_publishing[trim-offset] 0.001s
PASS tests.test_sprite_atlas::test_atlas_keeps_embedded_alpha_without_split_texture 0.003s
PASS tests.test_sprite_atlas::test_atlas_rejects_wrong_sized_split_alpha 0.002s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1-FILE] 0.014s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[2-HOLD] 0.009s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[-1-HOLD] 0.009s
PASS tests.test_sprite_edge_cases::test_direct_packed_sprite_cannot_publish_a_padded_or_rounded_crop[1.25-HOLD] 0.009s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[False] 0.110s
PASS tests.test_streamed_scene_diagnostics::test_marked_scene_does_not_form_a_phantom_asset[True] 0.264s
PASS tests.test_streamed_scene_diagnostics::test_scene_filename_does_not_hide_native_errors 0.004s
PASS tests.test_streamed_scene_diagnostics::test_scene_only_diagnostic_is_published_without_fake_hold_or_recovery 0.015s
PASS tests.test_texture_precision::test_float_exr_stores_first_mip_top_down_and_keeps_original_channel_words 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides0-needs 80 bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides1-reports 65 payload bytes] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides2-requires a linear] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_precision_rejects_unverified_metadata[overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_nonfinite_float_never_replaces_existing_output 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[nan] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[inf] 0.001s
PASS tests.test_texture_precision::test_nonfinite_half_never_replaces_existing_output[-inf] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides0-needs 40 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides1-reports 31 payload bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides2-needs 32 bytes] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides3-no stripped mips] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides4-unswizzled] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides5-Invalid mip count] 0.001s
PASS tests.test_texture_precision::test_half_rejects_unverified_metadata[\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00-overrides6-requires a declared mip count] 0.001s
PASS tests.test_texture_precision::test_half_exr_keeps_base_mip_channel_words_from_valid_chain 0.001s
PASS tests.test_thumbnail_framing::test_thumbnail_fits_both_orientations 2.857s
PASS tests.test_toolchain_identity::test_decoder_dependency_changes_invalidate_qualification 0.002s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error0] 0.004s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_skips_known_read_errors[error1] 0.002s
PASS tests.test_unity_discovery_errors::test_dependency_discovery_surfaces_unexpected_errors 0.002s
PASS tests.test_unity_discovery_errors::test_name_discovery_surfaces_unexpected_errors 0.002s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-False] 0.103s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-False-True] 0.095s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-False] 0.095s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-single-True-True] 0.094s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-False] 0.092s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-False-True] 0.095s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-False] 0.098s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[point-two-True-True] 0.087s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-False] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-False-True] 0.099s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-False] 0.121s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-single-True-True] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-False] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-False-True] 0.080s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-False] 0.206s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[bilinear-two-True-True] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-False] 0.085s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-False-True] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-False] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-single-mip-True-True] 0.082s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-False] 0.084s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-False-True] 0.146s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-False] 0.155s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[trilinear-two-mips-True-True] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-False] 0.089s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-False-True] 0.088s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-False] 0.086s
PASS tests.test_unity_edge_cases::test_native_material_texture_filter[unknown-True-True] 0.117s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[7] 0.109s
PASS tests.test_unityfs_intake::test_existing_beacon_fixture_admitted[9] 0.254s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[False] 0.015s
PASS tests.test_unityfs_intake::test_metadata_cannot_overlap_header_or_eof[True] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[8] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[13] 0.014s
PASS tests.test_unityfs_intake::test_truncated_header[34] 0.021s
PASS tests.test_unityfs_intake::test_declared_size_exceeds_available_bytes 0.014s
PASS tests.test_unityfs_intake::test_other_bundle_signatures_delegated 0.001s
PASS tests.test_unityfs_intake::test_front_metadata_admitted 0.001s
PASS tests.test_unityfs_intake::test_worker_preflights_truncated_bundle_without_invoking_unitypy 0.114s
PASS tests.test_unityfs_intake::test_recovery_does_not_retry_rejected_bundle_with_another_parser 0.030s
PASS tests.test_unityfs_intake::test_recovery_waits_when_worker_produced_no_intake_verdict 0.027s
PASS tests.test_unityfs_intake::test_mixed_worker_preserves_good_inputs_and_rejection_evidence 0.135s
PASS tests.test_unityfs_intake::test_admitted_bundle_keeps_normal_recovery_route 0.120s
PASS tests.test_unitypackage::test_editor_package_to_blender[embedded] 6.395s
PASS tests.test_unitypackage::test_editor_package_to_blender[external] 6.280s
PASS tests.test_unitypackage::test_editor_package_to_blender[fbx-names] 6.192s
PASS tests.test_unitypackage::test_package_missing_texture_and_conflicting_slot_order 1.200s
PASS tests.test_unitypackage::test_mixed_directory_runs_both_adapters 7.961s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-ScannerSurface-PREVIEW] 5.509s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Dark)-UnmatchedSurface-HOLD] 2.504s
PASS tests.test_unitypackage::test_material_list_requires_evidence_for_parentheses_and_meshes[Brick (Unexpected)-ScannerSurface-HOLD] 2.316s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[oversized] 1.128s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[missing] 0.995s
PASS tests.test_unitypackage::test_unverified_texture_import_metadata_is_explicit_hold[file-id] 0.743s
PASS tests.test_unitypackage::test_editor_package_keeps_original_texture_bytes 4.963s
PASS tests.test_unitypackage::test_package_rejects_duplicate_guid_member 0.003s
PASS tests.test_unitypackage::test_custom_material_ambiguous_base_texture_holds 0.000s
PASS tests.test_unitypackage::test_material_list_cannot_guess_between_same_named_fbx_files 0.859s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Standard-_METALLICGLOSSMAP-False] 4.907s
PASS tests.test_unitypackage::test_editor_pbr_maps_from_verified_shader_inputs[Universal Render Pipeline/Lit-_METALLICSPECGLOSSMAP-True] 5.636s
PASS tests.test_unitypackage::test_material_yaml_preserves_identifiers_and_rejects_duplicate_properties 0.001s
PASS tests.test_unitypackage::test_standard_scalar_ignores_obsolete_urp_smoothness_value 0.000s
PASS tests.test_unitypackage::test_urp_does_not_sample_obsolete_main_texture 0.000s
PASS tests.test_unitypackage::test_package_overflowing_material_scalar_does_not_poison_material_library 0.008s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[-1] 0.000s
PASS tests.test_unverified_effect_material::test_unmapped_water_like_shader_is_only_an_image_fallback[3000] 0.000s
PASS tests.test_unverified_effect_material::test_opaque_fallback_disclaimer_survives_blender_reopen 0.479s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[1-Front] 0.001s
PASS tests.test_urp_cull_edges::test_urp_directional_cull_requires_explicit_preview[2-Back] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[False-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats0-ints0] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats1-ints1] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats2-ints2] 0.000s
PASS tests.test_urp_cull_edges::test_unverified_cull_values_are_held[True-floats3-ints3] 0.000s
PASS tests.test_urp_cull_edges::test_off_unset_and_standard_do_not_gain_directional_preview 0.000s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[0-False-BUILD] 0.121s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-False-HOLD] 0.111s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-False-HOLD] 0.117s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[1-True-BUILD] 0.115s
PASS tests.test_urp_cull_edges::test_authored_native_unity_cull_extract_policy[2-True-BUILD] 0.116s
PASS tests.test_urp_cull_edges::test_reopened_materials_render_only_the_source_facing_sides 29.872s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[material-back] 0.354s
PASS tests.test_urp_cull_inherited::test_serialized_back_holds_in_strict_mode[inherited-back] 0.357s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[override] 0.132s
PASS tests.test_urp_cull_inherited::test_effective_off_builds_without_preview[inherited] 0.294s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-False] 0.110s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[missing-True] 0.107s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-False] 0.110s
PASS tests.test_urp_cull_inherited::test_bound_but_unverified_shader_default_holds[unsupported-True] 0.109s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[wrong-forward-binding] 0.141s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-gbuffer] 0.109s
PASS tests.test_urp_cull_inherited::test_unverified_shader_pass_binding_holds[conflicting-untagged-pass] 0.110s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-fixed-back] 0.109s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[False-different-property] 0.161s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-fixed-back] 0.103s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_when_serialized_color_pass_disproves_it[True-different-property] 0.103s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_for_fixed_back_in_pass_with_disagreeing_color_tags 0.623s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[gbuffer] 0.154s
PASS tests.test_urp_cull_inherited::test_explicit_off_holds_if_only_one_color_pass_conflicts[untagged] 0.108s
PASS tests.test_urp_cull_inherited::test_explicit_off_does_not_need_shader_default_or_matching_shadow_pass 0.108s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-explicit] 0.110s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[False-inherited] 0.147s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-explicit] 0.109s
PASS tests.test_urp_cull_inherited::test_urp_unlit_back_authoring_remains_unlit_in_preview[True-inherited] 0.109s
PASS tests.test_urp_cull_inherited::test_urp_unlit_effective_off_still_builds_strict 0.107s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[lit] 28.311s
PASS tests.test_urp_cull_inherited::test_serialized_inherited_and_explicit_back_render_identically[unlit] 26.170s
PASS tests.test_uv_reopen_audit_edges::test_loose_vertex_normal_and_tangent_roundtrip 1.471s
PASS tests.test_verified_reuse::test_index_cache_is_invalidated_by_source_changes 2.593s
PASS tests.test_verified_reuse::test_verified_reuse_checks_pair_hashes_and_source 17.236s
PASS tests.test_visual_frontier_existing::test_exact_visible_same_root_find_validated_bytes 0.002s
PASS tests.test_visual_frontier_existing::test_wrong_source_texture_or_hash_cannot_suppress 0.002s
PASS tests.test_visual_frontier_existing::test_reject_nonlocal_artifact_paths_or_links 0.002s
PASS tests.test_visual_frontier_existing::test_unpinned_frontier_rejected 0.001s
PASS tests.test_visual_frontier_existing::test_explicit_scope_excludes_other_roots 0.002s
PASS tests.test_visual_hold_frontier::test_disjoint_root_does_not_create_ordinary_candidate 0.000s
PASS tests.test_visual_hold_frontier::test_intersection_matches_only_single_root_per_lane 0.000s
PASS tests.test_visual_hold_frontier::test_donor_duplicates_require_review_and_do_not_hide_other_root 0.000s
PASS tests.test_visual_hold_frontier::test_inactive_scene_hits_and_unchanged_reviews_are_not_prioritized 0.000s
PASS tests.test_visual_hold_frontier::test_no_cross_mesh_renderer_reuse_and_source_digest 0.000s
PASS tests.test_visual_hold_overlay::test_overlay_preserves_all_source_and_status_fields 0.000s
PASS tests.test_visual_hold_overlay::test_changed_reason_resurfaces 0.000s
PASS tests.test_visual_hold_overlay::test_missing_mark_resurfaces_and_impostors_fail 0.000s
PASS tests.test_visual_hold_queue::test_ordinary_donor_is_not_original_link_or_promotion 0.001s
PASS tests.test_visual_hold_queue::test_original_route_separate_and_existing_color_excluded 0.000s
PASS tests.test_visual_hold_queue::test_conflicting_authored_slots_not_selectable 0.000s
PASS tests.test_visual_hold_queue::test_duplicate_manifest_and_wrong_digest_rejected 0.000s
PASS tests.test_visual_hold_queue::test_nonscene_real_texture_with_exact_ownership_and_incomplete_rows 0.001s
PASS tests.test_visual_hold_queue::test_unresolved_and_non_contiguous_materials_do_not_prove_links 0.000s
PASS tests.test_visual_hold_queue::test_scene_witness_scope_and_archive_lineage_are_separate 0.001s
PASS tests.test_visual_hold_queue::test_reviewed_hold_is_deprioritized_without_dropping_counts 0.001s
PASS tests.test_visual_hold_queue::test_changed_ledger_reason_reopens_scope_and_stale_pins_reject 0.001s
PASS tests.test_visual_hold_queue::test_review_source_pin_and_duplicate_rows_fail_closed 0.000s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWar] 0.112s
PASS tests.test_wz_emission_color::test_wz_base_and_emission_preserve_shared_rgba_srgb_without_sampling_alpha[Custom/Standalone/WzCoreWarNoFog] 0.109s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_EmissionMap-packed] 0.000s
PASS tests.test_wz_emission_color::test_standard_emission_uses_independent_rgb_only_for_its_authored_slot[_Emission_Texture-color] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_uses_declared_albedo_and_retains_unmapped_layer 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[None-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations1-True] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_preview_holds_unverified_typed_slots_or_missing_tint[declarations2-False] 0.000s
PASS tests.test_wz_terrain_material::test_terrain_does_not_promote_strict_or_opt_in_unverified_sibling 0.000s
PASS tests.test_wz_terrain_material::test_compiled_terrain_serialized_shader_controls_preview 0.199s
PASS tests.test_wz_terrain_material::test_terrain_preview_rgb_survives_packing_reopen_and_an_alpha_zero_texel 0.560s
PASS tests.test_wz_terrain_material::test_reviewed_terrain_pass_maps_independent_uv2_red_layer 0.006s
```
