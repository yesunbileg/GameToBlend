"""The private complete-run journal is distinct from static worker progress."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from game_direct_api.library_complete import CompleteRun


class CompletePhasesTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", {"GDATB_REVIEW_CACHE": ""}))
        private = Path(directory)
        self.run = CompleteRun(private / "Source", private / "native", private / "blender", private)
        self.log = private / "phases.jsonl"

    def events(self):
        return [json.loads(row) for row in self.log.read_bytes().splitlines()]

    def test_started_written_before_work_and_completed_only_after_success(self):
        with self.run.clock("rigs"):
            self.assertTrue(self.log.exists(), "missing in-flight phase marker")
            self.assertEqual(self.events(), [{"phase": "rigs", "status": "started"}])
            self.assertNotIn("rigs", self.run.timings)
        begin, end = self.events()
        self.assertEqual(begin, {"phase": "rigs", "status": "started"})
        self.assertEqual(end, {
            "phase": "rigs", "status": "completed", "seconds": self.run.timings["rigs"],
        })

    def test_scene_failure_is_distinct_and_original_exception_is_preserved(self):
        marker = "private source path (must not reach progress log)"
        failure = ValueError(marker)
        with self.assertRaises(ValueError) as caught:
            with self.run.clock("scenes"):
                raise failure
        self.assertIs(caught.exception, failure)
        self.assertEqual(self.events(), [
            {"phase": "scenes", "status": "started"},
            {
                "phase": "scenes", "status": "failed",
                "seconds": self.run.timings["scenes"], "error_type": "ValueError",
            },
        ])
        self.assertNotIn(marker.encode(), self.log.read_bytes())

    def test_disk_error_while_recording_failure_does_not_replace_original_exception(self):
        failure = ValueError("failed verification")
        with self.assertRaises(ValueError) as caught:
            with self.run.clock("scenes"):
                if self.log.exists():
                    self.log.rename(self.log.with_suffix(".original"))
                self.log.mkdir()
                raise failure
        self.assertIs(caught.exception, failure)
        self.assertTrue(any("phase journal" in note for note in failure.__notes__))
