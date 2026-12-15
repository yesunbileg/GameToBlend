"""Offline verifier tests for valid and invalid measured-process evidence."""
import unittest
from verify_parallel import intervals, overlap, resource, failure_isolation, verify_lifetime, verify_runtime_limits

BUILD="ab"*32
INDEX=dict(event="INDEX_READY",build=BUILD,verified_sources=77,time_ns=10,pid=777)

def row(a,b,pid,j,stage="build",code=0):
    return [dict(event="start",time_ns=a,pid=pid,ordinal=j,stage=stage),
            dict(event="end",time_ns=b,pid=pid,ordinal=j,stage=stage,returncode=code)]

def read(tr):
    return intervals(tr,BUILD,77,{0,1,2,3})[1]

class TraceQA(unittest.TestCase):
    def test_actual_overlapping_children_exact_half_open(self):
        x=overlap(read([INDEX]+row(15,35,871,0)+row(25,45,872,1)+row(45,46,873,2)))
        self.assertEqual((x["peak_blender_children"],x["observed_overlapping_blender_ns"],x["observed_nonidle_blender_ns"],
                          x["blender_child_lifetime_sum_ns"]),(2,10,31,41))

    def test_touching_not_parallel(self):
        x=overlap(read([INDEX]+row(15,30,871,0)+row(30,45,872,1)))
        self.assertEqual((x["peak_blender_children"],x["observed_overlapping_blender_ns"]),(1,0))

    def test_queue_overlap_irrelevant(self):
        w=[INDEX,dict(event="queued",time_ns=11,ordinal=0),dict(event="queued",time_ns=12,ordinal=1)]
        x=overlap(read(w+row(15,30,871,0)+row(31,45,872,1)))
        self.assertEqual(x["peak_blender_children"],1)

    def test_premature_child(self):
        with self.assertRaisesRegex(ValueError,"child before"):
            read([INDEX]+row(5,30,871,0))

    def test_displaced_pinned_index_or_duplicate_index(self):
        for trace in ([dict(INDEX,build="cd"*32)], [INDEX,dict(INDEX,pid=333,time_ns=15)]):
            with self.subTest(trace=trace):
                with self.assertRaisesRegex(ValueError,"resident.*index"):
                    read(trace)

    def test_missing_end(self):
        with self.assertRaisesRegex(ValueError,"unpaired"):
            read([INDEX]+row(15,25,871,0)[:1])

    def test_duplicate_child_or_variant_self_overlap_rejected(self):
        for case in ((871,1),(873,0)):
            with self.subTest(case=case):
                with self.assertRaisesRegex(ValueError,"overlapping its own"):
                    read([INDEX]+row(15,35,871,0)+row(31,45,*case,stage="rgb"))

    def test_resource_caps_guard(self):
        x=overlap(read([INDEX]+row(15,35,871,0)+row(31,45,872,1)))
        with self.assertRaisesRegex(ValueError,"caps"):
            resource(dict(workers_requested=1,workers_effective=1,threads_per_child=1),x)

    def test_resource_exact_reported_child_peak_and_no_nonfinite(self):
        x=overlap(read([INDEX]+row(15,35,871,0)+row(31,45,872,1)))
        a=dict(workers_requested=2,workers_effective=2,threads_per_child=1)
        for metric, why in ((dict(peak_blender_children=1),"swept peak"),
                            (dict(peak_rss_kib=float("nan")),"invalid resource telemetry")):
            with self.subTest(metric=metric):
                with self.assertRaisesRegex(ValueError,why):resource(a|metric,x)
        self.assertEqual(resource(a|dict(peak_blender_children=2,peak_rss_kib=48_000),x)["peak_rss_kib"],48000)

    def test_exact_index_lifetime_and_one_renderer_thread(self):
        e=row(16,30,800,0)
        e[0].update(event="BLENDER_START",threads=1)
        e[1]["event"]="BLENDER_END"
        events=[dict(event="INDEX_START",time_ns=1,pid=777),INDEX,*e,dict(event="INDEX_END",time_ns=31,pid=777)]
        hist=read(events)
        self.assertEqual(verify_lifetime(events,(10,777),hist),31)
        e[0]["threads"]=2
        with self.assertRaisesRegex(ValueError,"renderer threads"):verify_lifetime(events,(10,777),hist)
        e[0]["threads"]=1
        events[-1]["pid"]=666
        with self.assertRaisesRegex(ValueError,"native lifetime"):verify_lifetime(events,(10,777),hist)

    def test_real_live_polling_cannot_contradict_interval_caps(self):
        m=1<<20
        a=dict(verified_native_indexes=1,peak_pending_items=3,affinity_cpus=9,
               available_mib_at_start=6004,workers_effective=3,workers_requested=3,disk_reserve_bytes=(512+128*3)*m,
               max_packet_bytes=64*m,blender_file_limit_bytes=64*m,blender_as_limit_bytes=4096*m,
               sampled_aggregate_rss_limit_bytes=5120*m,sampled_child_rss_limit_bytes=1280*m,rss_poll_interval_ms=50,
               rss_samples=10,sampled_peak_rss_bytes=700*m,resource_limit_kills=0,
               sampled_peak_live_blender_children=3,rss_samples_with_multiple_live=7)
        mpeak={"peak_blender_children":3}
        verify_runtime_limits(a,mpeak,[])
        for patch,ex in ((dict(peak_pending_items=4),"pending"),(dict(sampled_peak_live_blender_children=4),"live count"),
                         (dict(rss_samples_with_multiple_live=0),"metrics contradict"),
                         (dict(sampled_peak_rss_bytes=5500*m),"aggregate threshold")):
            with self.subTest(patch=patch):
                with self.assertRaisesRegex(ValueError,ex):verify_runtime_limits(a|patch,mpeak,[])

    def test_failure_then_genuinely_later_job(self):
        x=read([INDEX]+row(15,25,871,0,code=42)+row(21,34,872,1)+row(30,45,873,2))
        outcomes={"q":dict(ordinal=0,status="ERROR"),"r":dict(ordinal=1,status="PREVIEW"),"s":dict(ordinal=2,status="PREVIEW")}
        self.assertEqual(failure_isolation(x,outcomes),[(0,2)])

    def test_already_started_survivor_not_a_later_job(self):
        x=read([INDEX]+row(16,29,871,0,code=42)+row(25,34,872,1)+row(35,50,875,1,stage="rgb"))
        with self.assertRaisesRegex(ValueError,"entirely later"):
            failure_isolation(x,{"q":dict(ordinal=0,status="ERROR"),"r":dict(ordinal=1,status="PREVIEW")})

if __name__=="__main__":unittest.main(verbosity=2)
