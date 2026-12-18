"""Test the main window: no field is lost, the order of work, and the orientation selector."""

import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_gui  # noqa: E402
import line_fish_alignment  # noqa: E402
from tests import fake_worker  # noqa: E402
from dots_gui_fields import (  # noqa: E402
    DERIVED_FUNCTIONAL_FIELDS,
    FIELD_GROUP_NAMES,
    SECTION_MORE,
    SECTION_ORIENTATION,
    sort_fields_into_sections,
)
from dots_protocol import MODE_CHOICES, MODE_LOOP_BLOCKS, MODE_LOOP_STIMULI, get_mode_defaults  # noqa: E402

N_STIMULI = 10
STIMULUS_FRAMES = 1235


def write_stimuli(folder):
    """Write stimuli with one dot that does not move.

    Args:
        folder (Path): Existing folder.
    """
    for index in range(N_STIMULI):
        stimulus = pd.DataFrame({"dot0_x": [1.0] * STIMULUS_FRAMES, "dot0_y": [2.0] * STIMULUS_FRAMES})
        stimulus.to_csv(folder / f"stimulus_{index:02d}.csv", index=False)


class SectionTests(unittest.TestCase):
    """Every field has exactly one place."""

    def test_every_field_is_in_one_section(self):
        """The sections together hold the defaults of each protocol, without doubles."""
        for mode in MODE_CHOICES:
            with self.subTest(mode=mode):
                defaults = get_mode_defaults(mode)
                placed = [field for fields in sort_fields_into_sections(defaults).values() for field in fields]
                expected = {(group, field) for group in FIELD_GROUP_NAMES for field in defaults[group]}
                expected -= {("functional_params", field) for field in DERIVED_FUNCTIONAL_FIELDS}
                self.assertEqual(len(placed), len(set(placed)))
                self.assertEqual(set(placed), expected)

    def test_unknown_field_is_shown_under_more_settings(self):
        """A parameter added later is visible without changing the GUI."""
        defaults = get_mode_defaults(MODE_LOOP_BLOCKS)
        defaults["metadata"]["new_parameter"] = 1
        self.assertIn(("metadata", "new_parameter"), sort_fields_into_sections(defaults)["more"])


class MainWindowTests(unittest.TestCase):
    """Use the real window with remembered settings in memory."""

    def setUp(self):
        """Open the window with ten stimuli."""
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"No display: {error}")
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.cancel_pending_callbacks)  # runs before destroy
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        write_stimuli(Path(folder.name))
        self.saved_settings = {"metadata": {"fish_orientation": "top-right"}, "stimuli_dir": folder.name}
        for name, replacement in (
            ("load_gui_settings", self.load_settings),
            ("save_gui_settings", self.save_settings),
        ):
            patcher = patch.object(dots_gui, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = dots_gui.DotsGuiApp(self.root, MODE_LOOP_BLOCKS)

    def cancel_pending_callbacks(self):
        """Cancel the window's timers, so they do not fire in a later test after the window is gone."""
        for after_id in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(after_id)

    def load_settings(self):
        """Return the settings that were saved last.

        Returns:
            dict: Remembered settings.
        """
        return self.saved_settings

    def save_settings(self, settings):
        """Keep the settings in memory.

        Args:
            settings (dict): Settings to remember.
        """
        self.saved_settings = settings

    def get_orientation(self):
        """Read the selector.

        Returns:
            tkinter.StringVar: Variable of the orientation selector.
        """
        return self.app.field_vars["metadata"]["fish_orientation"]

    def test_fields_are_collected_in_the_order_of_the_defaults(self):
        """The metadata CSV keeps its rows in the same order."""
        for mode in MODE_CHOICES:
            with self.subTest(mode=mode):
                self.app._load_mode(mode)
                collected = list(self.app._collect_group_values("metadata"))
                defaults = [field for field in get_mode_defaults(mode)["metadata"] if field != "fish_age_dpf"]
                self.assertEqual(collected, defaults)

    def test_orientation_is_remembered_and_survives_a_protocol_change(self):
        """The selector starts with the last choice and keeps a new one."""
        self.assertEqual(self.get_orientation().get(), "top-right")
        self.get_orientation().set("bottom-left")
        self.app.preview_plan()
        self.app._load_mode(MODE_LOOP_STIMULI)
        self.assertEqual(self.get_orientation().get(), "bottom-left")

    def test_orientation_changed_just_before_a_protocol_change(self):
        """The choice is kept even if the preview has not been refreshed yet."""
        self.get_orientation().set("bottom-left")
        self.app._load_mode(MODE_LOOP_STIMULI)
        self.assertEqual(self.get_orientation().get(), "bottom-left")

    def test_orientation_refreshes_the_preview_without_a_new_order(self):
        """The plan uses the new orientation and the same order of stimuli."""
        self.app.preview_plan()
        order = [trial.stimulus_path for trial in self.app.current_plan.trials]
        self.get_orientation().set("bottom-left")
        self.assertFalse(self.app.preview_is_current)
        self.app.preview_plan()
        self.assertEqual(self.app.current_plan.metadata["fish_orientation"], "bottom-left")
        self.assertEqual([trial.stimulus_path for trial in self.app.current_plan.trials], order)

    def test_more_settings_are_always_shown(self):
        """The rarely changed settings are visible when the window opens, with no button to hide them."""
        self.assertTrue(self.app.section_frames[SECTION_MORE].winfo_manager())
        self.assertFalse(hasattr(self.app, "more_settings_button"))

    def test_orient_fish_uses_the_selector(self):
        """The alignment marker gets the selected orientation."""
        with patch.object(dots_gui, "create_alignment_process") as create_process:
            self.app._toggle_fish_alignment()
        self.assertEqual(create_process.call_args.args[0], "top-right")

    def show_marker(self, worker):
        """Show the marker in a real process that runs ``worker``.

        Args:
            worker (callable): Function the process runs, with the arguments of ``present_fish_alignment``.
        """
        def create_process(dot_position, runtime):
            """Prepare the process with the test's worker.

            Args:
                dot_position (str): Corner with the dot.
                runtime (dict): Rig settings.

            Returns:
                run_process.StimulusProcess: Process that is not started yet.
            """
            process = line_fish_alignment.create_alignment_process(dot_position, runtime, worker=worker)
            return process

        patcher = patch.object(dots_gui, "create_alignment_process", create_process)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app._toggle_fish_alignment()

    def wait_for_marker_to_close(self, timeout_sec):
        """Let the GUI run until the marker's process has ended.

        Args:
            timeout_sec (float): Longest wait.

        Returns:
            float: Seconds it took.
        """
        start = time.monotonic()
        while self.app._is_alignment_shown() and time.monotonic() - start < timeout_sec:
            self.root.update()
            time.sleep(0.01)
        return time.monotonic() - start

    def test_gui_stays_responsive_and_closes_the_marker(self):
        """While the marker is shown the GUI keeps working, and its button closes the marker."""
        self.show_marker(fake_worker.show_marker_until_stopped)
        self.assertEqual(self.app.orient_button.cget("text"), dots_gui.CLOSE_MARKER_BUTTON_TEXT)
        self.assertFalse(self.app._is_projector_free())
        self.assertEqual(str(self.app.orientation_selector.cget("state")), "disabled")  # marker and plan agree
        self.app._load_mode(MODE_LOOP_STIMULI)  # rebuilds the fields
        self.assertEqual(str(self.app.orientation_selector.cget("state")), "disabled")
        self.root.update()  # the GUI is not blocked by the marker
        self.app._toggle_fish_alignment()
        self.assertLess(self.wait_for_marker_to_close(5), 5)
        self.assertEqual(self.app.orient_button.cget("text"), dots_gui.ORIENT_BUTTON_TEXT)
        self.assertEqual(str(self.app.orientation_selector.cget("state")), "readonly")
        self.assertIn("closed", self.app.status_var.get())

    def test_a_marker_that_does_not_react_is_ended(self):
        """A frozen marker process is ended shortly after Close marker."""
        self.show_marker(fake_worker.ignore_marker_stop)
        time.sleep(0.5)
        self.app._toggle_fish_alignment()
        self.assertLess(self.wait_for_marker_to_close(5), 5)
        self.assertTrue(self.app._is_projector_free())

    def test_marker_that_cannot_start_leaves_the_projector_free(self):
        """If the process cannot start, the error is shown and nothing stays blocked."""
        with (
            patch.object(dots_gui, "create_alignment_process", side_effect=OSError("cannot start a process")),
            patch.object(dots_gui.messagebox, "showerror") as show_error,
        ):
            self.app._toggle_fish_alignment()
        self.assertIn("cannot start", show_error.call_args.args[1])
        self.assertTrue(self.app._is_projector_free())
        self.assertEqual(self.app.orient_button.cget("text"), dots_gui.ORIENT_BUTTON_TEXT)
        self.assertEqual(str(self.app.orientation_selector.cget("state")), "readonly")

    def test_marker_error_is_shown(self):
        """A rig without projector reports why the marker failed."""
        self.show_marker(fake_worker.fail_marker_at_start)
        with patch.object(dots_gui.messagebox, "showerror") as show_error:
            self.wait_for_marker_to_close(10)
        self.assertIn("no projector", show_error.call_args.args[1])

    def test_orientation_is_shown_once(self):
        """Only the section Orient fish has a selector."""
        selectors = [
            child
            for frame in self.app.section_frames.values()
            for child in frame.winfo_children()
            if isinstance(child, tk.ttk.Combobox)
        ]
        self.assertEqual([selector.master for selector in selectors], [self.app.section_frames[SECTION_ORIENTATION]])

    def test_old_volume_count_disappears_when_a_setting_changes(self):
        """The footer never shows a number that belongs to other settings."""
        self.app.preview_plan()
        self.assertIn(" = ", self.app.volumes_footer_var.get())
        self.app.field_vars["stimuli_params"]["n_rep_stim"].set("6")
        self.assertEqual(self.app.volumes_footer_var.get(), "")


if __name__ == "__main__":
    unittest.main()
