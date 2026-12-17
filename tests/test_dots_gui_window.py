"""Test the main window: no field is lost, the order of work, and the orientation selector."""

import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_gui  # noqa: E402
from dots_gui_fields import (  # noqa: E402
    DERIVED_FUNCTIONAL_FIELDS,
    FIELD_GROUP_NAMES,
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
        self.app.preview_plan(show_dialog=False)
        self.app._load_mode(MODE_LOOP_STIMULI)
        self.assertEqual(self.get_orientation().get(), "bottom-left")

    def test_orientation_changed_just_before_a_protocol_change(self):
        """The choice is kept even if the preview has not been refreshed yet."""
        self.get_orientation().set("bottom-left")
        self.app._load_mode(MODE_LOOP_STIMULI)
        self.assertEqual(self.get_orientation().get(), "bottom-left")

    def test_orientation_refreshes_the_preview_without_a_new_order(self):
        """The plan uses the new orientation and the same order of stimuli."""
        self.app.preview_plan(show_dialog=False)
        order = [trial.stimulus_path for trial in self.app.current_plan.trials]
        self.get_orientation().set("bottom-left")
        self.assertFalse(self.app.preview_is_current)
        self.app.preview_plan(show_dialog=False)
        self.assertEqual(self.app.current_plan.metadata["fish_orientation"], "bottom-left")
        self.assertEqual([trial.stimulus_path for trial in self.app.current_plan.trials], order)

    def test_orient_fish_uses_the_selector(self):
        """The alignment marker gets the selected orientation."""
        with patch.object(dots_gui, "show_fish_alignment") as show_alignment:
            self.app._show_fish_alignment_from_current_inputs()
        self.assertEqual(show_alignment.call_args.args[0], "top-right")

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
        self.app.preview_plan(show_dialog=False)
        self.assertIn(" = ", self.app.volumes_footer_var.get())
        self.app.field_vars["stimuli_params"]["n_rep_stim"].set("6")
        self.assertEqual(self.app.volumes_footer_var.get(), "")


if __name__ == "__main__":
    unittest.main()
