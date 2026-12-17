"""Test the visual test: its stimulus, its timing, what reaches the projector, and its window."""

import hashlib
import json
import queue
import sys
import tempfile
import time
import tkinter as tk
import unittest
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import run_process  # noqa: E402
import visual_test  # noqa: E402
import visual_test_bouts  # noqa: E402
from tests import fake_rig, fake_worker  # noqa: E402
from visual_test_window import VisualTestWindow, build_repetition_segments, build_test_segments  # noqa: E402

TIMEOUT_SEC = 30
# SHA-256 of the header and rows 300 to 1403 of the original on the lab drive, with "\n" line ends
ORIGINAL_ROWS_SHA256 = "d8170b838df529981abd93d1ab886bb65d4a43c00164fe9e6ee05385b58886d9"
STIMULUS = visual_test.load_test_stimulus()


def make_test(n_repetitions=6, pause_before=5, pause_after=5, radius=0.2):
    """Read settings as if they were typed.

    Args:
        n_repetitions (object): Number of repetitions.
        pause_before (object): Pause in seconds.
        pause_after (object): Pause in seconds.
        radius (object): Dot radius in cm.

    Returns:
        visual_test.VisualTest: Checked settings.
    """
    texts = [str(value) for value in (n_repetitions, pause_before, pause_after, radius)]
    return visual_test.parse_visual_test(*texts, stimulus=STIMULUS)


class StimulusTests(unittest.TestCase):
    """The stored stimulus is the agreed part of the original."""

    def test_stored_stimulus(self):
        """Two dots, 5 s still, 15 movements until 13.4 s, then still until 18.4 s."""
        movement_times = visual_test.find_movement_times(STIMULUS.data_frame)
        self.assertEqual((STIMULUS.frame_count, STIMULUS.n_dots), (1104, 2))
        self.assertEqual(len(movement_times), 15)
        self.assertAlmostEqual(movement_times[0], 5.0)
        self.assertAlmostEqual(movement_times[-1], 13.4)
        self.assertAlmostEqual(make_test().total_sec, 170.4)

    def test_stored_rows_are_those_of_the_original(self):
        """No coordinate was changed. Read as text, because git may change the line ends."""
        stored_text = visual_test.VISUAL_TEST_STIMULUS.read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(stored_text.encode()).hexdigest(), ORIGINAL_ROWS_SHA256)

    def test_movement_times_come_from_the_file(self):
        """Another stimulus gives other times, and a movement over several frames counts once."""
        positions = [0.0] * 60 + [1.0, 2.0, 3.0] + [3.0] * 57 + [4.0] * 60
        table = pd.DataFrame({"dot0_x": [1.0] * len(positions), "dot0_y": positions})
        self.assertEqual(visual_test.find_movement_times(table), (1.0, 2.0))

    def test_stimulus_without_movement(self):
        """A file in which nothing moves cannot be used for this test."""
        with self.assertRaisesRegex(ValueError, "no moving dots"):
            visual_test.find_movement_times(pd.DataFrame({"dot0_x": [1.0, 1.0], "dot0_y": [0.0, 0.0]}))


class TimingTests(unittest.TestCase):
    """What the window says at given moments of the standard test."""

    def test_states_of_one_repetition(self):
        """5 s blank, 5 s still, 8.4 s moving, 5 s still, 5 s blank; all times worked out by hand."""
        expectations = (  # repetition, time, phase, time until the next change
            (0, 0.0, "blank", 10.0),
            (0, 5.0, "still", 5.0),
            (0, 10.0, "moving", 8.4),
            (0, 18.4, "moving", 0.0),
            (0, 20.0, "still", 18.4),  # 8.4 s of this repetition and 10 s of the next one
            (0, 23.4, "blank", 15.0),
            (5, 20.0, "still", None),
            (2, 99.0, "blank", 10.0),  # waits at the end if the next repetition is late
        )
        for repetition, time_sec, phase, next_change_sec in expectations:
            with self.subTest(repetition=repetition, time_sec=time_sec):
                state = visual_test.compute_test_state(make_test(), repetition, time_sec)
                self.assertEqual(state.phase, phase)
                if next_change_sec is None:
                    self.assertIsNone(state.next_change_sec)
                else:
                    self.assertAlmostEqual(state.next_change_sec, next_change_sec)

    def test_elapsed_time_counts_repetitions(self):
        """The marker on the whole test follows the real repetition, not the planned one."""
        self.assertAlmostEqual(visual_test.compute_test_state(make_test(), 3, 1.0).elapsed_sec, 3 * 28.4 + 1.0)

    def test_bars_show_every_repetition_and_bout(self):
        """Three parts per repetition; 15 bouts on top of two parts."""
        self.assertEqual(len(build_test_segments(make_test())[0]), 6 * 3)
        self.assertEqual(len(build_repetition_segments(make_test())[0]), 2 + 15)

    def test_unusable_settings(self):
        """Every mistake gets a text instead of a test."""
        for settings in (
            {"n_repetitions": 0},
            {"n_repetitions": 31},
            {"n_repetitions": 1.5},
            {"pause_before": -1},
            {"pause_after": "nan"},
            {"radius": 0},
            {"radius": ""},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                make_test(**settings)


class ProcessTests(unittest.TestCase):
    """Run the test in its own process on the simulated projector."""

    def setUp(self):
        """Create a folder for the actions of the simulated rig."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.actions_path = Path(folder.name) / "actions.json"

    def show(self, test, fish_orientation):
        """Run a test to its end.

        Args:
            test (visual_test.VisualTest): What to show.
            fish_orientation (str): Orientation of the fish.

        Returns:
            list: Actions of the simulated rig.
        """
        worker = partial(fake_worker.run_visual_test_on_fake_rig, self.actions_path, 0)
        process = visual_test.create_test_process(test, fish_orientation, worker)
        process.start()
        process.process.join(TIMEOUT_SEC)
        self.last_message = process.read_progress()
        return json.loads(self.actions_path.read_text(encoding="utf-8"))

    def test_dots_radius_and_orientation(self):
        """The first drawn dot has the set radius, and is turned for a fish that faces bottom-left."""
        first_row = STIMULUS.data_frame.iloc[0]
        for fish_orientation, sign in (("top-right", 1), ("bottom-left", -1)):
            with self.subTest(fish_orientation=fish_orientation):
                rig = fake_rig.SimulatedRig()
                draws = []
                never_stopped = SimpleNamespace(is_set=lambda: False)
                with (
                    patch.object(rig, "add_draw", draws.append),
                    patch.dict(sys.modules, fake_rig.build_fake_modules(rig)),
                ):
                    visual_test.present_visual_test(
                        make_test(n_repetitions=1, radius=0.3), fish_orientation, queue.Queue(), never_stopped
                    )
                expected_position = [sign * first_row["dot0_x"], sign * first_row["dot0_y"]]
                self.assertEqual(draws[0], ("circle", expected_position, 0.3, "black", "cm"))
                self.assertEqual(len(draws), 2 * STIMULUS.frame_count)

    def test_no_trigger_is_sent(self):
        """The visual test never touches the Arduino."""
        actions = self.show(make_test(n_repetitions=2), "top-right")
        self.assertEqual(actions[-1], ["window closed"])
        self.assertFalse([action for action in actions if action[0] in ("pin", "board released")])
        self.assertEqual(self.last_message["repetition"], 1)


class WindowTests(unittest.TestCase):
    """Operate the real window."""

    def setUp(self):
        """Create a main window and a folder."""
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No display: {error}")
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.actions_path = Path(folder.name) / "actions.json"
        self.closed = []

    def open_window(self, worker, is_free=True):
        """Open the test window with a simulated process.

        Args:
            worker (callable): Function to run in the process.
            is_free (bool): Whether the projector is free.

        Returns:
            VisualTestWindow: Open window.
        """
        return VisualTestWindow(
            self.root,
            get_orientation=lambda: "top-right",
            is_projector_free=lambda: is_free,
            create_process=partial(visual_test.create_test_process, worker=worker),
            on_close=lambda: self.closed.append(True),
        )

    def run_until(self, condition):
        """Let the window work until something has happened.

        Args:
            condition (callable): Returns True when it has happened.
        """
        deadline = time.monotonic() + TIMEOUT_SEC
        while not condition():
            self.assertLess(time.monotonic(), deadline, "timed out")
            self.root.update()
            time.sleep(0.01)

    def read_title(self, window):
        """Read the large text.

        Args:
            window (VisualTestWindow): Open window.

        Returns:
            str: What the window says now.
        """
        return window.state_panel.title_label.cget("text")

    def test_window_opens_with_the_defaults_on_top(self):
        """6 repetitions, 5 s pauses and 0.2 cm, every time."""
        window = self.open_window(fake_worker.ignore_stop)
        values = [variable.get() for variable in window.setting_vars.values()]
        self.assertEqual(values, ["6", "5", "5", "0.2"])
        self.assertTrue(window.window.attributes("-topmost"))

    def test_test_runs_to_its_end(self):
        """The window follows the process and allows the next test."""
        window = self.open_window(partial(fake_worker.run_visual_test_on_fake_rig, self.actions_path, 0.0001))
        window.setting_vars["repetitions"].set("2")
        window.start()
        self.run_until(lambda: "Repetition 2 of 2" in window.state_panel.detail_label.cget("text"))
        self.run_until(lambda: not window.is_running())
        self.assertEqual(self.read_title(window), "Test finished")
        self.assertEqual(window.start_button.cget("text"), "Start test")

    def test_stop_works_within_a_second(self):
        """A normal test stops at the next frame, a frozen one is ended."""
        normal_worker = partial(fake_worker.run_visual_test_on_fake_rig, self.actions_path, 0.001)
        for name, worker in (("normal", normal_worker), ("frozen", fake_worker.ignore_stop)):
            with self.subTest(name=name):
                window = self.open_window(worker)
                window.start()
                self.run_until(lambda: window.process.process.is_alive())
                if name == "normal":
                    self.run_until(lambda: "Repetition" in window.state_panel.detail_label.cget("text"))
                stop_time = time.monotonic()
                window.stop()
                self.run_until(lambda: not window.is_running())
                self.assertLess(time.monotonic() - stop_time, 1.0)
                self.assertEqual(self.read_title(window), "Test stopped")

    def test_closing_stops_the_test_first(self):
        """The window is only gone when the projector is free."""
        window = self.open_window(partial(fake_worker.run_visual_test_on_fake_rig, self.actions_path, 0.001))
        window.start()
        window.close()
        self.assertEqual(self.closed, [])
        self.run_until(lambda: self.closed)
        self.assertFalse(window.is_running())

    def test_error_is_shown(self):
        """A missing projector is reported in the window."""
        window = self.open_window(fake_worker.fail_at_start)
        window.start()
        self.run_until(lambda: not window.is_running())
        self.assertEqual(self.read_title(window), "Test failed")
        self.assertIn("no projector", window.problem_var.get())

    def test_nothing_starts_while_the_projector_is_used(self):
        """The experiment has priority."""
        window = self.open_window(fake_worker.ignore_stop, is_free=False)
        window.start()
        self.assertFalse(window.is_running())
        self.assertIn("in use", window.problem_var.get())

    def test_wrong_setting_starts_nothing(self):
        """The mistake is named in the window."""
        window = self.open_window(fake_worker.ignore_stop)
        window.setting_vars["repetitions"].set("none")
        window.start()
        self.assertFalse(window.is_running())
        self.assertIn("number", window.problem_var.get())


class LauncherTests(unittest.TestCase):
    """The visual test can be opened without the GUI."""

    def test_orientation_argument(self):
        """The orientation can be given on the command line."""
        self.assertEqual(
            visual_test_bouts.parse_args(["--fish-orientation", "top-right"]).fish_orientation, "top-right"
        )

    def test_test_process_ends_with_the_gui(self):
        """A forgotten test does not keep the projector when the GUI is closed."""
        process = visual_test.create_test_process(make_test(), "top-right")
        self.assertIsInstance(process, run_process.StimulusProcess)
        self.assertTrue(process.process.daemon)


if __name__ == "__main__":
    unittest.main()
