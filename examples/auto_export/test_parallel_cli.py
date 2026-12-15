"""The actual command's worker bound, without a source or Blender executable."""
from pathlib import Path
import subprocess
import sys
import unittest

CLI = Path(__file__).with_name("auto_export.py")


class WorkerCount(unittest.TestCase):
    def test_worker_option_advertises_bounded_parallelism(self):
        p = subprocess.run([sys.executable, "-B", CLI, "--help"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=10, text=True, check=True)
        self.assertIn("--blender-workers {1,2,3,4}", p.stdout)
        self.assertIn("isolated Blender", p.stdout)


if __name__ == "__main__":
    unittest.main()
