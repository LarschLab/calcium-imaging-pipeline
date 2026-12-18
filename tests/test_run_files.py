"""Test how run files are named, saved and copied, and that nothing is lost or overwritten."""

import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import dots_gui  # noqa: E402
import run_files  # noqa: E402

START_TIME = datetime.datetime(2026, 12, 17, 14, 30, 5)
METADATA = {"fish_ID": "X000_f01", "session": 2}
STEM = "2026-12-17-1430_fX000_f01_r2"
STEM_WITH_SECONDS = "2026-12-17-143005_fX000_f01_r2"


class RunFilesTests(unittest.TestCase):
    """Every test gets an empty local folder and an empty metadata folder."""

    def setUp(self):
        """Create the folders."""
        temporary_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_dir.cleanup)
        self.local_root = Path(temporary_dir.name) / "local"
        self.meta_dir = Path(temporary_dir.name) / "drive" / "metadata"
        self.incomplete_dir = self.meta_dir / run_files.INCOMPLETE_RUNS_FOLDER
        self.incomplete_dir.mkdir(parents=True)

    def make_run(self, artifacts=run_files.RUN_ARTIFACTS):
        """Create a run with small files.

        Args:
            artifacts (tuple): CSVs to create.

        Returns:
            run_files.RunRecord: Record of the run.
        """
        record = run_files.reserve_run(self.local_root, self.meta_dir, METADATA, START_TIME, 60)
        for artifact in artifacts:
            table = pd.DataFrame([["run_status", "running"], ["AOM", "40-70"]], columns=["parameter", "value"])
            run_files.save_table(table, run_files.get_artifact_path(record.local_dir, record.stem, artifact))
        return record

    def read_metadata(self, folder, stem=STEM):
        """Read a metadata CSV.

        Args:
            folder (Path): Folder of the file.
            stem (str): Run name.

        Returns:
            dict: Parameter name to value, all as text.
        """
        table = pd.read_csv(run_files.get_artifact_path(folder, stem, "metadata"), dtype=str, keep_default_na=False)
        return dict(table.itertuples(index=False, name=None))

    def test_name_uses_start_time_fish_and_session(self):
        """The name is the start time, fish and session."""
        self.assertEqual(self.make_run().stem, STEM)

    def test_taken_name_gets_seconds_wherever_it_is_taken(self):
        """A name that exists locally, on the drive or among incomplete runs is not used again."""
        for folder in (self.local_root, self.meta_dir, self.incomplete_dir):
            with self.subTest(folder=folder.name), tempfile.TemporaryDirectory() as other_root:
                local_root = Path(other_root)
                if folder == self.local_root:
                    (local_root / STEM).mkdir()
                else:
                    taken_file = folder / f"{STEM}_block_log.csv"
                    taken_file.write_text("event,timestamp\n")
                    self.addCleanup(taken_file.unlink, missing_ok=True)
                record = run_files.reserve_run(local_root, self.meta_dir, METADATA, START_TIME, 60)
                self.assertEqual(record.stem, STEM_WITH_SECONDS)

    def test_run_does_not_start_if_both_names_are_taken(self):
        """A third run within the same second is refused."""
        self.make_run()
        self.make_run()
        with self.assertRaisesRegex(FileExistsError, "not started"):
            self.make_run()

    def test_complete_run_is_copied_to_metadata(self):
        """All CSVs of a complete run arrive unchanged; other folders stay empty."""
        record = self.make_run()
        run_files.finish_run(record, run_files.STATUS_COMPLETE)
        run_files.publish_run(record)
        for artifact in run_files.RUN_ARTIFACTS:
            copied = run_files.get_artifact_path(self.meta_dir, STEM, artifact).read_bytes()
            self.assertEqual(copied, run_files.get_artifact_path(record.local_dir, STEM, artifact).read_bytes())
        self.assertEqual(self.read_metadata(self.meta_dir), {"run_status": "complete", "AOM": "40-70"})
        self.assertEqual(list(self.incomplete_dir.iterdir()), [])

    def test_stopped_and_crashed_runs_are_copied_to_incomplete_runs(self):
        """Runs that did not finish never appear among the complete ones."""
        for status in (run_files.STATUS_STOPPED, run_files.STATUS_CRASHED):
            with self.subTest(status=status):
                record = self.make_run()
                run_files.finish_run(record, status)
                run_files.publish_run(record)
                self.assertEqual(self.read_metadata(self.incomplete_dir, record.stem)["run_status"], status)
        self.assertEqual(list(self.meta_dir.glob("*.csv")), [])

    def test_failed_copy_can_be_repeated(self):
        """A copy that breaks off half-way keeps the local files and completes on the next try."""
        record = self.make_run()
        run_files.finish_run(record, run_files.STATUS_COMPLETE)
        real_copy = run_files.shutil.copyfile
        copied_files = []

        def break_at_third_file(source, target):
            """Write half of the third file, then lose the connection."""
            if len(copied_files) == 2:
                Path(target).write_bytes(Path(source).read_bytes()[:5])
                raise OSError("network gone")
            copied_files.append(source)
            return real_copy(source, target)

        with patch.object(run_files.shutil, "copyfile", break_at_third_file), self.assertRaises(OSError):
            run_files.publish_run(record)
        self.assertEqual(len(list(self.meta_dir.glob("*.csv"))), 2)
        self.assertIsNone(record.published_dir)
        self.assertEqual(len(list(record.local_dir.glob("*.csv"))), len(run_files.RUN_ARTIFACTS))
        run_files.publish_run(record)
        self.assertEqual(len(list(self.meta_dir.glob("*.csv"))), len(run_files.RUN_ARTIFACTS))

    def test_copy_never_overwrites_a_different_file(self):
        """A foreign file with the same name stops the copy before anything is written."""
        record = self.make_run()
        run_files.finish_run(record, run_files.STATUS_COMPLETE)
        foreign_file = run_files.get_artifact_path(self.meta_dir, STEM, "trial_sequence")
        foreign_file.write_text("something else")
        with self.assertRaises(FileExistsError):
            run_files.publish_run(record)
        self.assertEqual(foreign_file.read_text(), "something else")
        self.assertEqual(list(self.meta_dir.glob("*.csv")), [foreign_file])

    def test_later_metadata_replaces_only_our_own_file(self):
        """Values added after the run reach the drive, unless someone changed the file there."""
        record = self.make_run()
        run_files.finish_run(record, run_files.STATUS_COMPLETE)
        run_files.publish_run(record)
        run_files.update_local_metadata(record, {"fish_died": False, "AOM": "57"})
        run_files.publish_run(record)
        expected = {"run_status": "complete", "AOM": "57", "fish_died": "False"}
        self.assertEqual(self.read_metadata(self.meta_dir), expected)

        metadata_file = run_files.get_artifact_path(self.meta_dir, STEM, "metadata")
        metadata_file.write_text("edited by hand")
        run_files.update_local_metadata(record, {"fish_died": True})
        with self.assertRaisesRegex(FileExistsError, "someone else"):
            run_files.publish_run(record)
        self.assertEqual(metadata_file.read_text(), "edited by hand")

    def test_failed_save_keeps_the_previous_version(self):
        """A crash while saving leaves the last good file."""
        record = self.make_run()
        path = run_files.get_artifact_path(record.local_dir, STEM, "block_log")
        before = path.read_bytes()

        def write_half_and_crash(text_file):
            """Write the start of a file, then fail."""
            text_file.write("event,time")
            raise OSError("disk full")

        with self.assertRaises(OSError):
            run_files.replace_file(path, write_half_and_crash)
        self.assertEqual(path.read_bytes(), before)

    def test_left_runs_are_found_and_recovered(self):
        """A killed run is found, known to be possibly running until its latest end, and copied as crashed."""
        record = self.make_run(("planned_blocks", "metadata"))
        during_run = START_TIME + datetime.timedelta(seconds=30)
        next_day = START_TIME + datetime.timedelta(days=1)
        left_runs = run_files.find_unpublished_runs(self.local_root)
        self.assertEqual([left_run.stem for left_run in left_runs], [STEM])
        self.assertEqual(left_runs[0], record)
        self.assertTrue(run_files.may_be_running(record, during_run))
        self.assertFalse(run_files.may_be_running(record, next_day))
        run_files.recover_run(left_runs[0])
        self.assertEqual(self.read_metadata(self.incomplete_dir)["run_status"], "crashed")
        self.assertEqual(run_files.find_unpublished_runs(self.local_root), [])

    def test_gui_copies_left_runs_only_when_asked(self):
        """At start the GUI names the runs that were left behind and copies them after a yes."""
        record = self.make_run()
        run_files.finish_run(record, run_files.STATUS_COMPLETE)
        with patch("dots_gui.messagebox.askyesno", return_value=False) as ask_mock:
            dots_gui.offer_to_copy_left_runs(self.local_root)
        self.assertIn(STEM, ask_mock.call_args.args[1])
        self.assertEqual(list(self.meta_dir.glob("*.csv")), [])
        with patch("dots_gui.messagebox.askyesno", return_value=True):
            dots_gui.offer_to_copy_left_runs(self.local_root)
        self.assertEqual(self.read_metadata(self.meta_dir)["run_status"], "complete")
        with patch("dots_gui.messagebox.askyesno") as ask_mock:
            dots_gui.offer_to_copy_left_runs(self.local_root)
        ask_mock.assert_not_called()

    def test_gui_leaves_a_run_alone_that_is_still_running(self):
        """A run that may still be running is only touched if the operator says it has ended."""
        record = self.make_run()
        record.latest_end = "2999-01-01T00:00:00"
        run_files.save_record(record)
        with patch("dots_gui.messagebox.askyesno", return_value=False) as ask_mock:
            dots_gui.offer_to_copy_left_runs(self.local_root)
        ask_mock.assert_called_once()
        self.assertEqual(run_files.load_record(record.local_dir).status, "running")
        with patch("dots_gui.messagebox.askyesno", return_value=True):
            dots_gui.offer_to_copy_left_runs(self.local_root)
        self.assertEqual(self.read_metadata(self.incomplete_dir)["run_status"], "crashed")

    def test_metadata_that_did_not_reach_the_drive_is_found(self):
        """A run whose later metadata was not copied is offered again."""
        record = self.make_run()
        run_files.finish_run(record, run_files.STATUS_COMPLETE)
        run_files.publish_run(record)
        run_files.update_local_metadata(record, {"fish_died": False})
        left_runs = run_files.find_unpublished_runs(self.local_root)
        self.assertEqual([left_run.stem for left_run in left_runs], [STEM])


if __name__ == "__main__":
    unittest.main()
