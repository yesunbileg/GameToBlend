import unittest

from auto_export import plan, failure, validate_outcome


def h(n):
    return f"{n:064x}"


def row(n, render, mat, state="CANDIDATE", tex=4, offset=0):
    return dict(scope="scene_instance", owner_id=h(n), renderer_id=h(render),
                mesh_id=h(2), material_id=h(mat), texture_id=h(tex),
                status=state, scene="Station", offset=offset)


class AutoPlanner(unittest.TestCase):
    def test_exact_visually_distinct_materials_never_merged(self):
        rows = [row(5, 11, 6, offset=2), row(6, 12, 7, offset=1), row(2, 10, 6), row(7, 13, 6, tex=8, offset=3)]
        expected = plan(rows, 4, h(100))
        self.assertEqual(plan(list(reversed(rows)), 4, h(100)), expected)
        self.assertEqual(len(expected), 3)
        picks = {(x["material_id"], x["texture_id"]): x for x in expected}
        group = picks[(h(6),h(4))]
        self.assertEqual((group["owner_id"], group["renderer_id"], group["instances"]), (h(2),h(10),2))

    def test_missing_duplicate_and_empty_denominator_fail(self):
        for rows, n in [([row(2,10,6)],2), ([row(2,10,6),row(2,11,6)],2), ([],0)]:
            with self.assertRaises(ValueError):
                plan(rows, n, h(100))

    def test_hold_rows_are_counted_never_planned_as_previews(self):
        hold = dict(scope="scene_instance",status="HOLD",reason="unsupported variant",
                    owner_id=h(3),scene="Station",offset=1)
        result = plan([hold,row(2,10,6)],2,h(100))
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["instances"],1)

    def test_private_path_never_reaches_result_error_row(self):
        raw = "/tmp/private/a: malformed item"
        tag = failure("verify", RuntimeError(raw))
        self.assertEqual(tag, "verify:RuntimeError")
        self.assertNotIn(raw, tag)

    def test_bad_outcome_refuses_claim_without_blender_verified_preview(self):
        p, = plan([row(2,10,6)],1,h(100))
        with self.assertRaises(ValueError):
            validate_outcome(p, {"variant_id":p["variant_id"],"status":"READY"})
        with self.assertRaises(ValueError):
            validate_outcome(p, {"variant_id":p["variant_id"],"status":"PREVIEW","artifact_sha256":h(5)})
        hold = dict(variant_id=p["variant_id"],status="HOLD",reason="unknown material")
        self.assertEqual(validate_outcome(p,hold),hold)


if __name__ == "__main__":
    unittest.main()
