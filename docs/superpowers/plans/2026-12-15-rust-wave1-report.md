# Rust wave 1 integration report

Base: 000037a. Branch: feature/rust-production.
OpenWeb: 5 Gemini and 3 ChatGPT independent implementation responses. All 8 returned; max concurrent ChatGPT 3. Agent responses stored locally under logs/openweb-rust-wave1 (git-ignored). No proprietary game assets were submitted. The leader inspected code, corrected compilation, alignment, type dependency parsing and trace file extensions. A first native scan identified LZMA data blocks; pure-Rust lzma-rs 0.3.0 (MIT) was added and locked. No silent Python runtime fallback.

## Verified
- 8 Rust workspace crates; 64 tests passing, offline locked release build succeeds.
- Native original source scan: 72/72 recognized containers, 120 serialized files, 1,401,255 object records, 0 errors; 4 workers; 37.323 s wall time, including source digest comparison.
- All 72 per-container total object counts match previous UnityPy inventory. Target counts: GameObject 335830, Mesh 4703, Texture2D 674, Material 953, AnimationClip 2538, Avatar 555, AnimatorController 486, AnimatorOverrideController 123, AudioClip 0.
- Native verification of prior 5 Wwise banks + 465 WEMs: 470/470.
- Native PCM and SHA-256 checks of prior 465 decoded WAVs match all prior metadata and hashes. Python was only used to invoke the native binary for the QA batch; no Python fallback in the Rust commands.
- Existing controlled strace log parsed and a WEM file-open returned as observed access; not engine-use evidence.
- URL policy validates allowed HTTPS syntax only, not DNS resolution or download security.
- Actual source scan report: logs/openweb-rust-wave1/native-scan-parallel.json. WAV parity: logs/openweb-rust-wave1/wav-parity.json. Unit test log: logs/openweb-rust-wave1/final-tests.log.
- Initial sequential scan exceeded connector 60-second timeout; superseded by completed four-worker scan.

## Pending
Exact per-object name and identity parity, type-tree field decoding, authored prefab paths, PPtr dependency resolution, native custom bank recovery from game files, Wwise event graph, persistent graph/jobs, native direct HTTP client, opt-in live engine observer, actual Blender conversion and readiness, comparable export benchmark. Graph closure is only a primitive; count parity does not prove dependency or asset-byte extraction parity. Legacy Python modules remain as reference and existing external adapter, not automatic fallback. Independent external code review not yet completed. No full live-game E2E. No GitHub push, no main merge, no original source changes.
