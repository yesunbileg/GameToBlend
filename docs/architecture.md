# Game Direct API Engine
Local-first authorized asset discovery. Four independent modules:
- runtime: parse observed file-open events and preserve evidence; future opt-in instrumentation.
- cdn: fetch explicitly supplied HTTPS URLs for approved hosts, integrity-check content; never invent paths or bypass access restrictions.
- extraction: extract structurally valid Wwise banks and media from original Unity assets, preserve IDs and byte provenance.
- verification: independently verify exported manifests and reject path escapes.
Orchestrator: CLI, JSON contracts and tests. Existing GameToBlend stays unchanged.
Scope: no credential collection, no game modifications, no anti-cheat bypass, no AI generation of asset content.
Upstreams are separate reference checkouts, excluded from core Git history. Pin revisions in upstream-lock.json. Do not copy unlicensed or copyleft source into core.
