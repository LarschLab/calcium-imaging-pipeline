"""Test the volume count for ScanImage: the numbers, the texts and what is saved."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_gui  # noqa: E402
import dots_runner  # noqa: E402
from dots_protocol import (  # noqa: E402
    MODE_CONTINUOUS_SESSION,
    MODE_LOOP_BLOCKS,
    MODE_LOOP_STIMULI,
    BlockVolumes,
    DotsRunPlan,
    PlannedBlock,
    compute_block_volumes,
)

# The standard protocol of the M013 runs: planned block of 911.7 s at 2 volumes per second
STANDARD_BLOCK_SEC = 911.7
STANDARD_BLOCK_VOLUMES = 1824
STANDARD_PAUSE_SEC = 20


def make_plan(
    mode=MODE_LOOP_BLOCKS,
    block_sec=STANDARD_BLOCK_SEC,
    block_volumes=STANDARD_BLOCK_VOLUMES,
    pause_sec=STANDARD_PAUSE_SEC,
):
    """Build a plan with two equal blocks and nothing else.

    Args:
        mode (str): Protocol.
        block_sec (float): Planned block duration.
        block_volumes (int): Volumes that fit into the block.
        pause_sec (float): Pause between the blocks.

    Returns:
        DotsRunPlan: Plan without stimuli.
    """
    blocks = [PlannedBlock(number, [], 0, block_sec, block_sec, block_volumes) for number in range(2)]
    plan = DotsRunPlan(
        mode=mode,
        metadata={"fish_orientation": "top-right"},
        functional_params={"framerate": 2.0},
        stimuli_params={"inter_block_pause_sec": pause_sec},
        runtime={},
        stimuli_catalog=[],
        trials=[],
        planned_blocks=blocks,
        timeline=[],
        total_duration_sec=2 * block_sec + pause_sec,
    )
    return plan


class BlockVolumesTests(unittest.TestCase):
    """The numbers are checked against recorded experiments, not against the code."""

    def test_standard_protocol(self):
        """1824 + 10 = 1834 volumes, and 17.7 s until the next block."""
        for mode in (MODE_LOOP_BLOCKS, MODE_CONTINUOUS_SESSION):
            with self.subTest(mode=mode):
                volumes = compute_block_volumes(make_plan(mode))
                self.assertEqual((volumes.computed, volumes.buffer, volumes.total), (1824, 10, 1834))
                self.assertAlmostEqual(volumes.gap_sec, 17.7, delta=0.1)

    def test_recording_outlasts_the_longest_measured_block(self):
        """The longest of the 23 measured blocks (915.0 s) fits with time to spare."""
        recording_sec = compute_block_volumes(make_plan()).total / 2.0
        self.assertGreaterEqual(recording_sec, 915.0 + 1.5)

    def test_buffer_grows_with_the_block(self):
        """A block twice as long lags twice as much."""
        volumes = compute_block_volumes(make_plan(block_sec=2 * STANDARD_BLOCK_SEC, block_volumes=3647))
        self.assertEqual(volumes.buffer, 16)  # (2 x 2.92 s + 2 s) x 2 volumes/s, rounded up

    def test_short_pause_warns_and_too_short_pause_blocks(self):
        """Below 15 s the text warns; at or below 0 s the run is blocked."""
        # A block lasts 914.6 s and its recording 917.0 s, so a pause must be longer than 2.4 s
        expectations = ((18.0, False, False), (16.0, True, False), (3.0, True, False), (2.0, False, True))
        for pause_sec, is_warning, is_blocked in expectations:
            with self.subTest(pause_sec=pause_sec):
                plan = make_plan(pause_sec=pause_sec)
                _, block_reason = dots_gui.enrich_preview_summary_with_block_planning(plan, "")
                is_warned = bool(dots_gui.warn_short_gap(compute_block_volumes(plan)))
                self.assertEqual(is_warned, is_warning or is_blocked)
                self.assertEqual("still be recording" in (block_reason or ""), is_blocked)

    def test_exact_limits_of_the_gap(self):
        """0 s is already too short, and 15 s is long enough to show no warning."""
        expectations = ((-0.001, True), (0.0, True), (0.001, False))
        for gap_sec, is_blocked in expectations:
            volumes = BlockVolumes(computed=1824, buffer=10, lag_sec=2.9, gap_sec=gap_sec)
            with self.subTest(gap_sec=gap_sec), patch.object(dots_gui, "compute_block_volumes", return_value=volumes):
                _, block_reason = dots_gui.enrich_preview_summary_with_block_planning(make_plan(), "")
                self.assertEqual(block_reason is not None, is_blocked)
        for gap_sec, is_warned in ((14.999, True), (15.0, False), (15.001, False)):
            volumes = BlockVolumes(computed=1824, buffer=10, lag_sec=2.9, gap_sec=gap_sec)
            with self.subTest(gap_sec=gap_sec):
                self.assertEqual(bool(dots_gui.warn_short_gap(volumes)), is_warned)

    def test_texts_show_both_parts_and_the_total(self):
        """Window and checklist show the same numbers."""
        plan = make_plan()
        expected = "1824 (computed) + 10 (buffer) = 1834 volumes"
        self.assertEqual(dots_gui.format_block_volume_count(plan), expected)
        self.assertIn("911.7 s block x 2 volumes/s", dots_gui.explain_block_volumes(plan))
        self.assertIn("18 s before the next block", dots_gui.explain_block_volumes(plan))

    def test_checklist(self):
        """The checklist has the agreed items, and nothing about acquisitions per loop."""
        expected = [
            "Fish is oriented to the top-right alignment marker.",
            "In ScanImage, enter 1824 (computed) + 10 (buffer) = 1834 volumes.",
            "External trigger is armed.",
            "Acquisition is started with Loop, not Grab.",
            "Light-path levers are set.",
            "Fish, stimulus folder and schedule are correct.",
        ]
        self.assertEqual(dots_gui.build_pre_run_checklist_items(make_plan()), expected)

    def test_loop_stimuli_keeps_its_count(self):
        """Loop Stimuli triggers ScanImage for every stimulus, so it gets no buffer."""
        plan = make_plan(MODE_LOOP_STIMULI)
        self.assertIsNone(compute_block_volumes(plan))
        self.assertEqual(dots_gui.format_block_volume_count(plan), "1824 volumes")
        self.assertNotIn("scanimage_volumes_total", dict(dots_runner.build_metadata_rows(plan, "complete")))

    def test_numbers_are_saved(self):
        """Computed, buffer and total are in the metadata."""
        metadata = dict(dots_runner.build_metadata_rows(make_plan(), "complete"))
        saved = [metadata[f"scanimage_volumes_{part}"] for part in ("computed", "buffer", "total")]
        self.assertEqual(saved, [1824, 10, 1834])


if __name__ == "__main__":
    unittest.main()
