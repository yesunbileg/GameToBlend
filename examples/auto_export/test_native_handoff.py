"""Independent synthetic regressions for native-to-Blender packet custody."""
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import auto_export as batch
from test_pool_export import PoolFixture


class StrictOrdinals(unittest.TestCase):
    def test_bool_or_float_are_not_native_ordinals(self):
        for answer in (False, 0.0, True, 1.0, "0", None):
            w = batch.NativeWorker.__new__(batch.NativeWorker)
            w.process = SimpleNamespace(stdin=BytesIO())
            w.seq = int(answer) if type(answer) in (bool, float) else 0
            w.line = lambda timeout: {"seq": answer, "status": "HOLD", "reason": "fixture"}
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                w.job({"owner_id": "a" * 64, "renderer_id": "b" * 64}, 0.5)

    def test_exact_integer_ack_writes_one_request(self):
        w = batch.NativeWorker.__new__(batch.NativeWorker)
        w.process = SimpleNamespace(stdin=BytesIO())
        w.seq = 0
        reply = {"seq": 0, "status": "HOLD", "reason": "fixture"}
        w.line = lambda timeout: reply
        case = {"owner_id": "a" * 64, "renderer_id": "b" * 64}
        self.assertEqual(w.job(case, 0.5), (0, reply))
        self.assertEqual(w.process.stdin.getvalue(), batch.encode(case))


class NativeInterruption(unittest.TestCase):
    def test_eof_keeps_two_acknowledged_packets_without_reindex(self):
        with TemporaryDirectory() as scratch:
            f = PoolFixture(scratch, 6)
            disconnected = Event()
            producer = get_ident()
            cleanup_at_close = []

            @contextmanager
            def one_index(binary, source, work, log):
                f.native_started += 1
                self.assertEqual(f.native_started, 1, "a second expensive index was launched")
                self.assertEqual(work.resolve(), f.output / "packets")
                self.assertFalse(any(work.iterdir()), "worker reused packet scratch")

                class Index:
                    seq = 0

                    def line(self, timeout):
                        return dict(status="INDEX_READY", build=f.build, verified_sources=1)

                    def job(self, case, timeout):
                        if producer != get_ident():
                            raise AssertionError("Blender slot controls the serial native pipe")
                        n, variant = self.seq, case["variant_id"]
                        self.seq += 1
                        f.requests.append(variant)
                        p = work / f"{n:06d}"
                        p.mkdir()
                        (p / "fixture.packet").write_text(variant)
                        if n == 2:
                            disconnected.set()
                            raise EOFError("fixture stopped before acknowledging third packet")
                        return n, dict(seq=n, status="STATIC_INPUT", variant_id=variant)

                try:
                    yield Index()
                finally:
                    # The failed child may still be writing; no deletion of
                    # its packet is allowed before close/kill has completed.
                    cleanup_at_close.append((work / "000002" / "fixture.packet").is_file())

            fixture_verify = f.fake_verify({}, False)

            def verify(blender, case, reply, packet, final, temp, log, deadline, observe=None):
                if not disconnected.wait(4):
                    raise AssertionError("catalog feeder waited for slot instead of filling pool")
                return fixture_verify(blender, case, reply, packet, final, temp, log, deadline, observe=observe)

            limits = {"workers_requested": 3, "workers_effective": 3, "disk_reserve_bytes": 0,
                      "sampled_aggregate_rss_limit_bytes": 8 << 30}
            with (
                patch.object(batch, "allocation", return_value=limits),
                patch.object(batch, "native", one_index),
                patch.object(batch, "verify_build", verify),
            ):
                report = batch.export_all(binary=f.engine, blender=f.engine, source=f.source,
                                          census=f.census, output=f.output, max_mib=8,
                                          max_jobs=len(f.cases), max_seconds=20, blender_workers=3)
            ledger = list(batch.rows(f.output / "outcome.jsonl"))
            f.verify_paths(ledger)
            self.assertEqual(report["statuses"], {"PREVIEW": 2, "ERROR": 4})
            self.assertEqual(report["parallel"]["verified_native_indexes"], 1)
            self.assertEqual(report["attempted"], 3)
            self.assertEqual(f.requests, f.ids[:3])
            self.assertEqual(cleanup_at_close, [True])
            self.assertEqual([row["attempted"] for row in ledger], [True] * 3 + [False] * 3)
            self.assertEqual([row["status"] for row in ledger], ["PREVIEW"] * 2 + ["ERROR"] * 4)
            self.assertFalse(any((Path(f.output) / "packets").iterdir()))


if __name__ == "__main__":
    unittest.main()
