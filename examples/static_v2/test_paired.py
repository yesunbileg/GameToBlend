import unittest

from paired_benchmark import distribution,sequence,validate


class Paired(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        for r,n in sequence():
            for warm in (False,True):
                dt=r+(10 if warm else 20)
                self.rows.append(dict(workers=n,round_id=r,pass_id=r if warm else 0,assets=4,
                            cache_hits=4 if warm else 0,semantics_sha256="d"*64,elapsed_seconds=dt,
                            first_verified_seconds=3.,assets_per_second=4/dt,peak_rss_bytes=120,
                            observed_workers=n,observed_children=n,aggregate_rss_cap=3<<30,
                            free_disk_required=1<<30,blend_bytes=5,disk_bytes=6,
                            trace_sha256="a"*64,outcome_sha256="b"*64))

    def test_every_size_and_phase_ten_times(self):
        self.assertEqual(sequence()[:6],[(1,1),(1,3),(1,4),(2,3),(2,4),(2,1)])
        validate(self.rows)
        summary=distribution(self.rows)
        self.assertEqual(set(summary),{"1","3","4"})
        for trial in summary.values():
            self.assertEqual(trial["cold"]["elapsed_seconds"],dict(median=25.5,p95=30,max=30))
            self.assertEqual(trial["warm"]["elapsed_seconds"],dict(median=15.5,p95=20,max=20))

    def test_different_job_sets_reuse_failures_and_truncated_samples_rejected(self):
        for faulty in (self.rows[:-1],self.rows[::-1],[*self.rows,self.rows[-1]]):
            with self.assertRaises(ValueError): validate(faulty)
        for k,v in (("pass_id",9),("round_id",True),("observed_workers",1),("cache_hits",3),
                    ("semantics_sha256","c"*64),("elapsed_seconds",float("nan")),
                    ("trace_sha256","wrong"),("peak_rss_bytes",4<<30),("disk_bytes",0)):
            with self.subTest(field=k),self.assertRaises(ValueError):
                validate([*self.rows[:-1],dict(self.rows[-1],**{k:v})])
