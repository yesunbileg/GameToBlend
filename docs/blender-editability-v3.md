# V3: can I open this prop and edit it?

A checked static **PREVIEW** is one self-contained Blender file for the named
object. It should open with the object in view, show its authored surface, and
let you edit both the mesh and its material. A panel is not a door assembly;
an editable door is not proof of an opening animation. This check does not
certify a complete prefab, game lighting, runtime state, or **READY**.

## Reproduce the check

Use a disposable copy in a new directory, Blender 5.3 with factory preferences
and script auto-execution disabled. Keep the original and its receipt immutable.

1. **Identify the part.** Start with the reviewed source and color evidence in
   [the offline batch procedure](offline-preview-index.md). Match the build,
   variant, owner, renderer, mesh, assigned materials and texture IDs. Check the
   actual aliases and scope, not just the category or file name. Hold conflicting
   or ambiguous identities even if a previous technical check passed.
2. **Open the relocated copy.** Load its saved UI. The intended object must be
   visible, active and selected. Check the saved Material Preview view, framing,
   upright orientation, expected scale and pivot. Keep overlays on so Edit Mode
   shows edges. Reject linked data, required external files, embedded scripts,
   hidden materials or view-layer material overrides. Check saved metadata for
   private paths, including in compressed files.
3. **Compare the data.** Compare mesh fingerprints before editing: local vertex
   coordinates, loop topology, face material indices, corner normals and UV
   layers. Verify packed image bytes against the receipt, decode the pixels and
   follow the active shader connections to their UV inputs. Check authored tint,
   emission, color space and any required second UV channel. An image in the
   file is not proof that the shader uses it.
4. **Check the first view.** Inspect the surface from the saved direction.
   Look for an empty or edge-on view, backface culling, missing-image pink,
   or white fallback. Compare independent source UV samples with the evaluated
   material. A neutral or dark source is valid when its samples agree; do not
   invent a brighter tint. A CPU render or numeric projection is evidence for
   the view tested, not a claim that the interactive viewport was inspected.
5. **Append, then edit.** Start a separate empty project. Use **File → Append →
   Object**, not Link. Repeat the mesh and material comparisons. Change a vertex
   in Edit Mode, move a UV, edit the connected tint, and move the object. Record
   the changed values, **Save As** a new file, then reopen it with scripts off.
   Verify each edit persisted and the packed images are intact. A transient
   unused Append handle is not a dependency; linked IDs or a required original
   library are failures. Recheck both original file hashes.

For a direct Open → edit claim, also perform the edit round trip on a freshly
opened copy, independently of Append. Record which route was exercised. Never
use an edited test copy as the downloadable asset.

## Evidence and accounting

The Blender adapter's `library_asset.fingerprint` checks geometry, not the
object transform or shader. Check those separately. Use `inspect_material` for
the supported legacy material graph or `material_ready.inspect_typed_object`
for its supported typed counterpart. A disconnected texture, altered tint,
wrong UV channel or hidden object must fail even if the mesh is unchanged.

Bind each result to the exact output SHA-256 and source receipt. Recheck a
changed file, even after a view-only fix. Hold missing or stale evidence; never
combine an old test result with new bytes. Keep QA copies, private paths and
raw source receipts out of the project history.

Report file counts separately from coverage. Count an accepted source mesh ID
once across material variants, placements and collections. Count authored clip
IDs separately from bindings, and scene placements separately from complete
scenes. Use the full pinned source inventory for project-wide denominators, not
a selected batch. A partial collection does not complete its scene.
