# Game Direct API Engine — Rust-first Finish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Deliver actual original assets (not only an index), an evidence-backed direct acquisition/runtime path, and verified Blender-ready output for the supported Walking Zombie 2 snapshot.

**Architecture:** Native Rust parses Unity containers and serialized fields, resolves exact identities, extracts and converts assets, and manages acquisition, cache, jobs and QA. Blender is an explicitly invoked external application with a small bpy import/save/reopen adapter; GameToBlend is a pinned comparison/reference or explicitly selected compatibility backend, never a silent fallback. Network and runtime lanes are opt-in and separately gated from offline extraction.

**Tech Stack:** Rust 1.100.0 observed, Cargo locked, SQLite/rusqlite, existing LZ4/LZMA readers, SHA-256, approved/pinned Rust libraries, Blender 5.3.0, pinned vgmstream, OpenWeb Gemini + ChatGPT.

**Spec:** docs/superpowers/specs/2026-12-15-game-direct-api-design.md; docs/superpowers/plans/2026-12-15-rust-first-amendment.md. This plan supersedes their execution ordering and narrows completion to the supported snapshot, preserving the fidelity and authorization constraints.

**Current baseline (observed 2026-12-15):** feature/rust-production HEAD ffa04ce6abbeeb686533629a4a06e05ca0e70ab4. Dirty worktree contains uncommitted Wave 2 modules for names, MonoScript, externals, AssetBundle container, raw bytes, PPtr, audio recovery and WAV verification. Fresh cargo test --workspace --offline --locked passed 131 tests, zero failures; this is NOT a committed or independently reviewed release. Do not overwrite those changes or repeat their implementation. Prior committed Wave 1: 8 crates, 64 tests, 72/72 containers (65 bundles + 7 standalone), 120 serialized files, 1,401,255 object records, per-container count parity, 37.323 s scan on 4 workers. Prior UnityPy-derived catalog 345,862 selected keys; 465 WEM and 465 WAV verified against previous outputs, not yet proof of native extraction from original game. GameToBlend pinned comparison SHA 2b82ac7614524aff9710fc32123808a4bab1edb5. Source /mnt/work/Brand/3D/Source/Source; baseline 319 file hashes. Available disk observed 24 GiB; reassess before batch output.

## Global Constraints
- Rust first; no hidden Python/UnityPy fallback. Python may be used for parity QA or Blender's required explicit bpy boundary. Existing converter/decoder executable boundaries are visible in every run manifest.
- Original source read-only; no game modification, access-control bypass, DRM/anti-cheat bypass, credential collection or gameplay/purchase requests. Only authorized data and permitted runtime instrumentation; no guessed or brute-forced endpoints.
- Exact source identity = (game_id, build_id, source_sha256, serialized_file, signed path_id). Keep original names, nullable where missing. No name-based dependency guesses, invented geometry, colors, motion or audio links.
- One asset = one .blend; original mesh/material/texture/rig/action where applicable; packed textures; reopened verification. READY / PREVIEW / HOLD / FAILED are separate; do not promote incomplete assets or claim remote completeness from local data.
- All output stays under new project output/; source, previous GameToBlend work, existing production library and main branch unchanged. No push, external publication, or unapproved production promotion.
- No full live-game E2E in current scope. Focused native tests, real-source integration, controlled permitted runtime fixtures, isolated sample exports and batch QA are required. Live game observation/download gates require actual compatible, authorized access; report BLOCKED if unavailable.
- OpenWeb only: Gemini + ChatGPT, at most 20 concurrent tasks in total, at most 3 ChatGPT. Recheck actual session availability; do not assume 20 usable slots. Disjoint worktrees, task receipts, no uploads of source game bytes/private data, no auto-execution of unreviewed agent shell output. Independent reviewer and leader acceptance before integration. No background promise.
- Every lane writes focused failing tests first for new features, proves failure, implements, reruns tests, reviews and commits owned paths. Existing tests and uncommitted code preserved. Integration owner alone edits shared CLI/workspace manifests/schema contracts.

## Definition of finished
A. Offline release: native catalog from original bytes, exact dependency closure for supported assets, actual raw and converted outputs, category-wide coverage report, eligible .blend files pass reopen and source parity, native audio recovery and PCM verification, resumable batch and audit. No mandatory UnityPy in production path. Missing/unsupported assets are explicitly listed and block any claim of full coverage.
B. Direct API/runtime release: one or more exact, authorized asset locators demonstrated with real retrieval and independently justified identity/integrity; permitted runtime event evidence correlates request/asset identity, not merely open() calls. If incompatible runtime or access is missing, mark this lane BLOCKED; do not rename an offline extractor as a completed direct API engine.
C. Full finish: A and B accepted, same-scope benchmark and independent whole-branch review complete; no unresolved required failure for declared supported scope. An explicit supported-subset release may ship only with exclusions documented; not "all assets ready".

## Output and shared contracts
AssetKey already in gda-core. Add SourceRef {key: AssetKey, source_rel: String, offset: u64, length: u64, class_id: i32, endian: String}; AssetRecord {source: SourceRef, original_name: Option<String>, authored_paths: Vec<String>, category: Option<String>}; RefEdge {from: AssetKey, relation: String, file_id: i32, path_id: i64, target: Option<AssetKey>, unresolved: Option<String>}; Evidence {kind, source_sha256, locator, status}; ExportArtifact {key, relative_path, sha256, byte_size, format, evidence}; Readiness {state, passed, failed, unresolved}; JobRecord {id, input_digest, stage, state, evidence}. Serialize versioned JSON and SQLite schema. Full definitions in F01; later tasks use these, no string-only guessed key.
Output:
output/runs/<run-id>/{catalog.sqlite,inventory.jsonl,graph.jsonl,raw/,intermediate/,reports/,staging/,manifest.json}
output/ready/<category>/<stable-key>.blend
output/ready/Audio/<stable-key>.wav
output/{preview,hold,failed}/... and explicit reason reports.
Stable key uses canonical AssetKey digest, human name remains metadata (filesystem-safe display alias optional). Source raw data copied only into private staging; no copyrighted game bytes in Git. Raw byte preservation is not a usable mesh/texture export.

## Review Focus
1. Identical pathID/name in different serialized files; test exact resolution and ambiguity (F01,F03).
2. Malformed lengths, type-tree arrays and compressed/streamed resources; bounded parsing, no unsafe read or incomplete output (F02,F04,F05).
3. Coordinate, bind-pose, texture color/alpha, missing curves/actions; reference comparisons, no white placeholder READY (F05-F09,F15).
4. DNS redirects/private IP, unverified integrity, unrelated telemetry/credential redaction; fail closed (F11-F13).
5. Low disk, interruption, stale cache, existing output, Blender success without valid output; recover without overwrite or false READY (F14-F17).

## Task F00 — Close existing Wave 2, do not restart
Owner: leader + independent reviewer. Prerequisites: none.
Files: existing dirty gda-unity/{names,script,external,container,raw}.rs, gda-graph/pptr.rs, gda-audio/verify_wav.rs, gda-cli/recover_audio.rs, changed manifests/lib/main; docs/finish-baseline.json. No broad cleanup.
- [ ] Record exact dirty file hashes/diff and verify no other active writers. Preserve Wave 2 reports and worktree; compare with ffa04ce.
- [ ] Run cargo test --workspace --offline --locked, cargo fmt --all -- --check, cargo build --workspace --release --offline --locked. Record actual results and source hash baseline; do not rely on previous 131.
- [ ] Review each existing module for actual layout, endian, bounds, allocation caps, duplicate IDs and missing CLI wiring. Write regression tests for confirmed defects before fixing.
- [ ] Verify focused tests, review diff with a fresh OpenWeb reviewer, fix critical/important findings and commit reviewed changes.
Acceptance: clean accepted baseline, 319 source hashes unchanged; no unreviewed Wave 2 work lost.

## Task F01 — Exact catalog, storage, jobs contracts
Files: crates/gda-core/src/records.rs, crates/gda-catalog/src/{schema,records,jobs}.rs, crates/gda-catalog/tests/finish_catalog.rs. Leader owns schema migration and shared definitions.
Interfaces: shared structs above; Catalog::put_records(&mut self, records: &[AssetRecord], edges: &[RefEdge]) -> Result<()>; Catalog::get_asset(&self,key:&AssetKey)->Result<Option<AssetRecord>>; Catalog::put_job(&mut self,job:&JobRecord)->Result<()>.
- [ ] Test same path ID + same name but different serialized identity => two entries; failed batch => zero new rows; source hash rollback reactivates exact old hash; unresolved edge retained; old DB migration preserves prior keys.
- [ ] Run cargo test -p gda-catalog --test finish_catalog --offline (RED). Implement versioned transaction-backed schema and checked fields.
- [ ] Rerun focused tests and offline workspace suite; commit only catalog/contracts.
Acceptance: authoritative identities, graph/jobs persist, no need to treat old JSONL as production database.

## Task F02 — Native type-tree and exact named inventory
Files: crates/gda-unity/src/{serialized,typetree,names,container,external}.rs; crates/gda-cli/src/native_inventory.rs; tests in gda-unity/tests/typetree.rs and gda-cli/tests/native_inventory.rs.
Consumes F01, existing readers. Produces parse_file(input:&[u8])->Result<ParsedFile>; ParsedFile includes header endian/version, object table, type nodes and external table; native_inventory(root:&Path,baseline:&Value,out:&Path)->Result<InventoryReport>.
- [ ] Test common-string/local-string offsets, nested arrays/PPtr, negative IDs, bounds, unsupported layouts, null vs empty name normalization, and exact container path association. Run focused tests RED.
- [ ] Retain object-table end and type-tree metadata, wire existing names/container/external modules; stream original bytes to deterministic inventory/catalog. Unknown layout reported, not interpreted by guessed offset.
- [ ] Run native inventory on all 72 containers; compare selected exact identities, names, authored paths with old JSONL/CSV. Expected unchanged count baseline: 1,401,255 objects, 345,862 selected records, 2,655 prefab paths, 111 weapon prefab paths (67 gameplay/44 menu). Compare sets and field values, not just counts; explain any discrepancy rather than forcing equality.
- [ ] Run tests, independent review, commit.
Acceptance: Rust-generated name/ID/path inventory from original files, no UnityPy requirement.

## Task F03 — Resolve complete selected asset dependency graphs
Files: crates/gda-graph/src/{pptr,resolve,classification}.rs; crates/gda-graph/tests/resolve.rs. Depends F01/F02.
Interface: resolve(root:&AssetKey, catalog:&Catalog, refs:&[RefEdge])->Result<ResolvedGraph>; ResolvedGraph includes exact resolved keys, edge evidence and unresolved reasons. Use typed fileID/pathID, GUID and external table.
- [ ] Test local fileID 0, external positive fileID, duplicate basename conflict, same pathID in two files, cycle, missing streamed resource, unresolved required material.
- [ ] RED then implement PPtr extraction/resolution for GameObject/Transform/MeshFilter/MeshRenderer/SkinnedMeshRenderer/materials/textures/Animator/Avatar/controllers/clips and scene/prefab references. Classify authored weapon paths separately, do not infer animal or character solely from names.
- [ ] Compare representative exact graphs to source type-tree evidence. Save counts of resolved/unresolved by relationship and asset class.
- [ ] Run cargo test -p gda-graph --offline --locked; review and commit.
Acceptance: selected export dependency closure is reproducible, ambiguous links stay HOLD.

## Task F04 — Raw extraction and streamed resource recovery
Files: crates/gda-unity/src/{raw,streamed,extract}.rs; crates/gda-unity/tests/extract.rs. Depends F02; source selection F03 for closure.
Interface: extract_raw(source:&SourceRef,root:&Path,staging:&Path)->Result<ExportArtifact>; read_resource(ref:&ResourceRef,root:&Path,limit:u64)->Result<Vec<u8>> (ResourceRef exact resource locator, offset, size, source digest).
- [ ] Test exact range bytes/hash, truncated data, overflow, same name collision, symlink/path escape, missing resource, no-clobber output.
- [ ] RED then implement verified object payload and resource ranges (including .resS/.resource when recorded); exclusive staging and source-hash check. Manifest source offset and output digest.
- [ ] Extract real representatives of Mesh, Texture2D, Material, AnimationClip, Avatar, controller, prefab; verify byte ranges against original serialized data independently. No fabricated format conversion.
- [ ] Rerun focused suite, review and commit.
Acceptance: actual files, native extraction, not just an index; raw assets explicitly marked raw.

## Task F05 — Mesh and geometry exporter
Files: new crates/gda-export/src/{mesh,gltf}.rs, tests/mesh.rs; depends F02/F04. Leader registers crate.
Interface: decode_mesh(raw:&[u8], resources:&ResourceReader)->Result<MeshData>; MeshData contains positions, indices/submesh, normals, UVs, tangents/colors/weights if present; write_glb(mesh:&MeshData,staging:&Path)->Result<ExportArtifact>.
- [ ] Test vertex channels/strides, 16/32-bit indices, submesh ranges, missing channels, degenerate and invalid indices, supported compression layouts, coordinate/normal/winding conversion. RED.
- [ ] Decode Unity 2019.4.26f1 observed layout and supported compression; preserve attributes; unsupported layout explicit HOLD. Export valid glTF/GLB with source identities. Do not invent missing channels.
- [ ] Compare real mesh sample vertex/submesh/index counts, attributes, bounds and transforms to pinned independent reference; verify GLB with independent parser.
- [ ] Run cargo test -p gda-export --test mesh --offline --locked; review and commit.
Acceptance: actual usable geometry output with exact or documented lossless coordinate transforms.

## Task F06 — Texture and material fidelity
Files: crates/gda-export/src/{texture,material}.rs; tests/texture_material.rs. Depends F02/F04; material graph F03.
Interface: decode_texture(raw:&[u8],resources:&ResourceReader)->Result<TextureData>; write_image(texture:&TextureData,staging:&Path)->Result<ExportArtifact>; resolve_material(key:&AssetKey,graph:&ResolvedGraph)->Result<MaterialData>.
- [ ] Test observed texture formats, mip bounds, alpha/color-space, stream bytes, channel order, unsupported formats and material texture PPtr; legitimate untextured vs missing texture.
- [ ] RED then inspect actual format histogram; implement supported native texture decoding (PNG or another documented lossless format; preserve original compressed bytes separately). Parse actual shader/material parameters, colors, UV mapping and texture references. Unknown shader behavior stays explicit.
- [ ] Compare dimensions/pixel hashes where lossless, alpha, source properties and reference materials on real samples; do not substitute white default.
- [ ] Run cargo test -p gda-export --test texture_material --offline --locked; review and commit.
Acceptance: real texture image + source material metadata and correct link coverage.

## Task F07 — Original rig, skin and bind pose
Files: crates/gda-export/src/{rig,skin}.rs; tests/rig.rs. Depends F03/F05.
Interface: decode_rig(root:&AssetKey,graph:&ResolvedGraph,reader:&ResourceReader)->Result<RigData>; bind_skin(mesh:&MeshData,rig:&RigData)->Result<SkinData>.
- [ ] Test exact transform hierarchy, duplicate names but distinct IDs, bone indices/weights, bind matrices, rest transforms, axis conversion, unsupported bone reference. RED.
- [ ] Extract original hierarchy, Avatar and SkinnedMeshRenderer bindings; preserve bone IDs, matrix conventions and weights; no synthetic bones.
- [ ] Compare real eligible character/animal bind pose and weights against pinned source reference; record numerical tolerances derived from float representation before measuring.
- [ ] Run cargo test -p gda-export --test rig --offline --locked; review and commit.
Acceptance: source rig and skin usable with no invented or broken bind pose.

## Task F08 — Original Action / AnimationClip
Files: crates/gda-export/src/{animation,controller}.rs; tests/animation.rs. Depends F02/F03/F07.
Interface: decode_clip(key:&AssetKey,reader:&ResourceReader,rig:Option<&RigData>)->Result<ClipData>; bind_clip(clip:&ClipData,graph:&ResolvedGraph)->Result<BoundClip>. Store exact original time, curves, bindings, events and clip IDs.
- [ ] Test dense/streamed/constant channels where observed, exact timestamps, binding collisions, quaternion/axis transforms, missing bone, unsupported compression; no AI motion.
- [ ] RED then implement source-supported curve decoding and controller/override mapping. Preserve event evidence, do not equate display name with binding.
- [ ] Compare sampled curves/pose and clip durations to independent source reference at recorded sample times. Report unsupported layouts and unbound clips separately.
- [ ] Run cargo test -p gda-export --test animation --offline --locked; review and commit.
Acceptance: actual original animation channels exportable; shooting/reload labels only from authored metadata.

## Task F09 — Prefab, weapon, character, map and effect assembly
Files: crates/gda-export/src/{assemble,scene}.rs; tests/assemble.rs. Depends F03,F05-F08.
Interface: assemble(root:&AssetKey,graph:&ResolvedGraph,assets:&[ExportArtifact])->Result<AssemblyManifest>; includes hierarchy, transforms, mesh/material/rig/action and optional effect references.
- [ ] Test hierarchy transform composition, nested prefab, menu/gameplay variants, duplicate instances, scene references, unsupported particles and missing required linked asset.
- [ ] RED then assemble source-derived prefab/scene data and authored weapon references, including exact action links only when supported. Separate standalone model vs complete scene/effect readiness.
- [ ] Export representative object, character, animal, gameplay weapon, menu variant, map/effect if exact source references exist. Compare actual structure, not guessed class labels.
- [ ] Run cargo test -p gda-export --test assemble --offline --locked; review and commit.
Acceptance: native intermediates representing complete supported original asset, not disconnected files.

## Task F10 — Native sound recovery and event mapping
Files: existing crates/gda-cli/src/recover_audio.rs, crates/gda-audio/src/{recover,events,verify_wav,decode}.rs; tests/audio_recovery.rs. Depends F02/F04; links F03.
Interface: recover_banks(root:&Path,baseline:&Value,staging:&Path)->Result<AudioManifest>; resolve_events(bank:&[u8],source_ids:&SourceIds)->Result<EventGraph>; decode_wem(input:&Path,decoder:&Path,out:&Path)->Result<ExportArtifact>.
- [ ] Test verified MonoScript class/namespace/assembly and exact fileID/pathID; false script match rejected; duplicate or malformed bank/media, unsupported HIRC records, invalid decoder output, missing events. RED for missing coverage.
- [ ] Finish existing native extractor and CLI; run against original 5 base bundles then all local recognized inputs; compare known 5 bank and 465 WEM ID+SHA pairs. Any additional real banks reported, not forced to baseline.
- [ ] Decode using pinned vgmstream explicit boundary; verify WAV PCM and hashes/frames against independent evidence. Build event-to-action-to-sound-to-media graph only from supported documented/observed structures, preserve unresolved links.
- [ ] Run cargo test -p gda-audio --offline --locked plus focused CLI tests; review and commit.
Acceptance: native original recovery (not merely old-file verification), playable WAV output and exact mapping where evidenced.

## Task F11 — Exact WZ2 acquisition manifest / locator
Files: new crates/gda-adapter-wz2/src/{build,bundles,locator}.rs, tests/locator.rs. Depends F02/F03.
Interface: discover(source:&Path,catalog:&Catalog)->Result<GameManifest>; locator(asset:&AssetKey,manifest:&GameManifest)->Result<ApprovedAsset>; ApprovedAsset {url,host,build_id,digest_type,digest,size,authorization_evidence}.
- [ ] Test exact version/platform/path reconstruction; unavailable config yields unresolved, duplicate names never select wrong asset, local file wins, unsupported build rejected.
- [ ] RED then parse original CBundleManager/CAssetBundle/CSceneAssetBundle and managed version logic via authorized static source evidence. Confirm actual major version expression and filename; preserve CRC/Hash128 vs SHA-256 distinctions.
- [ ] Generate candidate exact asset locators with source record and validation evidence; no URL enumeration, no unrelated endpoints, no auth bypass.
- [ ] Run cargo test -p gda-adapter-wz2 --offline --locked; review and commit.
Acceptance: reproducible, exact source-derived approved locator or explicit unresolved; does not yet prove download.

## Task F12 — Direct CDN Rust HTTP/cache
Files: crates/gda-cdn/src/{client,cache,policy}.rs, tests/client.rs. Depends F01/F11 for game-specific proof; mock work independent.
Interface: fetch(asset:&ApprovedAsset,cache:&Path,limits:&FetchLimits)->Result<AcquisitionReport>.
- [ ] Test unapproved host, DNS rebinding/private address, redirect, unexpected status, missing authoritative digest, oversized/truncated transfer, wrong digest, existing cached file, timeout, secret redaction. RED.
- [ ] Implement pinned Rust HTTPS client with redirect denial, validated public DNS destination and address pinning, no environment proxy/credential leakage, size/time caps, atomic no-clobber cache, hash verification. Document why format/CRC alone may not prove authenticity. Use controlled mock server fixture first.
- [ ] For an exact authorized public asset locator, perform bounded actual GET only when permitted, record response and independent digest/identity check; compare matching local asset if available. Missing authorization/locator/runtime access => BLOCKED, never invent success.
- [ ] Run cargo test -p gda-cdn --offline --locked; review and commit.
Acceptance: real authorized acquisition proof required for direct-API release; mock-only path labeled test-ready.

## Task F13 — Runtime evidence, permitted internal events
Files: crates/gda-runtime/src/{capture,events,correlate}.rs, tests/runtime.rs, optional developer-controlled runtime_fixture/. Depends F01; graph/locator correlation after F03/F11.
Interface: capture(spec:&CaptureSpec)->Result<ObservationReport>; correlate(events:&[Evidence],catalog:&Catalog,manifest:&GameManifest)->Result<CorrelationReport>.
- [ ] Test strace escaped/resumed lines, open failure, extensionless path, cwd evidence, timeout cleanup, bounded private log; typed engine event and correlation with exact asset ID; redaction of unrelated credentials.
- [ ] RED then implement native process lifecycle and evidence protocol. Controlled fixture must distinguish file-open from actual engine load. Use developer-owned/authorized supported event interface; no injection/bypass or game modification.
- [ ] Verify actual controlled file-open and engine-event fixture; if compatible permitted live target exists, capture a scoped real asset load separately (not full game E2E). Otherwise mark live internal event lane BLOCKED.
- [ ] Run cargo test -p gda-runtime --offline --locked; review and commit.
Acceptance: independently observed engine event correlation, not claimed from filesystem trace alone.

## Task F14 — Explicit Blender backend and conversion
Files: crates/gda-export/src/blender.rs, adapters/blender/{import_asset,verify_asset}.py, crates/gda-export/tests/blender_bridge.rs. Depends F09/F10.
Interface: run_blender(plan:&AssemblyManifest,config:&BlenderConfig,staging:&Path)->Result<ExportArtifact>; BlenderConfig includes executable, version, timeout and explicitly selected backend.
- [ ] Test exact key selection, missing geometry/texture/rig/action, converter exit 0 with no output, wrong output identity, timeout, occupied destination; RED.
- [ ] Implement native orchestration invoking Blender --background --factory-startup with controlled script and JSON manifest, passing native intermediates. bpy creates original material/rig/action data from evidenced inputs, packs textures, saves one .blend. Optional GameToBlend compatibility backend explicitly selected, pinned SHA and rejects ambiguous --only matching; no silent fallback.
- [ ] Produce real sample .blend per eligible category using native export path; verify file exists and reopen works. No full live-game E2E.
- [ ] Run cargo test -p gda-export --test blender_bridge --offline --locked; review and commit.
Acceptance: actual usable .blend files with explicit tool boundaries; not raw files only.

## Task F15 — Independent READY gate and fidelity audit
Files: new crates/gda-verify/src/{manifest,readiness,blender}.rs, tests/readiness.rs. Depends F05-F10,F14.
Interface: verify_asset(plan:&AssemblyManifest,artifact:&ExportArtifact,source:&SourceEvidence)->Result<Readiness>; publish_verified(result:&Readiness,staging:&Path,dest:&Path)->Result<ExportArtifact>.
- [ ] Test white placeholder when source expects texture, legitimate untextured asset, missing action/rig, corrupt .blend, wrong key, missing packed texture, missing required dependency, invalid WAV, overwrite collision.
- [ ] RED then implement native source/hash/geometry/material/rig/action checks plus fresh independent Blender background reopen. Record checks per applicable asset type and source-grounded tolerance. READY only when all required checks pass.
- [ ] Verify samples from F14, save evidence per asset and reject deliberately corrupted negative fixtures.
- [ ] Run cargo test -p gda-verify --offline --locked; review and commit.
Acceptance: no false READY, raw vs usable vs complete asset states separate.

## Task F16 — Native orchestration, resume, bounded resources
Files: crates/gda-cli/src/{jobs,commands}.rs and main.rs (leader only); crates/gda-catalog/src/jobs.rs updates; tests/jobs.rs. Depends F01, F02-F15 accepted for respective mode.
Interface: run_job(plan:&RunPlan,catalog:&mut Catalog)->Result<RunReport>; resume_job(id:&str,catalog:&mut Catalog)->Result<RunReport>.
- [ ] Test input hash changed, interruption at every publication stage, duplicate workers, disk floor, idle timeout resets only on progress, explicit unsupported mode, no hidden fallback, CLI errors nonzero.
- [ ] RED then implement pipeline with per-stage persistent state, bounded concurrency and memory, content-hash invalidation, staging and atomic publish; resume only incomplete jobs. CLI commands scan/list/inspect/resolve/extract/export/verify/observe/fetch/run/resume/benchmark, explicit local vs runtime vs remote.
- [ ] Validate controlled interrupted-job fixture and sample batch; measure disk/resource consumption, select worker count from actual free RAM/disk.
- [ ] Run cargo test -p gda-cli --offline --locked; review and commit.
Acceptance: deterministic resumable pipeline, clear paths/counts/status, no Python fallback.

## Task F17 — Real production batch and category reconciliation
Files: docs/release-scope.json, crates/gda-cli/tests/batch.rs, output/runs/<run-id>/reports/category-coverage.json. Depends F15/F16.
Interface: batch report includes discovered, eligible, attempted, exported, READY, PREVIEW, HOLD, FAILED, excluded, unresolved by exact category; set reconciliation, not guessed global percent.
- [ ] Test denominators and accounting invariants; no duplicate keys or missing eligible records; low disk and resume.
- [ ] Define eligibility from actual source graphs, not old GameObject count alone. Begin with small representative batch, then all eligible local snapshot assets in bounded batches; write native files and .blend/wav outputs; do not overwrite prior ready library.
- [ ] Reconcile source and outputs for object/character/animal/weapon/map/effect/texture/action/audio. 111 weapon prefab paths includes menu/default-hands variants; not 111 distinct weapons. Any ineligible or unsupported item has explicit reason.
- [ ] Run manifest verification and reopen QA for every READY file; re-run source baseline after batch; review coverage.
Acceptance: actual delivery of every eligible supported asset, with exclusions visible. No all-assets claim if required output missing.

## Task F18 — Comparable GameToBlend benchmark
Files: crates/gda-cli/src/benchmark.rs, tests/benchmark.rs, docs/benchmark-report.md. Depends F17, F12/F13 only for direct-lane measurements.
Interface: benchmark(case:&BenchmarkCase,repetitions:u32)->Result<BenchmarkReport>; case pins source hashes, equivalent selected outputs, toolchain, conditions.
- [ ] Test incompatible inputs/outputs refuses comparison, failure counted, warm/fresh labeling, missing peak RSS explicitly unavailable.
- [ ] RED then implement same-host comparison to pinned GameToBlend for equal scope; >=3 measured runs per comparable condition. Report median/range, scan, time-to-first verified asset, total wall time, peak RSS where measured, read/download bytes, coverage and failures. Separate discovery/import from full conversion; do not flush system caches or assert cold cache without evidence.
- [ ] Run comparisons only on eligible exact selections, publish raw metrics and parity result.
- [ ] Run cargo test -p gda-cli --test benchmark --offline --locked; review and commit report.
Acceptance: measured speed and coverage, not a claim based on 37.323s index scan.

## Task F19 — Final audit and release gate
Files: docs/release-checklist.md, docs/usage.md, docs/finish-report.md. Depends F00-F18.
- [ ] Run cargo fmt --all -- --check; cargo test --workspace --offline --locked; cargo build --workspace --release --offline --locked; clippy where tool installed; check licenses, dependency lock, no source assets/secrets committed.
- [ ] Fresh independent whole-branch OpenWeb review, review actual diff and test logs, fix critical/important findings, rerun relevant tests and QA.
- [ ] Reconcile offline release A and direct/runtime release B separately. Record actual completed, blocked and untested lanes; confirm no unverified asset marked READY, no original source changes.
- [ ] Commit release report with exact revision and output paths. No main merge/push or existing production library promotion.
Acceptance: honest full-finish verdict only when both release gates pass. Otherwise deliver verified subset and blocker list, not "production complete".

## Parallel scheduling (OpenWeb)
F00 leader/reviewer first; F01 shared interfaces next. Wave A: F02 plus F12 mock-policy and F13 fixture work if contracts frozen, F10 isolated existing audio review. Wave B: F03,F04,F11 after prerequisites; independent work only. Wave C: F05 mesh, F06 texture/material, F10 recovery/mapping after dependency inputs; F07 after mesh/graph; F08 after rig; F09 after all assembly inputs. Wave D: F12 real proof, F13 correlation, F14 Blender, F15 QA after their respective prerequisites. Wave E: F16 orchestration, F17 batch, F18 benchmark, F19 whole-branch review. No artificial 20-agent target: dispatch only ready disjoint tasks, split independent review/test work if useful, reuse available slots up to 20; ChatGPT <=3. Multiple independent reviewers can inspect separate diff lanes. Shared Cargo.toml/lock/main/schema changes integrated sequentially by leader. Log actual request IDs, counts, responses, failures, test outputs and commit hashes. Agents receive only bounded relevant interface and synthetic fixtures, not proprietary source data.

## Self-review
All finish criteria mapped: source identity/inventory F00-F02; dependency/raw F03-F04; actual 3D texture/rig/action/assembly F05-F09; original audio F10; direct locator and acquisition F11-F12; runtime evidence F13; actual Blender delivery and QA F14-F15; native orchestration/batch F16-F17; benchmark/audit F18-F19. Existing work preserved, no live game E2E, explicit external adapter boundaries. Tests are concrete failure/acceptance cases; implementers generate exact fixtures from supported source schema or synthetic input. Current plan is planning-only; not evidence of completion.
