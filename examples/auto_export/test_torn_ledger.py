"""A torn/short outcome append cannot seal a GDATB publication."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from test_pool_export import PoolFixture


class LedgerWriteFault:
    def __init__(self, file, mode):
        self.file = file
        self.mode = mode
        self.calls = 0

    def __enter__(self):
        self.file.__enter__()
        return self

    def __exit__(self, *exc):
        return self.file.__exit__(*exc)

    def __getattr__(self, field):
        return getattr(self.file, field)

    def write(self, record):
        self.calls += 1
        if self.calls != 1:
            return self.file.write(record)
        size = self.file.write(record[:24])
        self.file.flush()
        if self.mode == "raise":
            raise OSError("owned synthetic prefix-only journal write")
        return size


class TornLedger(unittest.TestCase):
    def test_cannot_seal_or_publish_after_failed_outcome_append(self):
        for mode in ("raise", "short"):
            with self.subTest(mode=mode):
                self.no_false_seal(mode)

    def no_false_seal(self, mode):
        with TemporaryDirectory(prefix="outcome-fault-fixture-") as path:
            fixture = PoolFixture(path, 2)
            target = fixture.output/"outcome.jsonl"
            ordinary_open = Path.open
            intercepted = []

            def fault(self, *args, **kwargs):
                file = ordinary_open(self, *args, **kwargs)
                if self == target and args and args[0] == "xb":
                    wrapped = LedgerWriteFault(file, mode)
                    intercepted.append(wrapped)
                    return wrapped
                return file

            with patch.object(Path, "open", new=fault):
                try:
                    fixture.schedule(2)
                except Exception:
                    # Error type can vary; verify the publication side effects.
                    pass
            self.assertEqual(len(intercepted),1,"append fault did not reach the real output writer")
            self.assertGreaterEqual(intercepted[0].calls,1)
            self.assertFalse((fixture.output/"summary.json").exists(), "the corrupted ledger was falsely sealed")
            self.assertEqual(intercepted[0].calls,1,"continued to journal onto a poisoned outcome ledger")
            self.assertFalse(list((fixture.output/"PREVIEW").iterdir()),"published without a valid terminal row")


if __name__=="__main__":
    unittest.main()
