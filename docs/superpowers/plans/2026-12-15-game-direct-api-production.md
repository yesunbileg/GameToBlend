# Game Direct API Engine — Production Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Turn the existing discovery MVP into a repeatable original-asset acquisition, verification and Blender delivery pipeline, with Walking Zombie 2 as the first adapter.

**Architecture:** Hybrid static inventory, explicit runtime observation and approved CDN access feed a shared exact-identity graph. GameToBlend remains the Blender conversion backend; discovery is independent and offline-capable.

**Tech Stack:** Python >=3.11, UnityPy 1.25.4, SQLite, strace, pinned vgmstream, optional authorized Unity C# observer, Blender 5.3.0, OpenWeb Gemini agents.

**Spec:** docs/superpowers/specs/2026-12-15-game-direct-api-design.md
**Status:** Proposed plan, not executed. Baseline 1ce91a2; GameToBlend observed 2b82ac7.

## Global constraints
- Local machine only. Source read-only; one asset = one .blend, packed textures, verified original rig/actions where applicable; no guessed names, synthetic assets or white-placeholder READY.
- No hidden fallback, access-control bypass, credential collection, game modification or gameplay/account API replay. Only approved asset endpoints and authorized runtime fixtures.
- No live game E2E in the current phase. Explicit opt-in required for live internal observation and future full E2E.
- Separate dependency licenses; pin revisions. Do not copy unlicensed/copyright-incompatible modules. Existing GameToBlend and production folders unchanged.
- Per-agent isolated worktree, exclusive files, test-first; leader integrates. No push, merge to existing projects, installs or production promotion without permission.
- Every task: write failing focused tests first, run and record expected failure, implement, rerun focused tests, review diff and commit only owned paths. If prerequisite missing, report BLOCKED; do not fake result.

## Review focus
1. Repeated path IDs across serialized files: preserve full identity (GDA-01/03).
2. Truncated or malicious container, oversized download and redirect: bounded rejection without partial READY (GDA-02/05/07).
3. Runtime event order, escaped paths, and timeout descendants: preserve evidence and terminate only owned process group (GDA-04).
4. Duplicate names, missing material or rig/action, mismatched output key: reject ambiguous conversion (GDA-03/08/09).
5. Interruption, stale source cache, low disk and partial publish: resumable job state and no-clobber output (GDA-01/10).

## Task GDA-00 — Freeze baseline and isolate work
**Owner:** leader. **Prerequisites:** none.
**Files:** docs/baseline.json, docs/upstream-lock.json, tests/test_baseline.py (new).
**Interface:** baseline.json records source relative paths/hashes, tool versions, Git SHAs and source inventory counts; no private session data.
- [ ] Record and resolve full GameToBlend SHA; preserve its untracked zip. Confirm source path, read-only behavior, available disk/memory, Blender version and approved dependencies.
- [ ] Test baseline validator rejects a changed input digest and missing required tool; implement validator and rerun.
- [ ] Run existing 7 tests; recheck manifests and 465 ID+hash pairs. Archive previous evidence without changing originals.
- [ ] Create feature worktrees with explicit lane ownership; upstream LFS/wwiser license deficiencies remain documented.
- [ ] Commit baseline documentation on feature branch.
**Acceptance:** reproducible baseline and clean feature state; no product source modified.

## Task GDA-01 — Asset identity, persistent graph and jobs
**Owner:** Agent 01. **Prerequisite:** 00.
**Files:** game_direct_api/catalog/{__init__,models,store}.py, tests/test_catalog.py.
**Interface:** AssetKey(game_id, build_id, source_sha256, serialized_file, path_id); CatalogStore(path), put_source(record), put_asset(record), put_edge(edge), query_assets(filters), get_job(id), set_job_state(id,state,evidence).
**Tests:** same numeric path_id in two serialized files yields 2 records; same key upsert yields 1; transaction interrupted leaves no partial asset; source hash change marks old build stale; unresolved edges roundtrip; job resumption does not duplicate output.
- [ ] Write named tests with assertions above; run python -m unittest discover -s tests -p test_catalog.py -v (expected failures).
- [ ] Implement versioned SQLite schema and explicit transactions, normalized IDs and JSON serialization. No implicit global mutable state.
- [ ] Rerun tests, review schema migration behavior, commit catalog paths only.
**Acceptance:** exact identity and reproducible job state.

## Task GDA-02 — Production inventory and listing
**Owner:** Agent 02. **Prerequisite:** 01.
**Files:** game_direct_api/extraction/named_inventory.py, tests/test_named_inventory.py. Keep old inventory.py compatibility.
**Interface:** scan_source(source, *, workers, types) -> iterator of source/asset/edge evidence and coverage; list_assets(store, filters) -> iterable of AssetRecord.
**Tests:** synthetic named and unnamed objects preserve original names; no silent read failures; duplicate name distinct IDs; worker order does not change sorted report; weapon rule uses authored directory segments and distinguishes menu/gameplay; malformed source returns explicit error.
- [ ] Write tests and run python -m unittest discover -s tests -p test_named_inventory.py -v; expect FAIL.
- [ ] Promote logs/build_named_inventory.py into reusable implementation, eliminate hardcoded paths, add bounded workers and deterministic sorting, retain source fingerprint and exact path IDs.
- [ ] Test against unchanged snapshot and reconcile 72 containers, 1,401,255 Unity object entries, 4,703 Mesh, 674 Texture2D, 2,538 AnimationClip, 2,655 prefab paths, 111 weapon paths. These are baseline expectations, not forced outputs; changed inputs report differences.
- [ ] Rerun tests, commit.
**Acceptance:** named catalog + CSV/JSONL; 5 unnamed meshes/1 unnamed texture remain visibly unnamed if same snapshot.

## Task GDA-03 — Exact dependency resolution and asset classification
**Owner:** Agent 03. **Prerequisites:** 01, 02.
**Files:** game_direct_api/extraction/dependencies.py, game_direct_api/catalog/classification.py, tests/test_dependencies.py.
**Interface:** resolve_dependencies(store, source) -> graph report; classify_asset(record, edges) -> category and evidence; closure(store, key) -> resolved keys and unresolved references.
**Tests:** synthetic PPtr references resolve by fileID/pathID not name; duplicate name cannot cross-link; missing external target remains unresolved; graph cycle terminates; menu/gameplay variants distinct; prefab with material/texture/mesh graph preserves every relation.
- [ ] Write tests, run python -m unittest discover -s tests -p test_dependencies.py -v; expected FAIL.
- [ ] Implement typed Unity links (GameObject/Transform, MeshFilter/Renderer, SkinnedMeshRenderer, material textures/shaders, Animator/Avatar/Controller/Clip, prefab/scene, effects). Map external file references through exact source evidence. Unknown layouts explicit HOLD.
- [ ] Produce one source graph for each category with IDs and unresolved reasons; report coverage, no names inferred.
- [ ] Rerun tests and commit.
**Acceptance:** no false links; categories object, character, animal, weapon, map/environment, effects, audio only when supported.

## Task GDA-04 — Runtime observation
**Owner:** Agent 04. **Prerequisites:** 01; can run parallel with 02/05/07.
**Files:** game_direct_api/runtime/{observer,capture,events}.py, tests/test_runtime.py; optional runtime_fixture/ developer-owned C# source.
**Interface:** parse_trace(text) -> list of evidence events; capture(command, log_path, *, timeout,cwd) -> report; normalize_event(raw) -> EvidenceRecord. Maintain compatibility with current parse_trace keys.
**Tests:** openat success/failure and resumed trace; non-ASCII path preserved; extensionless bundle detected; relative paths preserve cwd evidence; unknown lines classified; timeout stops owned process descendants; fixture emits asset-load IDs; no secret fields retained.
- [ ] Write tests, run python -m unittest discover -s tests -p test_runtime.py -v; expected FAIL.
- [ ] Harden strace capture using private output and owned process group, bounded logs, explicit exit/timeout. Distinguish open from actual engine load.
- [ ] Define versioned opt-in Unity runtime event protocol for authorized developer test scene (asset identity, loader method, scene, dependency refs, audio event/animation ID). Use only supported instrumentation, no game injection or bypass. Fixture may be source-only if Unity editor unavailable; report NOT_RUN.
- [ ] Execute controlled process fixture and save events. Live game session remains separate and unverified.
- [ ] Rerun tests, commit.
**Acceptance:** trustworthy runtime events with provenance and safe lifecycle. A strace-only result does not mean internal API observation.

## Task GDA-05 — Direct CDN acquisition and cache
**Owner:** Agent 05. **Prerequisites:** 01; can parallel 02/04/07.
**Files:** game_direct_api/cdn/{client,cache,manifest}.py, tests/test_cdn.py.
**Interface:** ApprovedAsset(url,host,build_id,digest_type,digest,size); fetch_asset(asset, cache, *, max_bytes, timeout) -> acquisition report; build_locator(config, asset_record) -> exact validated URL or unresolved reason.
**Tests:** no invented endpoint; unapproved host/private or loopback IP/userinfo/non-HTTPS/redirect refused; incorrect hash, oversized or interrupted transfer not published; correct bytes published once; duplicate fetch uses verified cache; unknown digest labelled UNVERIFIED; no leaked sensitive URL fields.
- [ ] Write tests with mocked HTTP responses and controlled synthetic fixtures; run python -m unittest discover -s tests -p test_cdn.py -v; expected FAIL.
- [ ] Harden existing CDN client, enforce resolved public destinations and redirect denial, bound transfers, atomic cache, explicit authorization. Support digest-type distinctions. Preserve existing fetch CLI.
- [ ] Parse observed Walking Zombie 2 bundle locator fields via typed source records; exact major-version computation must be confirmed from source logic, not assumed to equal 3.6.8. Record CDN base and platform. Local file is preferred.
- [ ] No production network request without approved exact public asset locator; test downloader using mock or owned test host only at this phase.
- [ ] Rerun tests, commit.
**Acceptance:** explicit acquisition evidence, safe cache and correct distinction between content integrity and source authenticity.

## Task GDA-06 — Walking Zombie 2 adapter and reconciliation
**Owner:** Agent 06. **Prerequisites:** 02,03,05.
**Files:** game_direct_api/adapters/{__init__,walking_zombie_2}.py, tests/test_wz2_adapter.py.
**Interface:** discover_build(source) -> BuildRecord; discover_catalog(source,store) -> adapter report; resolve_request(asset_key,store) -> ApprovedAsset or unresolved; reconcile(local,observed,remote) -> missing/available/unknown counts.
**Tests:** fixture version mismatch not accepted; exact bundle ID/path maps to recorded locator; missing manifest remains unknown; existing local asset not fetched; unknown engine returns unsupported.
- [ ] Write tests and run python -m unittest discover -s tests -p test_wz2_adapter.py -v.
- [ ] Implement original CBundleManager/CAssetBundle and source config evidence parsing. No URL enumeration, no other endpoint calls.
- [ ] Reconcile source catalog, dependency graph and approved acquisition manifest. Report expected vs observed without asserting full remote completeness.
- [ ] Run real-source adapter check; rerun tests and commit.
**Acceptance:** game-specific adapter is reproducible and separated from general engine.

## Task GDA-07 — Audio decode, event mapping, original media
**Owner:** Agent 07. **Prerequisites:** 01,02; mapping relies on 03.
**Files:** game_direct_api/extraction/{banks,unity,audio_decode,wwise_events}.py, tests/test_audio.py.
**Interface:** inspect_bank(data) -> bank report (existing API preserved); extract_unity_audio(source,output,pattern="*") -> manifest; decode_media(manifest,decoder,output) -> WAV manifest; resolve_events(bank,evidence) -> event-to-media graph.
**Tests:** malformed/overlapping ranges and duplicate IDs fail; no DATA/DIDX != media; custom MonoBehaviour data validated against declared size/type; decoder exit error not READY; PCM frame count/rate/channels verified; unresolved HIRC reference remains unknown; no duplicate identity from identical file names.
- [ ] Write tests, run python -m unittest discover -s tests -p test_audio.py -v; expected FAIL.
- [ ] Improve existing bank extraction, full provenance, source parser coverage. Use pinned executable and verify format/codec/PCM; preserve loop metadata separately.
- [ ] Resolve Wwise events using documented HIRC relationships and original Wwise_IDs.h where supported; no guessing animation-to-audio links.
- [ ] Reproduce 5 banks/465 original IDs and hashes on unchanged input. Decode and verify 465 WAVs or report each difference/error.
- [ ] Rerun tests, commit.
**Acceptance:** source-identical media; independently validated WAV; explicit mapping coverage.

## Task GDA-08 — GameToBlend bridge and real asset export
**Owner:** Agent 08. **Prerequisites:** 03,06; audio integration after 07.
**Files:** game_direct_api/export/{__init__,gametoblend,selection}.py, tests/test_export_bridge.py.
**Interface:** plan_export(key,store,converter_revision) -> ExportPlan with exact source files and identity; run_export(plan,staging) -> ExportResult with process evidence and manifest.
**Tests:** duplicate --only match refuses execution; missing dependency blocks; wrong output key/unsupported shader not READY; subprocess success with absent output fails; existing target preserved.
- [ ] Write tests and run python -m unittest discover -s tests -p test_export_bridge.py -v; expected FAIL.
- [ ] Reuse GameToBlend's index/run interface with --source-files (confirm exact flags via --help before execution), --only, --output, --db, --permission-note and reviewed exact-key adapter if needed. Never fabricate identity verification from filename.
- [ ] Run selected real assets: one object, texture/material, animated character, animal, weapon, map/effect where exact eligible IDs exist. Capture actual counts and Blender output paths. No full live-game E2E.
- [ ] Rerun tests, commit.
**Acceptance:** actual files, not inventory alone; preserve existing converter and library.

## Task GDA-09 — Blender verification and publishing gate
**Owner:** Agent 09. **Prerequisites:** 07,08.
**Files:** game_direct_api/verification/{manifest,blender,readiness}.py, tests/test_readiness.py.
**Interface:** verify_export(record,source_evidence,blender) -> VerificationResult; classify_readiness(result,applicable_requirements) -> READY/PREVIEW/HOLD/FAILED; publish_verified(result,dest) -> publication evidence.
**Tests:** absent mesh, missing texture, white default material where source expects texture, missing original action/rig, invalid WAV, wrong key, corrupt .blend, unresolved dependency, overwrite collision all reject READY. Source legitimately white/untextured not automatically invalid. Optional requirements do not block unrelated asset type.
- [ ] Write tests, run python -m unittest discover -s tests -p test_readiness.py -v; expected FAIL.
- [ ] Verify output with Blender 5.3.0 background reopen, packed textures, mesh/material fidelity, original rig/actions, correct identity and manifest. Use source evidence rather than visual guessing. Audio sidecar verified independently; link only when evidenced.
- [ ] Validate representative actual exports from 08, output one asset per .blend. Publish only into project output/ready; never existing production folder.
- [ ] Rerun tests, commit.
**Acceptance:** per-asset reproducible QA and no false READY.

## Task GDA-10 — Orchestration, resumability, CLI
**Owner:** leader. **Prerequisites:** accepted lanes 01–09 as relevant.
**Files:** game_direct_api/{cli,orchestrator}.py, game_direct_api/jobs.py, tests/test_jobs.py, tests/test_cli.py.
**Interface:** run_job(plan,store) -> report; resume_job(job_id,store) -> report; commands scan/list/inspect/observe/fetch/resolve/export/verify/resume/benchmark; old commands remain.
**Tests:** interrupted run resumes only incomplete work; hash-changed input invalidates cache; low disk refuses before extraction; ambiguous/missing inputs fail; CLI exit nonzero on relevant errors; idle timeout resets only on progress; no concurrent duplicate publication.
- [ ] Write tests and run python -m unittest discover -s tests -p test_jobs.py -v; repeat test_cli.py.
- [ ] Integrate accepted lanes; per-stage status, worker count bounded by measured memory, explicit local/observe/fetch modes, persistent job state, no hidden fallback.
- [ ] Run focused sample pipeline and interrupted-job fixture. Avoid full live-game E2E.
- [ ] Rerun tests, commit.
**Acceptance:** one command per stage, deterministic resume and auditable output.

## Task GDA-11 — Benchmark, release gate and documentation
**Owner:** independent reviewer + leader. **Prerequisite:** 10.
**Files:** game_direct_api/benchmark.py, tests/test_benchmark.py, docs/usage.md, docs/verification.md, docs/release-checklist.md.
**Interface:** benchmark(case, repetitions, toolchain) -> metrics with environment, exact input/output equivalence and raw run data.
**Tests:** mismatched input/outputs prevents comparison; failed run counted; warm/cold labels accurately describe cache state; missing dependency status explicit.
- [ ] Write tests and run python -m unittest discover -s tests -p test_benchmark.py -v.
- [ ] Measure pinned GameToBlend and new engine on identical representative asset selections: scan time, time to first verified output, wall time, peak RSS, local bytes read, downloaded bytes, coverage and failures. Keep separate discovery-only and equivalent export comparisons; at least 3 runs per comparable condition, report median/range. Do not clear system caches or change system settings; distinguish fresh process vs genuine cold cache.
- [ ] Run python -m unittest discover -s tests -v; audit actual output manifests, source unchanged, upstream licenses, no secrets/artifacts committed.
- [ ] Independent code review; document failures and remediation, re-run accepted gates. Commit report and release candidate on feature branch.
**Acceptance:** evidence-based speed comparison, status per feature, reproducible commands, no unapproved merge/push or claim of universal completeness.

## Parallel execution waves
- Wave A: leader GDA-00, Agent 01 GDA-01.
- Wave B: Agents 02/04/05/07 independent after shared contract. GDA-07 first extraction/decoder; event mapping waits for 03.
- Wave C: Agent 03 graph; Agent 06 adapter after graph+CDN. Agent 07 completes links.
- Wave D: Agent 08 bridge, then Agent 09 verification. Leader 10 integrates only accepted revisions.
- Wave E: reviewer/leader 11 measures and closes release gates.

Four OpenWeb Gemini slots are proposed initially (previous 4 agents ran; one hit step limit). Do not assume unlimited capacity. Use unique task IDs and disjoint worktrees, record agent task receipts, explicit step-limit/timeout failures, review and run tests independently before acceptance. Reassign only after prior job stops; use actual availability. No background loop promised by this plan.

## Deliverables
- Project source and tests; pinned dependencies and adapter docs.
- output/catalog.sqlite and CSV/JSONL lists, dependency graph and unresolved report.
- output/runs/<run-id>/ manifests, banks/WEM/WAV, intermediate verified assets.
- output/ready/<category>/ one .blend per eligible asset, audio sidecars and manifest.
- Benchmark and release report showing actual scope, counts and blockers. No third-party game assets committed or pushed.

## Self-review
Spec coverage: identity/persistence 01/10; inventory 02; graph/classification 03; runtime 04; CDN 05/06; audio 07; export 08; QA 09; benchmark 11. All tasks use explicit output contracts and test-first gates; review-focus risks assigned. Dependencies serial where shared. Plan remains proposed until reviewed; no product code changed in planning.
