"""Mandatory evidence for a repeatable, scoped end-to-end comparison."""

import unittest

from examples.creator_library.benchmark import summarize


class Benchmark(unittest.TestCase):
    def test_cold_not_included_in_warm_percentiles(self):
        trials = [
            dict(
                index=i,
                cache_hits=int(i > 0),
                first_verified_seconds=0.5,
                wall_seconds=100 if i == 0 else i,
                worker_peak_bytes=7,
                run_bytes=32,
                blend_bytes=18,
                files=1,
                scope="c" * 64,
                rechecks=1,
            )
            for i in range(11)
        ]
        r = summarize(trials)
        self.assertEqual(r["cold"]["wall_seconds"], 100)
        self.assertEqual(r["warm"]["median_seconds"], 5.5)
        self.assertEqual(r["warm"]["p95_seconds"], 10)
        for key, bad in (
            ("cache_hits", 0),
            ("files", 0),
            ("scope", "f" * 64),
            ("rechecks", 0),
            ("wall_seconds", float("inf")),
            ("first_verified_seconds", 101),
        ):
            with self.subTest(field=key), self.assertRaises(ValueError):
                summarize(trials[:-1] + [dict(trials[-1], **{key: bad})])
        with self.assertRaises(ValueError):
            summarize(trials[:-1])
