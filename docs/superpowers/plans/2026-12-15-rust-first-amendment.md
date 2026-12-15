# Rust-first production amendment

Approved direction change: Rust first. Supersedes the Python-first implementation decision in the previous plan, not its fidelity and authorization requirements.

## Native lanes
- R00 baseline: native hash verification, source snapshot, exact identity.
- R01 catalog: native SQLite import and query, then edges/jobs, typed provenance and source invalidation.
- R02 inventory: Rust UnityFS and serialized-file reader; preserve original names, signed path IDs and exact container identities. Existing JSONL is a parity fixture, not native extraction.
- R03 graph: native PPtr resolution and explicit unresolved edges.
- R04 observation: native process lifecycle and event protocol; authorized developer runtime instrumentation remains a separate optional adapter.
- R05 CDN: Rust HTTP client, explicit allowlists, integrity, cache and bounded transfer.
- R06 game adapter: evidence-backed Walking Zombie 2 manifest and exact locators.
- R07 audio: Rust Wwise bank/media parsing and verification; pinned decoder executable and event mapping.
- R08 conversion: native orchestration of explicitly configured GameToBlend/Blender tools. Do not silently call Python fallback. Blender's bpy scripting and existing UnityPy adapter remain separately identified external boundaries until replaced where feasible.
- R09 readiness: native manifests, output integrity and external Blender reopen evidence.
- R10 orchestration: native CLI, resumable jobs, bounded workers and atomic publication.
- R11 benchmark: same-input/output parity, measured timing and resource use, independent review.

Use the previous approved fidelity constraints, test gates, and local-only scope. Keep distinct agent worktrees and never merge an unreviewed lane. Do not claim full Rust migration while legacy adapters remain.

## Current evidence
Native release binary builds offline with locked dependencies. Eight focused Rust tests pass. Native verification: 319 source hashes, 5 Wwise banks, 465 original media entries, 470 total files. 345862 exact catalog keys imported from previous UnityPy-derived JSONL, 4.13 s for one import (not scan/export benchmark). Baseline, audio and catalog query commands pass with PATH=/nonexistent. Native Unity extraction, graph, jobs, runtime/CDN and Blender integration remain pending. Prior Python catalog review was interrupted; that branch is not integrated. No live game E2E.
