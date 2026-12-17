"""Test what the window says while an experiment runs, and that it stays in step with the projector."""

import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_gui  # noqa: E402
import dots_runner  # noqa: E402
from dots_protocol import MODE_CHOICES, MODE_LOOP_BLOCKS, MODE_LOOP_STIMULI  # noqa: E402
from run_progress import RunTracker, compute_event_times, format_clock_time  # noqa: E402
from run_window import RunWindow, build_run_segments  # noqa: E402
from tests import dots_reference  # noqa: E402

START_UNIX_SEC = 1_797_500_000.0
PAUSE_BEFORE_SEC = 12.5
PAUSE_AFTER_SEC = 7.5
BLOCK_PAUSE_SEC = 20


def record_events(plan):
    """Run a mock experiment, which advances its clock exactly as planned.

    Args:
        plan (DotsRunPlan): Mock plan.

    Returns:
        tuple[list[dict], list[dict]]: Reported progress, and the events with their times.
    """
    progress = []
    record = dots_runner.prepare_run(plan)
    rigs = []
    real_event_log = dots_runner.EventLog

    def keep_log(*args):
        """Create the event log and keep it.

        Args:
            *args (object): Arguments of `dots_runner.EventLog`.

        Returns:
            dots_runner.EventLog: The log.
        """
        rigs.append(real_event_log(*args))
        return rigs[0]

    with patch.object(dots_runner, "EventLog", keep_log):
        dots_runner.present_run(plan, record, on_progress=progress.append)
    return progress, rigs[0].run_events


class TrackerTests(unittest.TestCase):
    """Follow real plans."""

    def setUp(self):
        """Use pauses that are long enough to look into."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output_root = Path(folder.name)
        pauses = {
            "pre_stim_pause_sec": PAUSE_BEFORE_SEC,
            "post_stim_pause_sec": PAUSE_AFTER_SEC,
            "inter_block_pause_sec": BLOCK_PAUSE_SEC,
        }
        patcher = patch.dict(dots_reference.TEST_PAUSES, pauses)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build_plan(self, mode):
        """Build a mock plan.

        Args:
            mode (str): Protocol.

        Returns:
            DotsRunPlan: Plan with the pauses of this test.
        """
        return dots_reference.build_reference_plan(mode, self.output_root / mode, True)

    def report(self, tracker, event, unix_sec, block_num=0):
        """Report an event to the tracker.

        Args:
            tracker (RunTracker): Tracker to update.
            event (str): Event name.
            unix_sec (float): Real time of the event.
            block_num (int): Current block.
        """
        tracker.update(
            {"event": event, "unix_sec": unix_sec, "block_num": block_num, "block_start_unix_sec": START_UNIX_SEC}
        )

    def test_planned_times_agree_with_the_runner(self):
        """Every event that the runner reports has the time at which a mock run reaches it."""
        for mode in MODE_CHOICES:
            with self.subTest(mode=mode):
                plan = self.build_plan(mode)
                event_times = compute_event_times(plan)
                _, events = record_events(plan)
                planned = [event for event in events if "loom_start" not in event["event"]]
                self.assertGreater(len(planned), 10)
                for event in planned:
                    self.assertAlmostEqual(event_times[event["event"]], event["timestamp"], places=5, msg=event["event"])

    def test_every_event_starts_the_right_phase(self):
        """Right after its event, the window shows the pause or stimulus that has started."""
        expected_titles = {"interblock": "Pause between blocks", "prestim": "Pause", "poststim": "Pause"}
        for mode in MODE_CHOICES:
            plan = self.build_plan(mode)
            tracker = RunTracker(plan)
            for progress in record_events(plan)[0]:
                tracker.update(progress)
                title = tracker.compute_state(progress["unix_sec"]).title
                name = progress["event"].split("_", 1)[1]
                expected = next((text for start, text in expected_titles.items() if name.startswith(start)), None)
                if name.startswith("stim") and "loom_start" not in name:
                    expected = "Stimulus on"
                if expected is not None:
                    with self.subTest(mode=mode, event=progress["event"]):
                        self.assertEqual(title, expected)

    def test_baseline_and_pause_between_blocks(self):
        """Block 0 has no stimuli; the pause after it counts down to the next block."""
        plan = self.build_plan(MODE_LOOP_BLOCKS)
        tracker = RunTracker(plan)
        self.report(tracker, "B0_start", START_UNIX_SEC)
        state = tracker.compute_state(START_UNIX_SEC)
        self.assertEqual((state.title, state.detail), ("Baseline, no stimulus", "Block 0, baseline"))
        self.assertAlmostEqual(state.countdown_sec, plan.planned_blocks[0].duration_sec)
        self.report(tracker, "B0_interblock_pause", START_UNIX_SEC)
        state = tracker.compute_state(START_UNIX_SEC + 5)
        self.assertEqual((state.title, state.caption), ("Pause between blocks", "block 1 in"))
        self.assertAlmostEqual(state.countdown_sec, BLOCK_PAUSE_SEC - 5, delta=0.1)

    def test_pauses_count_down_to_the_next_stimulus(self):
        """The pause after a stimulus includes the pause before the next one."""
        plan = self.build_plan(MODE_LOOP_BLOCKS)
        tracker = RunTracker(plan)
        last_index = plan.planned_blocks[1].trial_indices[-1]
        self.report(tracker, "B1_poststim0_pause", START_UNIX_SEC, block_num=1)
        state = tracker.compute_state(START_UNIX_SEC)
        self.assertEqual(state.caption, "next stimulus in")
        self.assertAlmostEqual(state.countdown_sec, PAUSE_AFTER_SEC + PAUSE_BEFORE_SEC, places=3)
        self.report(tracker, f"B1_poststim{last_index}_pause", START_UNIX_SEC, block_num=1)
        state = tracker.compute_state(START_UNIX_SEC)
        self.assertEqual(state.caption, "block ends in")
        self.assertAlmostEqual(state.countdown_sec, PAUSE_AFTER_SEC, places=3)

    def test_stimulus_number_counts_within_the_block(self):
        """Each block starts again at stimulus 1."""
        plan = self.build_plan(MODE_LOOP_BLOCKS)
        tracker = RunTracker(plan)
        block = plan.planned_blocks[2]
        trial = plan.trials[block.trial_indices[0]]
        event = f"B2_stim{trial.trial_index}_{trial.stimulus_name}"
        self.report(tracker, event, START_UNIX_SEC, block_num=2)
        detail = tracker.compute_state(START_UNIX_SEC).detail
        last_block = plan.planned_blocks[-1].block_num
        expected = f"Block 2 of {last_block}, stimulus 1 of {len(block.trial_indices)}: {trial.stimulus_name}"
        self.assertEqual(detail, expected)

    def test_late_projector_holds_the_display(self):
        """The window never runs ahead: it waits for the report, then continues from its real time."""
        plan = self.build_plan(MODE_LOOP_BLOCKS)
        tracker = RunTracker(plan)
        baseline_sec = plan.planned_blocks[0].duration_sec
        self.report(tracker, "B0_start", START_UNIX_SEC)
        state = tracker.compute_state(START_UNIX_SEC + baseline_sec + 60)
        self.assertEqual((state.title, round(state.countdown_sec, 3)), ("Baseline, no stimulus", 0))
        self.report(tracker, "B0_interblock_pause", START_UNIX_SEC + baseline_sec + 61)
        state = tracker.compute_state(START_UNIX_SEC + baseline_sec + 62)
        self.assertEqual(state.title, "Pause between blocks")
        self.assertAlmostEqual(state.elapsed_sec, baseline_sec + 1, delta=0.01)

    def test_any_single_report_is_enough(self):
        """The window reads only the latest report. It must be right without having seen the ones before."""
        for mode in MODE_CHOICES:
            plan = self.build_plan(mode)
            follower = RunTracker(plan)
            progress_reports, events = record_events(plan)
            n_looms = sum("loom_start" in event["event"] for event in events)
            self.assertEqual(n_looms > 0, mode == MODE_LOOP_STIMULI)
            self.assertEqual(len(progress_reports), len(events) - n_looms)
            for progress in progress_reports:
                follower.update(progress)
                newcomer = RunTracker(plan)
                newcomer.update(progress)
                with self.subTest(mode=mode, event=progress["event"]):
                    unix_sec = progress["unix_sec"]
                    self.assertEqual(newcomer.compute_state(unix_sec), follower.compute_state(unix_sec))
                    self.assertEqual(newcomer.describe_trigger(), follower.describe_trigger())

    def test_trigger_text(self):
        """Block 1 is the second recording, because the baseline is the first."""
        tracker = RunTracker(self.build_plan(MODE_LOOP_BLOCKS))
        self.assertEqual(tracker.describe_trigger(), "")
        self.report(tracker, "B1_start", START_UNIX_SEC, block_num=1)
        trigger_time = format_clock_time(START_UNIX_SEC)
        self.assertEqual(
            tracker.describe_trigger(),
            f"Block 1 was triggered at {trigger_time}. ScanImage should be on acquisition 2.",
        )

    def test_trigger_text_for_loop_stimuli(self):
        """One trigger at the start and one per stimulus, counted only once the trigger was really sent."""
        plan = self.build_plan(MODE_LOOP_STIMULI)
        tracker = RunTracker(plan)
        n_triggers = 0
        for progress in record_events(plan)[0]:
            tracker.update(progress)
            if progress["event"] == "B0_start" or "_acq_start_" in progress["event"]:
                n_triggers += 1
            with self.subTest(event=progress["event"]):
                self.assertIn(f"received {n_triggers} triggers", tracker.describe_trigger())
        self.assertEqual(n_triggers, 1 + len(plan.trials))


class FakeRun:
    """Running experiment without a process."""

    def __init__(self, progress):
        """Keep the state to report.

        Args:
            progress (dict): Latest progress, or None.
        """
        self.record = SimpleNamespace(stem="run1")
        self.progress = progress
        self.has_stop_request = False
        self.n_reads = 0

    def is_running(self):
        """Report a running experiment until it is stopped.

        Returns:
            bool: Whether it runs.
        """
        return not self.has_stop_request

    def read_progress(self):
        """Report the state.

        Returns:
            dict: Latest progress.
        """
        self.n_reads += 1
        return self.progress

    def request_stop(self):
        """Stop at once."""
        self.has_stop_request = True

    def finish(self):
        """Return the record.

        Returns:
            SimpleNamespace: Record with the name of the run.
        """
        return self.record


class RunWindowTests(unittest.TestCase):
    """Operate the real window on a run without process."""

    def setUp(self):
        """Create a main window and a plan."""
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No display: {error}")
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.plan = dots_reference.build_reference_plan(MODE_LOOP_BLOCKS, Path(folder.name), True)
        self.finished = []

    def open_window(self, has_timeline=True):
        """Open the window at the start of block 1.

        Args:
            has_timeline (bool): Whether to show where the experiment is.

        Returns:
            RunWindow: Open window.
        """
        progress = {"event": "B1_start", "unix_sec": 0, "block_num": 1, "block_start_unix_sec": START_UNIX_SEC}
        self.run = FakeRun(progress)
        return RunWindow(self.root, self.run, self.plan, self.finished.append, has_timeline)

    def test_stop_asks_first(self):
        """Button and window close only ask; the answer decides."""
        window = self.open_window()
        window.ask_stop()
        self.assertFalse(self.run.has_stop_request)
        self.assertTrue(window.question_row.winfo_manager())
        window.keep_running()
        self.assertFalse(window.question_row.winfo_manager())
        self.assertFalse(self.run.has_stop_request)
        window.ask_stop()
        window.confirm_button.invoke()
        self.assertTrue(self.run.has_stop_request)
        window._refresh()
        self.assertEqual(self.finished, [self.run.record])

    def test_window_shows_the_trigger(self):
        """The text about ScanImage is visible from the first report on."""
        window = self.open_window()
        self.assertIn("acquisition 2", window.trigger_var.get())

    def test_without_timeline_nothing_is_read(self):
        """With --no-timeline the window only offers to stop."""
        window = self.open_window(has_timeline=False)
        self.assertEqual(self.run.n_reads, 0)
        self.assertEqual(window.stop_button.cget("text"), "Stop experiment")

    def test_bar_shows_all_stimuli(self):
        """One part per block, one for the baseline and one per stimulus."""
        segments, labels = build_run_segments(self.plan)
        n_blocks = len(self.plan.planned_blocks)
        self.assertEqual(len(segments), n_blocks + 1 + len(self.plan.trials))
        self.assertEqual(labels[0][1], "block 0, baseline")


class NoTimelineTests(unittest.TestCase):
    """The option reaches the stimulus process."""

    def test_option(self):
        """The timeline is on unless switched off."""
        self.assertFalse(dots_gui.parse_args([]).no_timeline)
        self.assertTrue(dots_gui.parse_args(["--no-timeline"]).no_timeline)


if __name__ == "__main__":
    unittest.main()
