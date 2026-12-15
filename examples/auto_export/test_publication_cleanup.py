"""Candidate seal remains truthful under transient scratch cleanup failure."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import auto_export as batch
from test_pool_export import PoolFixture


class PublicationCustody(unittest.TestCase):
    def test_temp_cleanup_error_cannot_leave_unjournaled_preview(self):
        with TemporaryDirectory() as t:
            f = PoolFixture(t, 3)
            cleanup_seen = []
            real_rmtree = batch.shutil.rmtree

            def remove(path, *args, **kwargs):
                p = Path(path)
                if p.parent == f.output and p.name.startswith(".verify-") and not cleanup_seen:
                    cleanup_seen.append(p.name)
                    raise OSError("fixture injected staging cleanup failure")
                return real_rmtree(path, *args, **kwargs)

            with patch.object(batch.shutil, "rmtree", remove):
                try:
                    f.schedule(capacity=2)
                except (OSError, ValueError):
                    # A diagnosed partial run is allowed, orphan publication isn't.
                    pass
            self.assertEqual(len(cleanup_seen), 1)
            ledger = list(batch.rows(f.output / "outcome.jsonl"))
            previews = {row["variant_id"] for row in ledger if row["status"] == "PREVIEW"}
            published = {p.name for p in (f.output / "PREVIEW").iterdir()}
            self.assertEqual(published, previews, "a PREVIEW was published without its valid ledger row")


if __name__ == "__main__":
    unittest.main()
