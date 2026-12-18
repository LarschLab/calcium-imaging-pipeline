"""Test that the experiment runs in its own process and never depends on the GUI."""

import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_runner  # noqa: E402
import run_files  # noqa: E402
from dots_protocol import MODE_CHOICES, MODE_LOOP_BLOCKS, MODE_LOOP_STIMULI  # noqa: E402
from run_process import (  # noqa: E402
    MAX_WAITING_MESSAGES,
    RunProcess,
    StopFlag,
    is_stop_requested_or_gui_gone,
    run_worker,
)
from tests import dots_reference, fake_worker  # noqa: E402

TIMEOUT_SEC = 60
LAUNCHERS = ("dots_loop_stimuli.py", "dots_loop_blocks.py", "dots_continous_session.py")


def wait_until(condition):
    """Wait until something is true.

    Args:
        condition (callable): Function without arguments.

    Raises:
        TimeoutError: If it does not happen in time.
    """
    deadline = time.monotonic() + TIMEOUT_SEC
    while not condition():
        if time.monotonic() > deadline:
            raise TimeoutError("The stimulus process did not get there in time")
        time.sleep(0.01)


class RunProcessTests(unittest.TestCase):
    """Start real processes the way Windows does."""

    def setUp(self):
        """Create an output folder."""
        temporary_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_dir.cleanup)
        self.output_root = Path(temporary_dir.name)

    def start_run(self, mode, worker, mock_mode=False):
        """Start the short reference plan in its own process.

        Args:
            mode (str): Protocol.
            worker (callable): Function to run in the process.
            mock_mode (bool): Whether the plan is a mock run.

        Returns:
            RunProcess: Started run.
        """
        plan = dots_reference.build_reference_plan(mode, self.output_root, mock_mode)
        run = RunProcess(plan, dots_runner.prepare_run(plan), worker)
        run.start()
        self.addCleanup(run.process.join, TIMEOUT_SEC)
        return run

    def read_actions(self, record):
        """Read what the simulated rig did.

        Args:
            record (run_files.RunRecord): Ended run.

        Returns:
            list: Actions of the rig.
        """
        return json.loads((record.local_dir / fake_worker.ACTIONS_FILE_NAME).read_text(encoding="utf-8"))

    def test_process_does_the_same_as_the_reference(self):
        """Order, pins and frames are the same when the plan was sent to another process."""
        reference = json.loads(dots_reference.REFERENCE_PATH.read_text(encoding="utf-8"))
        for mode in MODE_CHOICES:
            with self.subTest(mode=mode):
                self.output_root = self.output_root / "next"
                record = self.start_run(mode, fake_worker.run_on_fake_rig).finish()
                self.assertEqual(record.status, "complete")
                self.assertEqual(self.read_actions(record), reference[mode]["actions"])

    def test_reader_that_never_reads_changes_nothing(self):
        """Far more messages than the queue and the pipe hold do not block the run or its end."""
        with patch.dict(dots_reference.TEST_REPETITIONS, {"n_rep_stim": 500}):
            run = self.start_run(MODE_LOOP_STIMULI, run_worker, mock_mode=True)
        record = run.finish()
        events = (next(record.local_dir.glob("*_experiment_log.csv"))).read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(events), 50 * MAX_WAITING_MESSAGES)
        self.assertEqual(record.status, "complete")

    def test_run_without_progress_is_the_same_experiment(self):
        """With --no-timeline nothing is reported, and triggers and frames stay the same."""
        reference = json.loads(dots_reference.REFERENCE_PATH.read_text(encoding="utf-8"))
        for mode in MODE_CHOICES:
            with self.subTest(mode=mode):
                self.output_root = self.output_root / "next"
                run = self.start_run(mode, fake_worker.run_without_progress)
                record = run.finish()
                self.assertIsNone(run.read_progress())
                self.assertEqual(record.status, "complete")
                self.assertEqual(self.read_actions(record), reference[mode]["actions"])

    def test_stop_ends_dots_and_pauses_within_a_second(self):
        """A stop is obeyed in the baseline pause and during a stimulus, and leaves both pins low."""
        for moment in ("B0_start", "_LeConti"):  # a long pause and a long stimulus
            with self.subTest(moment=moment):
                self.output_root = self.output_root / "next"
                run = self.start_run(MODE_LOOP_BLOCKS, fake_worker.run_slowly)
                wait_until(lambda: moment in (run.read_progress() or {"event": ""})["event"])
                stop_time = time.monotonic()
                run.request_stop()
                record = run.finish()
                self.assertLess(time.monotonic() - stop_time, 1.0)
                self.assertEqual(record.status, "stopped")
                last_pins = [action[1:3] for action in self.read_actions(record) if action[0] == "pin"][-2:]
                self.assertEqual(last_pins, [["d:11:o", 0], ["d:13:o", 0]])

    def test_killed_process_is_marked_as_crashed(self):
        """If the process dies, the GUI finds the run as it was saved last."""
        run = self.start_run(MODE_LOOP_BLOCKS, fake_worker.run_slowly)
        wait_until(lambda: (run.read_progress() or {"block_num": 0})["block_num"] == 1)
        run.process.kill()
        record = run.finish()
        self.assertEqual(record.status, "crashed")
        self.assertIn("ended unexpectedly", record.error)
        events = next(record.local_dir.glob("*_experiment_log.csv")).read_text(encoding="utf-8")
        self.assertIn("B0_end", events)

    def test_full_disk_still_tells_how_the_run_ended(self):
        """If nothing can be saved any more, the GUI still gets a record and the reason, so its questions appear."""
        run = self.start_run(MODE_LOOP_BLOCKS, fake_worker.run_slowly)
        wait_until(run.read_progress)
        run.process.kill()
        with patch.object(run_files, "replace_file", side_effect=OSError("disk full")):
            record = run.finish()
            copy_error = run_files.try_to_publish(record)
        self.assertEqual(record.status, "crashed")
        self.assertIn("disk full", record.warnings[-1])
        self.assertIn("disk full", copy_error)
        self.assertEqual(list(record.meta_dir.rglob(f"{record.stem}*")), [])
        self.assertIsNone(run_files.try_to_publish(record))  # **Try again** after making space
        metadata_path = run_files.get_artifact_path(record.published_dir, record.stem, "metadata")
        self.assertIn("run_status,crashed", metadata_path.read_text(encoding="utf-8"))

    def test_experiment_goes_on_when_the_gui_dies(self):
        """A GUI process that disappears mid-run does not end the experiment."""
        script = f"""
            import os, sys, time
            sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'visual_stimulation')!r}]
            from pathlib import Path
            import dots_runner
            from run_process import RunProcess
            from tests import dots_reference, fake_worker
            if __name__ == "__main__":
                plan = dots_reference.build_reference_plan("loop_blocks", Path({str(self.output_root)!r}))
                run = RunProcess(plan, dots_runner.prepare_run(plan), fake_worker.run_slowly)
                run.start()
                while run.read_progress() is None:
                    time.sleep(0.01)
                os._exit(1)
            """
        script_path = self.output_root / "dying_gui.py"
        script_path.write_text(textwrap.dedent(script), encoding="utf-8")
        subprocess.run([sys.executable, str(script_path)], check=False, timeout=TIMEOUT_SEC, stdout=subprocess.DEVNULL)
        (local_dir,) = (self.output_root / "local_runs").iterdir()
        self.assertEqual(run_files.load_record(local_dir).status, "running")
        wait_until(lambda: (local_dir / fake_worker.ACTIONS_FILE_NAME).exists())
        self.assertEqual(run_files.load_record(local_dir).status, "complete")

    def test_every_launcher_can_start_the_process(self):
        """The new process imports the launcher again; that must not open a second GUI."""
        for launcher in LAUNCHERS:
            with self.subTest(launcher=launcher):
                output_root = self.output_root / launcher
                script = f"""
                    import runpy, sys
                    from pathlib import Path
                    sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'visual_stimulation')!r}]
                    import dots_gui, dots_runner
                    from run_process import RunProcess
                    from tests import dots_reference

                    def run_mock(initial_mode):
                        plan = dots_reference.build_reference_plan(initial_mode, Path({str(output_root)!r}), True)
                        run = RunProcess(plan, dots_runner.prepare_run(plan))
                        run.start()
                        print("status:", run.finish().status)

                    dots_gui.launch_dots_gui = run_mock
                    runpy.run_path({str(ROOT / 'visual_stimulation' / launcher)!r}, run_name="__main__")
                    """
                result = subprocess.run(
                    [sys.executable, "-c", textwrap.dedent(script)],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=TIMEOUT_SEC,
                )
                self.assertIn("status: complete", result.stdout, result.stderr)



def is_process_alive(pid):
    """Check whether a process still exists.

    Args:
        pid (int): Process id.

    Returns:
        bool: True while it exists.
    """
    try:
        os.kill(pid, 0)  # signal 0 only checks
    except ProcessLookupError:
        return False
    return True


class ProcessesThatEndWithTheGuiTests(unittest.TestCase):
    """The marker and the visual test free the projector when the GUI is gone."""

    def test_stop_check_follows_the_flag_and_the_gui(self):
        """A stop request or a GUI that has ended stops the process; a running GUI does not."""
        stop_flag = StopFlag(multiprocessing.get_context("spawn"))
        for gui_process, is_alive, expected in ((None, None, False), (object, True, False), (object, False, True)):
            with self.subTest(gui_alive=is_alive):
                gui = None if gui_process is None else unittest.mock.Mock(is_alive=unittest.mock.Mock(return_value=is_alive))
                with patch("run_process.multiprocessing.parent_process", return_value=gui):
                    self.assertEqual(is_stop_requested_or_gui_gone(stop_flag), expected)
        stop_flag.set()
        with patch("run_process.multiprocessing.parent_process", return_value=None):
            self.assertTrue(is_stop_requested_or_gui_gone(stop_flag))

    def test_marker_ends_when_the_gui_crashes(self):
        """A GUI killed while the marker is shown leaves no marker on the projector."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        pid_path = Path(folder.name) / "marker.pid"
        script = f"""
            import os, sys, time
            sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'visual_stimulation')!r}]
            from functools import partial
            from pathlib import Path
            import line_fish_alignment
            from tests import fake_worker
            if __name__ == "__main__":
                worker = partial(fake_worker.record_pid_and_show_marker, {str(pid_path)!r})
                marker = line_fish_alignment.create_alignment_process("top-right", {{}}, worker=worker)
                marker.start()  # kept in a variable, as the GUI does, so its queue stays open
                while not Path({str(pid_path)!r}).exists():
                    time.sleep(0.01)
                os._exit(1)
            """
        script_path = Path(folder.name) / "crashing_gui.py"
        script_path.write_text(textwrap.dedent(script), encoding="utf-8")
        subprocess.run([sys.executable, str(script_path)], check=False, timeout=TIMEOUT_SEC)
        time.sleep(0.2)  # the pid file can exist before its text is written
        marker_pid = int(pid_path.read_text(encoding="utf-8"))
        self.addCleanup(self.end_process, marker_pid)
        deadline = time.monotonic() + 5
        while is_process_alive(marker_pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(is_process_alive(marker_pid))

    @staticmethod
    def end_process(pid):
        """End a process the test left behind.

        Args:
            pid (int): Process id.
        """
        if is_process_alive(pid):
            os.kill(pid, 9)


if __name__ == "__main__":
    unittest.main()
