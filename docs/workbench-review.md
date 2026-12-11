# Source evidence review

These commands inspect evidence produced from authorized inputs and never convert
an asset, modify an original ledger, promote a HOLD, or certify Unity runtime
behavior. Write each report to a new file. Obtain input SHA-256 pins independently
from the archives or JSON being checked.

| Command (run with `python -m`) | Purpose |
| --- | --- |
| `gametoblend.source_use_queue` | Compare a HOLD CSV with a pinned typed source-use audit. Set the expected ordinary and streamed bundle counts for your input. |
| `gametoblend.visual_hold_queue` | Rank unresolved material assignments by exact renderer, mesh and owner witnesses. |
| `gametoblend.visual_hold_overlay` | Reapply explicit review markers to an existing pinned routing snapshot. A changed reason resurfaces rather than being skipped. |
| `gametoblend.visual_hold_frontier` | Shortlist ordinary groups and distinguish them from scene-level unions. A group is not proof of an active authored assembly. |
| `gametoblend.visual_frontier_existing` | Look for matching exact artifact bytes in a local native catalog, with a root allowlist. |
| `gametoblend.historic_color_archive` | Verify selected ordinary root IDs against a historical crosswalk and member hashes without extracting the archive. |

For example:

```sh
python -m gametoblend.visual_hold_frontier \
  --queue routing.json --queue-sha256 "$ROUTING_SHA256" --output frontier.json
```

Use `--help` on each command for required evidence paths. A texture pointer, an
archive match, or a shared mesh does not establish material correctness. Reopen
the specific Blender artifact and validate its source identity and visual scope
before using it as a substitute.
