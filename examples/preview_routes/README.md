# GDATB exact reviewed auto routes (planning library)

The caller gives an exact source identity and its authorized read-only source tree. The route must match source revision, bundle relative path, serialized member, canonical signed decimal PathID, object class and raw object digest. Route labels are only human-readable. Instances that share names, unverifiable assets and requests for production READY fail closed.

    from preview_routes import ROUTES, plan_preview
    known = next(r for r in ROUTES if r.name == "worm-city")
    request = known.selector | {"output_scope": "authored-preview"}
    plan = plan_preview(request, absolute_source_root, absolute_gdatb_repo_root)

For auto processing, construct request from actual native metadata/provenance rather than the shown example constant; never infer one from the label alone. PREVIEW_ROUTE_PLAN is an eligible replay plan, not an export or verification claim. HOLD has an explicit cause; no fallback to a neighboring asset or need to contact user for a nonessential candidate gap. validate_pins opens source only using directory handles and rejects symlinks/traversal; the original producer revalidates typed source PPtrs before output.

Repo-relative recipe pins expect examples/character_pilot and examples/rusty (already-reviewed code) plus examples/worm_pilot and examples/scene_pilot (new isolated replay code). A missing or modified recipe remains HOLD. The two earlier character routes also pin docs/baseline.json and run their existing parallel independent-source geometry witnesses within a one-writer schedule.

A single orchestrator must resolve the uppercase symbolic argv tokens to validated explicit paths, never use a shell, hold a single Blender writer lease across stages, bound disk/time, and verify artifacts/private receipts. PYTHON must have pinned UnityPy 1.25.4, BLENDER must be 5.3, LEGACY50 and LEGACY43 are explicit verified legacy package inputs, source stays unchanged. All outputs (STAGE, ARTIFACT, NATIVE_QA, GEOMETRY_QA, QA_RECEIPT, ACTION_RECEIPT, THUMBNAIL) are newly created in run-owned private staging, not inside source or repo. Keep every asset private until all gates succeed; none becomes READY. Before map verify, copy unchanged exact artifact to a new empty directory as RELOCATED_ARTIFACT and check copied SHA; set HOME=/, XDG_CONFIG_HOME=/.config, XDG_CACHE_HOME=/.cache, XDG_DATA_HOME=/.local/share for its Blender writer, as in the map recipe readme. Existing generalized producer and asset inventory are separate.

This module has no dependency outside Python stdlib, no networking, no process spawning, no full source scan, and no game/player access. Tests use stdlib unittest.
