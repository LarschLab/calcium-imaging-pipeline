"""Test the window after a run: what it accepts, saves, remembers and never loses."""

import datetime
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_dialogs  # noqa: E402
import dots_gui  # noqa: E402
import run_files  # noqa: E402
from dots_dialogs import PostRunDialog, parse_post_run_values  # noqa: E402

ANATOMY = {
    "frames_per_slice_anatomy": "600",
    "step_size_um_anatomy": "2",
    "wavelenght_anatomy": "1020",
    "AOM_anatomy": "40-70",
}


class ParsePostRunValuesTests(unittest.TestCase):
    """The rules for the answers, without a window."""

    def test_valid_answers(self):
        """Numbers become numbers; the AOM may be a range."""
        values = parse_post_run_values("died", " twitchy ", {**ANATOMY, "step_size_um_anatomy": "1.5"})
        expected = {
            "fish_died": True,
            "general_comments": "twitchy",
            "frames_per_slice_anatomy": 600,
            "step_size_um_anatomy": 1.5,
            "wavelenght_anatomy": "1020",
            "AOM_anatomy": "40-70",
        }
        self.assertEqual(values, expected)

    def test_all_problems_are_named(self):
        """Every wrong field is named in one message."""
        anatomy = {**ANATOMY, "frames_per_slice_anatomy": "0", "step_size_um_anatomy": "two", "AOM_anatomy": ""}
        with self.assertRaises(ValueError) as caught:
            parse_post_run_values("", "", anatomy)
        for text in ("alive or died", "Frames / slice must", "Step size (um) must", "AOM is empty"):
            self.assertIn(text, str(caught.exception))

    def test_not_a_number_and_infinity_are_refused(self):
        """Python reads these as numbers, but they make no sense here."""
        for text in ("nan", "inf", "-3"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_post_run_values("alive", "", {**ANATOMY, "step_size_um_anatomy": text})

    def test_no_anatomy_stack(self):
        """Four empty fields mean that there is no stack, for example because the fish died."""
        values = parse_post_run_values("died", "", dict.fromkeys(ANATOMY, " "))
        self.assertEqual(values, {"fish_died": True, "general_comments": ""})


class PostRunDialogTests(unittest.TestCase):
    """Operate the real window on a small run."""

    def setUp(self):
        """Create a main window and a run that was copied."""
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        temporary_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_dir.cleanup)
        meta_dir = Path(temporary_dir.name) / "metadata"
        (meta_dir / run_files.INCOMPLETE_RUNS_FOLDER).mkdir(parents=True)
        metadata = {"fish_ID": "X000_f01", "session": 1}
        self.record = run_files.reserve_run(
            Path(temporary_dir.name) / "local", meta_dir, metadata, datetime.datetime(2026, 12, 17, 14, 30), 60
        )
        table = pd.DataFrame([["general_comments", "before"]], columns=["parameter", "value"])
        run_files.save_table(table, run_files.get_artifact_path(self.record.local_dir, self.record.stem, "metadata"))
        run_files.finish_run(self.record, run_files.STATUS_COMPLETE)
        run_files.publish_run(self.record)
        self.remembered = []

    def open_dialog(self, *actions, copy_error=None):
        """Open the window, do something in it and close it.

        Args:
            *actions (callable): Functions that take the dialog, called one after the other.
            copy_error (str): Why copying failed before, or None.

        Returns:
            bool: Whether the window closed by itself.
        """
        closed_by_itself = []

        def wait_for_window(window):
            """Act on the open window instead of waiting for the operator.

            Args:
                window (tkinter.Toplevel): Opened window.
            """
            dialog = opened_dialogs[0]
            for action in actions:
                action(dialog)
            closed_by_itself.append(not window.winfo_exists())
            if window.winfo_exists():
                window.destroy()

        opened_dialogs = []
        real_build_widgets = PostRunDialog._build_widgets

        def build_and_keep(dialog):
            """Keep the dialog while it is being built.

            Args:
                dialog (PostRunDialog): Dialog that is opened.
            """
            opened_dialogs.append(dialog)
            real_build_widgets(dialog)

        with (
            patch.object(self.root, "wait_window", wait_for_window),
            patch.object(PostRunDialog, "_build_widgets", build_and_keep),
        ):
            PostRunDialog(self.root, self.record, "before", ANATOMY, copy_error, self.remembered.append)
        return closed_by_itself[0]

    def read_metadata(self):
        """Read the metadata on the data drive.

        Returns:
            dict: Parameter name to value, as text.
        """
        path = run_files.get_artifact_path(self.record.published_dir, self.record.stem, "metadata")
        return dict(pd.read_csv(path, dtype=str, keep_default_na=False).itertuples(index=False, name=None))

    def test_save_adds_answers_and_remembers_anatomy(self):
        """Answers arrive on the data drive, anatomy values are remembered, the window closes."""
        is_closed = self.open_dialog(lambda dialog: dialog.fish_status_var.set("alive"), PostRunDialog.save)
        self.assertTrue(is_closed)
        metadata = self.read_metadata()
        self.assertEqual(metadata["fish_died"], "False")
        self.assertEqual(metadata["general_comments"], "before")
        self.assertEqual(metadata["AOM_anatomy"], "40-70")
        self.assertEqual(self.remembered[0]["frames_per_slice_anatomy"], 600)

    def test_status_is_required_and_starts_empty(self):
        """Without a fish status nothing is saved and the window stays open."""
        statuses = []
        is_closed = self.open_dialog(lambda dialog: statuses.append(dialog.fish_status_var.get()), PostRunDialog.save)
        self.assertEqual(statuses, [""])
        self.assertFalse(is_closed)
        self.assertNotIn("fish_died", self.read_metadata())
        self.assertEqual(self.remembered, [])

    def test_skip_adds_nothing(self):
        """Skipping keeps the logs as they are."""
        before = self.read_metadata()
        self.assertTrue(self.open_dialog(lambda dialog: dialog.skip_button.invoke()))
        self.assertEqual(self.read_metadata(), before)
        self.assertEqual(self.remembered, [])

    def test_failed_local_save_remembers_nothing(self):
        """If the answers cannot be saved, the window stays open and nothing is remembered."""
        with patch.object(run_files, "save_table", side_effect=OSError("disk full")):
            is_closed = self.open_dialog(lambda dialog: dialog.fish_status_var.set("alive"), PostRunDialog.save)
        self.assertFalse(is_closed)
        self.assertEqual(self.remembered, [])

    def test_try_again_copies_what_is_missing(self):
        """With the data drive gone, saving keeps the window open; trying again finishes the job."""
        errors = [OSError("network gone")]
        real_publish_run = run_files.publish_run

        def publish_once_connected(record):
            """Fail the first time.

            Args:
                record (run_files.RunRecord): Run to copy.
            """
            if errors:
                raise errors.pop()
            real_publish_run(record)

        texts = []
        with patch.object(run_files, "publish_run", publish_once_connected):
            is_closed = self.open_dialog(
                lambda dialog: dialog.fish_status_var.set("alive"),
                PostRunDialog.save,
                lambda dialog: texts.append(dialog.copy_status_var.get()),
                lambda dialog: dialog.retry_button.invoke(),
            )
        self.assertIn("network gone", texts[0])
        self.assertIn(str(self.record.local_dir), texts[0])
        self.assertTrue(is_closed)
        self.assertEqual(self.read_metadata()["fish_died"], "False")

    def test_anatomy_emptied_after_a_failed_copy_is_removed(self):
        """The second save counts: anatomy values from the first one do not reach the data drive."""

        def empty_anatomy(dialog):
            """Remove all anatomy values.

            Args:
                dialog (PostRunDialog): Open dialog.
            """
            for variable in dialog.anatomy_vars.values():
                variable.set("")

        with patch.object(run_files, "try_to_publish", return_value="network gone"):
            self.open_dialog(
                lambda dialog: dialog.fish_status_var.set("alive"), PostRunDialog.save, empty_anatomy, PostRunDialog.save
            )
        run_files.publish_run(self.record)
        metadata = self.read_metadata()
        self.assertEqual(metadata["fish_died"], "False")
        self.assertEqual(set(ANATOMY) & set(metadata), set())


class GuiAfterRunTests(unittest.TestCase):
    """What the main window passes to the popup."""

    def open_after_run(self, settings, comments):
        """Let the GUI handle the end of a run.

        Args:
            settings (dict): Remembered settings.
            comments (str): Comments typed before the run.

        Returns:
            dict: Arguments of the popup.
        """
        app = object.__new__(dots_gui.DotsGuiApp)
        app.root = SimpleNamespace(destroy=lambda: None)
        app.remembered_settings = settings
        app.current_plan = SimpleNamespace(metadata={"general_comments": comments})
        record = SimpleNamespace(stem="run1", status="complete")
        with (
            patch("dots_gui.PostRunDialog") as dialog_mock,
            patch("dots_gui.run_files.try_to_publish", return_value=None),
            patch("dots_gui.save_gui_settings") as save_mock,
        ):
            app._on_run_finished(record)
            dialog_mock.call_args.kwargs["on_saved"](ANATOMY)
        self.assertEqual(save_mock.call_args.args[0]["anatomy_params"], ANATOMY)
        self.assertEqual(save_mock.call_args.args[0]["stimuli_dir"], settings["stimuli_dir"])
        return dialog_mock.call_args.kwargs

    def test_second_run_gets_anatomy_but_not_comments_of_the_first(self):
        """Anatomy values are carried over; comments come from the current run only."""
        first = self.open_after_run({"stimuli_dir": "x"}, "first fish")
        self.assertEqual(first["anatomy_params"], dots_dialogs.DEFAULT_ANATOMY_PARAMS)
        second = self.open_after_run({"stimuli_dir": "x", "anatomy_params": ANATOMY}, None)
        self.assertEqual(second["anatomy_params"], ANATOMY)
        self.assertIsNone(second["comments"])


if __name__ == "__main__":
    unittest.main()
