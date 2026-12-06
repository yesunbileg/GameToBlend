"""Exercise near-axis rest bind and evaluated native skin in the real Blender worker."""
import subprocess
from pathlib import Path


def test_near_axis_bind_pose_and_skin_match_after_reopen_and_append(tmp_path, required_blender):
    probe = Path(__file__).with_name("probe_bind_precision.py")
    result = subprocess.run(
        [str(required_blender), "-b", "--disable-autoexec", "--factory-startup", "-t", "1",
         "--python-exit-code", "55", "--python", str(probe), "--", str(tmp_path)],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for stage in ("constructed", "reopened", "appended"):
        assert f"{stage}: pose 1" in result.stdout
