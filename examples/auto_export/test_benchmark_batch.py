import unittest
from unittest.mock import patch

from benchmark_batch import aggregate, select


class EqualBoundedBenchmark(unittest.TestCase):
    def setUp(self):
        self.groups = {str(x): {"mesh_id":x} for x in (7,6,5,4,3,2,1,0)}
        for i in (1,4,6,7):
            self.groups[str(i)]["emission_texture_id"] = "second"
        self.rows = [dict(workers=n, pass_id=i, assets=4, cache_hits=4 if i else 0,
                          semantics_sha256="e"*64, elapsed_seconds=i+1., assets_per_second=4/(i+1.),
                          first_verified_seconds=0.5, peak_rss_bytes=750, disk_bytes=99, blend_bytes=45,
                          observed_workers=n, observed_children=n, aggregate_rss_cap=3 << 30,
                          free_disk_required=1 << 30)
                     for n in (1,3,4) for i in range(11)]

    def test_frozen_inputs_omit_only_closed_index_reservation(self):
        import parallel_limits as caps
        with patch.object(caps, "_kib", return_value=4352*1024), \
                patch.object(caps.os, "sched_getaffinity", return_value=set(range(4))):
            live = caps.allocation(4)
            panel = caps.frozen_packet_allocation(4)
        self.assertEqual((live["workers_effective"],panel["workers_effective"]), (3,4))
        self.assertEqual(panel["disk_reserve_bytes"], 1024 * caps.MIB)
        for key in ("sampled_child_rss_limit_bytes","sampled_aggregate_rss_limit_bytes",
                    "blender_as_limit_bytes","blender_file_limit_bytes","threads_per_child",
                    "max_packet_bytes","rss_poll_interval_ms"):
            self.assertEqual(live[key],panel[key])
        with patch.object(caps, "_kib", return_value=1750*1024), self.assertRaises(OSError):
            caps.frozen_packet_allocation(1)

    def test_measured_slots_get_identical_ram_and_disk_caps(self):
        import parallel_limits as caps
        import benchmark_batch as bench
        with patch.object(caps, "_kib", side_effect=[i*1024 for i in (4512,4800,4177,3940)]), \
                patch.object(caps.os, "sched_getaffinity", return_value=set(range(6))):
            for n in (1, 3, 4):
                limits = bench.panel_limits(n)
                self.assertEqual(limits["workers_effective"],n)
                self.assertEqual(limits["sampled_aggregate_rss_limit_bytes"],3 << 30)
                self.assertEqual(limits["disk_reserve_bytes"],1 << 30)
            with self.assertRaises(ValueError):
                bench.panel_limits(1)  # even 1 cannot compare if 4 would be refused

    def test_same_two_of_each_profile_in_declaration_independent_order(self):
        self.assertEqual(select(self.groups), ["0","1","2","4"])
        with self.assertRaises(ValueError):
            select({"0":{},"1":{},"2":{},"3":{}})

    def test_warm_p95_excludes_cold_and_records_slowest_of_ten(self):
        self.assertEqual(aggregate(self.rows)["4"]["cold"]["elapsed_seconds"],1.)
        self.assertEqual(aggregate(self.rows)["4"]["warm"]["elapsed_seconds"],
                         {"median":6.5,"p95":11.0,"max":11.0})

    def test_incomplete_failed_incomparable_or_unconfirmed_repetitions_rejected(self):
        with self.assertRaises(ValueError):
            aggregate(self.rows[:-1])
        for key, value in (("semantics_sha256","d"*64),("observed_workers",1),("pass_id",9),
                           ("cache_hits",3),("workers",3),("elapsed_seconds",float("nan")),
                           ("observed_children",3),("first_verified_seconds",12.),
                           ("assets_per_second",42.),("blend_bytes",101),("peak_rss_bytes",True),
                           ("free_disk_required",49),("aggregate_rss_cap",50)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                aggregate(self.rows[:-1]+[dict(self.rows[-1],**{key:value})])
