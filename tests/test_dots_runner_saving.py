"""Test that the runner saves every run on this PC, however it ends, without delaying triggers."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_runner  # noqa: E402
import run_files  # noqa: E402
from dots_protocol import MODE_LOOP_BLOCKS, MODE_LOOP_STIMULI  # noqa: E402
from tests import dots_reference, fake_rig  # noqa: E402

ACQ_PIN = "d:11:o"


class DotsRunnerSavingTests(unittest.TestCase):
    """Run short experiments on the simulated rig and look at the files."""

    def setUp(self):
        """Create an output folder and a fresh rig."""
        temporary_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_dir.cleanup)
        self.output_root = Path(temporary_dir.name)
        self.rig = fake_rig.SimulatedRig()

    def run_experiment(self, mode=MODE_LOOP_BLOCKS):
        """Run the short reference plan.

        Args:
            mode (str): Protocol.

        Returns:
            run_files.RunRecord: Record of the run.
        """
        plan = dots_reference.build_reference_plan(mode, self.output_root)
        with (
            patch.dict(sys.modules, fake_rig.build_fake_modules(self.rig)),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            record = dots_reference.run_in_this_process(plan)
        return record

    def fail_at_action(self, is_moment, error):
        """Make the rig fail at a given moment.

        Args:
            is_moment (callable): Takes the rig action and returns True at the moment to fail.
            error (BaseException): Error to raise there, once.
        """
        real_add_action = self.rig.add_action
        pending_errors = [error]

        def add_action_or_fail(*action):
            """Record the action, then fail at the chosen moment."""
            real_add_action(*action)
            if pending_errors and is_moment(action):
                raise pending_errors.pop()

        self.rig.add_action = add_action_or_fail

    def fail_at_trigger(self, trigger_number, error):
        """Make the rig fail at one of the ScanImage triggers.

        Args:
            trigger_number (int): Number of the trigger, from 1.
            error (BaseException): Error to raise there.
        """
        triggers = []

        def is_trigger(action):
            """Count triggers and report the chosen one."""
            if action[:3] == ("pin", ACQ_PIN, 1):
                triggers.append(action)
            return len(triggers) == trigger_number

        self.fail_at_action(is_trigger, error)

    def get_local_dir(self):
        """Return the local folder of the only run.

        Returns:
            Path: Folder with the run's files.
        """
        (local_dir,) = (self.output_root / "local_runs").iterdir()
        return local_dir

    def read_events(self, folder):
        """Read the event names of the only run in a folder.

        Args:
            folder (Path): Folder with one run.

        Returns:
            list[str]: Event names in order.
        """
        (log_path,) = folder.glob("*_experiment_log.csv")
        return pd.read_csv(log_path)["event"].tolist()

    def read_status(self, folder):
        """Read ``run_status`` from the metadata of the only run in a folder.

        Args:
            folder (Path): Folder with one run.

        Returns:
            str: Status of the run.
        """
        (metadata_path,) = folder.glob("*_metadata.csv")
        return pd.read_csv(metadata_path).set_index("parameter")["value"]["run_status"]

    def get_trigger_times(self):
        """Return when ScanImage was triggered.

        Returns:
            list[float]: Trigger times in seconds.
        """
        times = [action[3] for action in self.rig.actions if action[:3] == ["pin", ACQ_PIN, 1]]
        return times

    def test_plan_and_settings_are_saved_before_the_first_trigger(self):
        """The plan is on this PC when the first trigger fires."""
        self.fail_at_trigger(1, RuntimeError("stop here"))
        saved_before_trigger = []
        real_present = dots_runner.present_experiment

        def list_files_and_present(*args):
            """Note which files exist, then run the experiment."""
            saved_before_trigger.extend(path.name for path in self.get_local_dir().glob("*.csv"))
            real_present(*args)

        with patch.object(dots_runner, "present_experiment", list_files_and_present):
            self.run_experiment()
        endings = sorted(name.split("X000_f01_")[1] for name in saved_before_trigger)
        self.assertEqual(endings, ["metadata.csv", "planned_blocks.csv", "planned_schedule.csv"])

    def test_error_in_block_two_keeps_all_events(self):
        """An error ends the run as crashed, with every event, low pins and the reason."""
        self.fail_at_trigger(3, ValueError("broken"))
        record = self.run_experiment()
        self.assertEqual(record.error, "ValueError: broken")
        self.assertEqual(run_files.load_record(record.local_dir).error, record.error)
        incomplete_dir = next(self.output_root.glob("data_drive/**/incomplete_runs"))
        self.assertEqual(self.read_status(incomplete_dir), "crashed")
        self.assertEqual(self.read_events(incomplete_dir)[-1], "B1_interblock_pause")
        self.assertEqual(list(incomplete_dir.parent.glob("*.csv")), [])
        last_pins = [action[1:3] for action in self.rig.actions if action[0] == "pin"][-2:]
        self.assertEqual(last_pins, [["d:11:o", 0], ["d:13:o", 0]])

    def test_killed_process_leaves_the_blocks_before(self):
        """Without any clean-up, the files saved in the pauses hold blocks 0 and 1."""
        real_save_events = dots_runner.save_events

        def save_directly(saver):
            """Save in a pause with the function that is switched off for the end of the run."""
            real_save_events(saver.record, saver.log)

        self.fail_at_trigger(3, ValueError("killed"))
        with (
            patch.object(run_files, "finish_run"),
            patch.object(run_files, "publish_run"),
            patch.object(dots_runner.RunSaver, "save_during_run", save_directly),
        ):
            with patch.object(dots_runner, "save_events"):  # the save at the end does not happen
                self.run_experiment()
        events = self.read_events(self.get_local_dir())
        self.assertIn("B0_end", events)
        self.assertEqual(events[-2:], ["B1_end", "B1_interblock_pause"])
        self.assertEqual(self.read_status(self.get_local_dir()), "running")

    def test_operator_stop_keeps_the_events(self):
        """Ctrl+C ends the run as stopped and copies it to the incomplete runs."""
        self.fail_at_trigger(2, KeyboardInterrupt())
        record = self.run_experiment()
        self.assertEqual(record.published_dir.name, "incomplete_runs")
        self.assertEqual(self.read_status(record.published_dir), "stopped")

    def test_late_frames_are_counted_and_saved(self):
        """PsychoPy's count goes into the metadata; all intervals stay on this PC."""

        def add_late_frames(plan, rig, log, saver):
            """Show nothing, but let the window report two late frames.

            Args:
                plan (DotsRunPlan): Not used.
                rig (HardwareRig): Open rig.
                log (EventLog): Not used.
                saver (RunSaver): Not used.
            """
            rig.win.nDroppedFrames = 2
            rig.win.frameIntervals = [0.0167, 0.05, 0.0167]

        with patch.object(dots_runner, "present_experiment", add_late_frames):
            record = self.run_experiment()
        metadata = pd.read_csv(next(record.published_dir.glob("*_metadata.csv"))).set_index("parameter")["value"]
        self.assertEqual(metadata["n_dropped_frames"], "2")
        self.assertEqual(len(pd.read_csv(next(record.local_dir.glob("*_frame_intervals.csv")))), 3)
        self.assertEqual(list(record.published_dir.glob("*_frame_intervals.csv")), [])

    def test_stopped_stimulus_disappears_before_saving(self):
        """The window closes before the disk is used, however slow the disk is."""
        self.fail_at_trigger(2, KeyboardInterrupt())
        window_was_closed = []
        real_save_events = dots_runner.save_events

        def note_window_and_save(record, log):
            """Note whether the window was closed, then save."""
            window_was_closed.append(["window closed"] in self.rig.actions)
            real_save_events(record, log)

        with patch.object(dots_runner, "save_events", note_window_and_save):
            self.run_experiment()
        self.assertEqual(window_was_closed, [False, True])  # during the first pause, then at the end

    def test_unsaved_diagnostics_do_not_change_how_the_run_ended(self):
        """If the frame intervals cannot be saved, the run still counts as complete."""
        with patch.object(dots_runner, "save_frame_intervals", side_effect=OSError("disk full")) as save_mock:
            save_mock.__name__ = "save_frame_intervals"
            record = self.run_experiment()
        saved_record = run_files.load_record(record.local_dir)
        self.assertEqual(saved_record.status, "complete")
        self.assertIn("disk full", saved_record.warnings[0])

    def test_frames_are_not_timed_during_pulses(self):
        """Gaps that are there on purpose do not count as late frames."""
        self.run_experiment(MODE_LOOP_STIMULI)
        self.assertEqual(self.rig.waits_while_timing_frames, 0)

    def test_slow_disk_does_not_delay_the_triggers(self):
        """A save that takes 1.2 s is taken off the pause and reported."""
        self.run_experiment()
        normal_times = self.get_trigger_times()
        self.rig = fake_rig.SimulatedRig()
        self.output_root = self.output_root / "slow"
        real_save_events = dots_runner.save_events

        def save_slowly(record, log):
            """Save, and let the simulated clock run on."""
            self.rig.wait(1.2)
            real_save_events(record, log)

        with patch.object(dots_runner, "save_events", save_slowly):
            record = self.run_experiment()
        for slow_time, normal_time in zip(self.get_trigger_times(), normal_times, strict=True):
            self.assertAlmostEqual(slow_time, normal_time, delta=fake_rig.FRAME_SEC + 1e-6)
        self.assertIn("1200 ms", record.warnings[0])

    def test_failing_disk_does_not_end_the_experiment(self):
        """If saving during the run fails, the run goes on and the problem is reported."""
        real_save_events = dots_runner.save_events
        attempts = []

        def fail_during_run(record, log):
            """Fail for the two saves in pauses, then save."""
            attempts.append(log)
            if len(attempts) <= 2:
                raise OSError("disk error")
            real_save_events(record, log)

        with patch.object(dots_runner, "save_events", fail_during_run):
            record = self.run_experiment()
        self.assertEqual(record.status, "complete")
        self.assertEqual(len(record.warnings), 2)
        self.assertEqual(self.read_events(record.published_dir)[-1], "B2_end")

    def test_save_waits_for_a_long_enough_pause(self):
        """Eight stimuli give a save after each one but the last, and only if some pause allows it."""
        saves_by_pauses = {(1.0, 2.0): 8 + 1, (1.0, 0.0): 7 + 1, (0.0, 0.4): 1}  # the last one is the final save
        for (pre_pause_sec, post_pause_sec), expected_saves in saves_by_pauses.items():
            pauses = {"pre_stim_pause_sec": pre_pause_sec, "post_stim_pause_sec": post_pause_sec}
            self.output_root = self.output_root / "next"
            with (
                self.subTest(pauses=pauses),
                patch.dict(dots_reference.TEST_PAUSES, pauses),
                patch.object(dots_runner, "save_events") as save_mock,
                patch.object(run_files, "publish_run"),
            ):
                self.run_experiment(MODE_LOOP_STIMULI)
                self.assertEqual(save_mock.call_count, expected_saves)

    def test_unreachable_drive_keeps_the_local_files(self):
        """If copying fails, the run still ends normally and all files are on this PC."""
        with patch.object(run_files, "publish_run", side_effect=OSError("network gone")):
            record = self.run_experiment()
        self.assertIsNone(record.published_dir)
        self.assertEqual(self.read_status(record.local_dir), "complete")
        self.assertEqual(len(list(record.local_dir.glob("*.csv"))), len(run_files.RUN_ARTIFACTS))


if __name__ == "__main__":
    unittest.main()
