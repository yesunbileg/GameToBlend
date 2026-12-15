from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from preview_routes import ROUTES, choose, plan_preview, validate_pins


def selecting(route, **changes):
    return (route.selector | {"output_scope":"authored-preview"}) | changes


class ExactRouteTest(unittest.TestCase):
    def test_four_exact_distinct_names_never_used_for_selection(self):
        picks=[choose(selecting(x)) for x in ROUTES]
        self.assertEqual({x.name for x in picks},
            {"ruby-springfield","genericman-a","worm-city","trainstation-powerpoles"})
        for x in picks:
            self.assertIsNone(choose(selecting(x,asset_name="convenient alias")))

    def test_source_member_id_payload_or_scope_disagreement_does_not_match(self):
        r=next(x for x in ROUTES if x.name=="worm-city")
        for changed in ({"member":"CAB-not-selected"}, {"path_id":int(r.selector["path_id"])},
            {"source_revision":"0"*40}, {"owner_payload_sha256":"0"*64}, {"output_scope":"production-ready"}):
            with self.subTest(changed=changed):
                self.assertIsNone(choose(selecting(r,**changed)))

    def test_scan_no_profile_has_no_commands(self):
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            r=ROUTES[0]
            admission=plan_preview(selecting(r,path_id="27"),root,root)
            self.assertEqual(admission["status"],"HOLD")
            self.assertEqual(admission["cause"],"NO_EXACT_REVIEWED_ROUTE")
            self.assertNotIn("argv_templates",admission)

    def test_known_match_missing_source_or_recipe_is_hold(self):
        from unittest.mock import patch
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            recipe=root/"recipes"; recipe.mkdir()
            r=replace(ROUTES[0],source_pins=(("src",sha256(b"authored").hexdigest()),),
                recipe_pins=(("code.py",sha256(b"verify").hexdigest()),))
            with patch("preview_routes.ROUTES",(r,)):
                self.assertEqual(plan_preview(selecting(r),root,recipe)["cause"],"SOURCE_FILE_MISSING")
                (root/"src").write_bytes(b"modified")
                self.assertEqual(plan_preview(selecting(r),root,recipe)["cause"],"SOURCE_HASH_MISMATCH")
                (root/"src").write_bytes(b"authored")
                self.assertEqual(plan_preview(selecting(r),root,recipe)["cause"],"RECIPE_FILE_MISSING")
                (recipe/"code.py").write_bytes(b"modified")
                self.assertEqual(plan_preview(selecting(r),root,recipe)["cause"],"RECIPE_HASH_MISMATCH")
                (recipe/"code.py").write_bytes(b"verify")
                result=plan_preview(selecting(r),root,recipe)
                self.assertEqual(result["status"],"PREVIEW_ROUTE_PLAN")
                self.assertFalse(result["verified_output"])
                self.assertFalse(result["runtime_verified"])
                self.assertEqual(result["workspace_policy"]["max_blender_workers"],1)

    def test_malicious_symlink_and_root_traversal_refused(self):
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            (root/"x").write_bytes(b"valid")
            (root/"link").symlink_to(root/"x")
            digest=sha256(b"valid").hexdigest()
            for rel in ("link","../x","/x","./x"):
                with self.subTest(rel=rel):
                    k,_=validate_pins(root,((rel,digest),),"SOURCE")
                    self.assertEqual(k,"SOURCE_UNSAFE_PATH")


if __name__=="__main__":
    unittest.main()
