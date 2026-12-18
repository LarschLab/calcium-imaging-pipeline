"""Test the timing check for the rig on the simulated rig."""

import sys
import tempfile
import tkinter as tk
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import check_run_timing  # noqa: E402
import run_files  # noqa: E402
from tests import fake_worker  # noqa: E402

FRAME_SEC = 1 / 60


class TimingCheckTests(unittest.TestCase):
    """Run the check and compute its numbers."""

    def setUp(self):
        """Create an output folder."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output_dir = Path(folder.name) / "timing_check"
        self.output_dir.mkdir()

    def test_plan_is_short_and_fits_the_instructions(self):
        """Two equal blocks, and the instructions name the volumes and triggers of all four runs."""
        plan = check_run_timing.build_check_plan()
        self.assertEqual(len(set(plan.planned_block_frame_counts)), 1)
        self.assertEqual(plan.planned_block_count, 2)
        self.assertLess(plan.total_duration_sec, 200)
        instructions = check_run_timing.describe_check(plan)
        self.assertIn(f"{check_run_timing.compute_block_volumes(plan).total} volumes", instructions)
        self.assertIn("at least 8 acquisitions", instructions)

    def test_late_frames_are_summarized(self):
        """Two frames that are one and two frames too long cost three frames of time."""
        plan = check_run_timing.build_check_plan()
        record = run_files.RunRecord("run1", self.output_dir, self.output_dir, "", n_dropped_frames=2)
        intervals = pd.DataFrame({"frame_interval_sec": [FRAME_SEC] * 998 + [2 * FRAME_SEC, 3 * FRAME_SEC]})
        intervals.to_csv(self.output_dir / "run1_frame_intervals.csv", index=False)
        block_sec = plan.planned_blocks[0].duration_sec * 1.01
        events = {"B0_start": 0, "B0_end": block_sec, "B1_start": 100, "B1_end": 100 + block_sec}
        log = pd.DataFrame({"event": list(events), "timestamp": list(events.values())})
        log.to_csv(self.output_dir / "run1_experiment_log.csv", index=False)
        summary = check_run_timing.summarize_run(record, plan, True)
        self.assertEqual((summary["late_frames"], summary["late_percent"]), (2, 0.2))
        self.assertEqual(summary["late_extra_sec"], 0.05)
        self.assertAlmostEqual(summary["blocks_longer_than_planned_percent"], 1.0)

    def run_check(self, worker):
        """Run the whole check on the simulated rig, in real windows and processes.

        Args:
            worker (callable): What the stimulus process runs.

        Returns:
            TimingCheck: Ended check.
        """
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No display: {error}")
        self.addCleanup(root.destroy)
        root.withdraw()
        plan = check_run_timing.build_check_plan()
        check = check_run_timing.TimingCheck(root, plan, self.output_dir, (worker, worker))
        with patch.object(check_run_timing, "PAUSE_BETWEEN_RUNS_SEC", 0):
            check.start_next_run()
            root.mainloop()
        return check

    def test_whole_check_ends_in_one_zip_file(self):
        """Four complete runs, with and without timeline in mirrored order."""
        check = self.run_check(fake_worker.run_with_frame_times)
        self.assertIsNone(check.error)
        self.assertEqual([row["timeline"] for row in check.summaries], ["yes", "no", "no", "yes"])
        _, zip_path = check_run_timing.save_results(check)
        names = zipfile.ZipFile(zip_path).namelist()
        self.assertIn("summary.csv", names)
        self.assertEqual(sum(name.endswith("_frame_intervals.csv") for name in names), 4)

    def test_failed_run_ends_the_check(self):
        """If the rig does not open, the check stops and says why."""
        check = self.run_check(check_run_timing.run_worker)  # the real worker finds no Arduino
        self.assertEqual(check.summaries, [])
        self.assertIn("not completed", check.error)
        self.assertIn("Run 1", check_run_timing.save_results(check)[0])

    def test_unexpected_error_ends_the_check(self):
        """Missing frame times must not leave the check waiting without a window."""
        check = self.run_check(fake_worker.run_on_fake_rig)
        self.assertIn("FileNotFoundError", check.error)


if __name__ == "__main__":
    unittest.main()
