"""No proprietary inputs: probe the scheduler and the cross-run trust boundary."""
from io import BytesIO
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import auto_export as batch
import export_batch as entry
import parallel_limits as guards
import qa_auto_ledger as qa
from resume import Resume, cache_key
import test_dots_batch as fixture


class Admission(unittest.TestCase):
    def test_disk_clamps_after_census_but_preserves_ram_cpu_and_user_caps(self):
        with patch.object(guards,"_kib",return_value=8192*1024), \
             patch.object(os,"sched_getaffinity",return_value=set(range(8))):
            initial = guards.allocation(4)
            for free, effective in [(1024,4),(1023,3),(800,2),(640,1),(639,1)]:
                result = guards.admit_disk(initial, free << 20)
                self.assertEqual(result["workers_effective"], effective)
                self.assertEqual(result["disk_reserve_bytes"], (512 + 128*effective) << 20)
                self.assertEqual(result["disk_free_at_admission"], free << 20)
                self.assertEqual(result["sampled_aggregate_rss_limit_bytes"],initial["sampled_aggregate_rss_limit_bytes"])
            self.assertEqual(guards.admit_disk(guards.allocation(1), 2 << 30)["workers_effective"],1)
        self.assertEqual(initial["workers_effective"], 4)

    def test_live_ram_can_shrink_or_defer_never_expand(self):
        for free, expected in ((4912,3),(2250,2),(1535,1),(767,0),(0,0)):
            with patch.object(guards,"_kib",return_value=free*1024):
                self.assertEqual(guards.live_slots(3),expected)
        with patch.object(guards,"_kib",return_value=None):
            self.assertEqual(guards.live_slots(3),0)

    def test_actual_residency_clamps_and_never_buys_free_slots(self):
        with patch.object(guards,"_kib",return_value=5300*1024), \
             patch.object(os,"sched_getaffinity",return_value=set(range(8))):
            original=guards.allocation(4)
        for mib,n in ((0,4),(2950,3),(3100,2),(4500,1)):
            self.assertEqual(guards.admit_disk(original,3<<30,native_rss_bytes=mib<<20)["workers_effective"],n)
        with self.assertRaises(OSError):
            guards.admit_disk(original,3<<30,native_rss_bytes=4800<<20)
        for invalid in (-1,False,1.5):
            with self.assertRaises(ValueError):
                guards.admit_disk(original,invalid)

    def test_expanded_worker_budgets_and_user_caps(self):
        def get(*args):
            return entry.budgets(entry.parser().parse_args(args))
        self.assertEqual(get(),(250,1800))
        self.assertEqual(get("--profile","expanded"),(8192,21600))
        self.assertEqual(get("--profile","expanded","--max-mib","1","--max-seconds","2"),(1,2))

    def test_typed_native_request_is_explicit(self):
        w=batch.NativeWorker.__new__(batch.NativeWorker)
        w.seq=0
        w.process=SimpleNamespace(stdin=BytesIO())
        w.line=lambda timeout:dict(seq=w.seq-1,status="HOLD")
        case=dict(owner_id="1"*64,renderer_id="2"*64)
        for typed in (False,True):
            w.job(dict(case,typed_slots=typed),4)
        self.assertEqual(w.process.stdin.getvalue(),batch.encode(case)+batch.encode(dict(case,slots=True)))


class Recovery(unittest.TestCase):
    def test_die_mid_row_and_verify_eligible_prefix(self):
        sample=fixture.DualProof()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        recipe=dict(build=sample.base["build"],blender_version="5.3.1",encoding="PNG",
                    recipe_version="r1",toolchain_sha256=fixture.key(10))
        row=dict(sample.row(),cache_key=cache_key(sample.case,fixture.key(90),recipe))
        ledger=sample.root/"outcome.jsonl"
        producer="""import os,signal,sys
from pathlib import Path
with Path(sys.argv[1]).open('xb') as out:
    out.write(sys.stdin.buffer.read()+b'{"ordinal":1,')
    out.flush()
    os.fsync(out.fileno())
    os.kill(os.getpid(), signal.SIGKILL)
"""
        proc=subprocess.run([sys.executable,"-B","-c",producer,ledger],input=batch.encode(row))
        self.assertEqual(proc.returncode,-signal.SIGKILL)
        original=ledger.read_bytes()
        state=Resume(None,recipe,partial=sample.root)
        target=sample.root/"restored"
        verifier=qa.preview
        with patch.object(qa,"preview",lambda p,q,b,scan:verifier(p,q,b,False)):
            self.assertEqual(state.restore(sample.case,fixture.key(90),target),"hit")
            self.assertEqual(target.read_bytes(),(sample.leaf/"asset.blend").read_bytes())
            self.assertEqual(state.restore(sample.case,fixture.key(91),sample.root/"other"),"miss")
            self.assertEqual(Resume(None,dict(recipe,recipe_version="r2"),partial=sample.root)
                             .restore(sample.case,fixture.key(90),sample.root/"changed"),"miss")
            (sample.leaf/"asset.blend").write_bytes(b"torn")
            self.assertEqual(state.restore(sample.case,fixture.key(90),sample.root/"bad"),"invalid")
        self.assertEqual(ledger.read_bytes(),original)

    def test_partial_and_previous_distinct_fallback(self):
        previous=Resume(None,{},partial=None)
        previous.partial=Resume(None,{})
        with patch.object(previous.partial,"restore",return_value="invalid"), \
             patch.object(previous,"_restore",return_value="hit") as fallback:
            self.assertEqual(previous.restore({},None,None),"hit")
            fallback.assert_called_once()

    def test_private_partial_discovery_skips_sealed_linked_public_roots(self):
        from game_direct_api.static_recovery import find_partial
        with TemporaryDirectory() as name:
            p=Path(name)
            for i in range(5):
                root=p/(str(i)*32)
                root.mkdir(mode=0o700)
                (root/"batch").mkdir(mode=0o700)
                (root/"batch/batch").mkdir(mode=0o700)
                (root/"batch/batch/outcome.jsonl").write_bytes(b'{}\n')
            (p/('2'*32)/"batch/summary.json").write_text("{}")
            (p/('2'*32)/"sealed.sha256").write_text("published")
            (p/('3'*32)).chmod(0o755)
            (p/('5'*32)).symlink_to(p/('1'*32))
            (p/('0'*32)/'batch/batch/outcome.jsonl').unlink()
            self.assertEqual(find_partial(p,exclude_run='4'*32),p/('1'*32)/'batch')

    def test_sealed_worker_before_interrupted_library_is_only_a_hint(self):
        from game_direct_api.static_recovery import find_partial
        with TemporaryDirectory() as name:
            cache=Path(name)
            run=cache/("a"*32)
            for p in (run,run/"batch",run/"batch/batch"):
                p.mkdir(mode=0o700)
            (run/"batch/batch/outcome.jsonl").write_bytes(b'{}\n')
            (run/"batch/summary.json").write_bytes(b'{}')
            self.assertEqual(find_partial(cache,exclude_run="b"*32),run/"batch")
            (run/"sealed.sha256").write_text("already published")
            self.assertIsNone(find_partial(cache,exclude_run="b"*32))

    def test_compact_streams_are_lossless_and_bounded(self):
        from game_direct_api import static_streams as streams
        with TemporaryDirectory() as name:
            p=Path(name)
            path=p/'instances.jsonl'
            with streams.writer(path,compact=True) as out: out.write(b'{"slot":0}\n')
            self.assertEqual(list(streams.records(p,'instances.jsonl')),[{"slot":0}])
            with self.assertRaises(ValueError): list(streams.records(p,'../instances.jsonl'))
            path.write_bytes(b'unsafe')
            with self.assertRaises(ValueError): list(streams.records(p,'instances.jsonl'))
            path.unlink()
            real=streams.physical(path)
            real.write_bytes(real.read_bytes()[:-2])
            with self.assertRaises(ValueError): list(streams.records(p,'instances.jsonl'))

    def test_fail_closed_if_output_overlaps_private_or_public_prior(self):
        with TemporaryDirectory() as name:
            p=Path(name);(p/"source").mkdir();(p/"prior").mkdir()
            with self.assertRaises(ValueError):
                entry.new_run(p/"source",p/"prior/new",None,p/"prior")

    def test_compact_streams_roundtrip_both_planners_and_final_hash_pass(self):
        sample=fixture.DualCensus()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        run=fixture.census.run
        with patch.object(fixture.census,"run",lambda *a,**kw:run(*a,compact=True,**kw)):
            census=sample.fixture()
        base,groups,metadata=qa.census(census)
        self.assertEqual(metadata["metadata_candidates"],1)
        self.assertEqual(set(metadata["census_inputs"]),{"assets.jsonl.gz","instances.jsonl.gz","status.json"})
        self.assertEqual(list(groups.values()),
                         batch.plan(batch.rows(census/"instances.jsonl"),1,base["build"],True))
        self.assertEqual(batch.catalog(census/"assets.jsonl",5),base["counts"])
