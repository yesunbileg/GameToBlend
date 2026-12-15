import hashlib
import tempfile
import unittest
from pathlib import Path

from game_direct_api.baseline import validate_baseline


class BaselineTests(unittest.TestCase):
    def test_changed_digest_and_missing_tool(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"a").write_bytes(b"new")
            manifest={"files":[{"path":"a","sha256":hashlib.sha256(b"old").hexdigest(),"size":3}],"required_tools":["nonexistent-gda-tool-7f0c"]}
            errors=validate_baseline(root,manifest)
            self.assertEqual({e["kind"] for e in errors},{"digest_mismatch","missing_tool"})

    def test_matching_file(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"a").write_bytes(b"abc")
            self.assertEqual(validate_baseline(root,{"files":[{"path":"a","sha256":hashlib.sha256(b"abc").hexdigest(),"size":3}],"required_tools":[]}),[])

    def test_path_escape(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(validate_baseline(Path(d),{"files":[{"path":"../a","sha256":"0"*64,"size":1}],"required_tools":[]})[0]["kind"],"unsafe_path")
