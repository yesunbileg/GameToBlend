"""Identical index inputs give identical bytes, whatever the interpreter's hash seed."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANNOTATE = """
import json
from gametoblend.indexing import _annotate_entries
entries = [{"id": "a", "status": "HOLD", "reasons": [
    "Panel uses CanvasRenderer", "Missing Unity reference to Mesh", "Clip 'run' has unsupported wrap mode 3",
    "Bone influence count is unsupported", "Mesh needs UV0", "Shader 'Toon' is unmapped",
]}]
print(json.dumps(_annotate_entries(entries)))
"""


def test_diagnostic_counts_do_not_follow_string_hash_order():
    outputs = set()
    for seed in range(6):
        env = {**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONPATH": str(ROOT)}
        result = subprocess.run([sys.executable, "-c", ANNOTATE], env=env, cwd=ROOT,
                                capture_output=True, text=True, check=True)
        outputs.add(result.stdout)
    assert len(outputs) == 1
    counts = json.loads(outputs.pop())
    assert len(counts) == 6 and list(counts) == sorted(counts)
