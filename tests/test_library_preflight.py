from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from game_direct_api import library


class LibraryPreflightTest(unittest.TestCase):
    def test_new_build_on_undersized_disk_does_not_index_or_create_staging(self):
        for complete in (False, True):
            with self.subTest(complete=complete), TemporaryDirectory() as path:
                root = Path(path)
                source = root / "source"
                output = root / "delivery"
                source.mkdir()
                with (patch.object(library.shutil, "disk_usage",
                                   return_value=SimpleNamespace(free=639 << 20)),
                      patch.object(library, "verify_source") as verify):
                    with self.assertRaisesRegex(OSError, r"639 MiB available.*640 MiB"):
                        library.build(source, output, workers=1, complete=complete)
                verify.assert_not_called()
                self.assertEqual(sorted(root.iterdir()), [source])
