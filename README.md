# Game Direct API Engine

Local-first, evidence-based discovery and extraction for authorized game assets.
This repository is independent of GameToBlend. It does not modify game inputs,
inject into running games, or bypass access controls.

## CLI

Python 3.11+; Unity operations require UnityPy 1.25.4.

```sh
python3 -m game_direct_api --help
python3 -m game_direct_api trace logs/example.log
python3 -m game_direct_api capture --log logs/trace.log --timeout 30 -- <authorized-command>
python3 -m game_direct_api bank input.bnk
python3 -m game_direct_api verify output/manifest.json
uv run --offline --no-project --with UnityPy==1.25.4 python -m game_direct_api unity-audio /path/to/bundles output/new --pattern 'base*'
uv run --offline --no-project --with UnityPy==1.25.4 python -m game_direct_api inventory /path/to/bundles output/inventory.jsonl --type Mesh --type Material --type Texture2D
python3 -m game_direct_api fetch 'https://approved.example/asset' output/asset --host approved.example --sha256 <expected-digest>
python3 -m unittest discover -s tests -v
```

The CDN client requires an explicit allowlisted host and expected SHA-256.
Upstream repositories are independent reference checkouts, not incorporated
into core history. See docs/upstream-lock.json for revisions and license status.

## Verified initial capabilities

- Read-only Unity object inventory with exact container and path IDs.
- Walking Zombie 2 CBundleFileConfig soundbank extraction: 5 banks, 465 media.
- SHA-256 verification of 470 exported files; 465 media IDs and hashes matched
  the previously extracted originals exactly.
- Live strace file-open capture verified against a controlled local process.
- Four independent OpenWeb Gemini module assignments; extraction agent hit its
  step limit, but its written parser was independently tested.

## Not production complete

No live game session, Unity internal API instrumentation, runtime dependency
graph, automatic discovery of arbitrary CDN endpoints, or general 3D export
has been verified. The Unity adapter is based on the observed game layout,
not a universal extractor. UnityPy's reference checkout contains Git LFS
pointers because git-lfs is unavailable; the installed version was used for
real tests. No third-party game media is stored in Git.
