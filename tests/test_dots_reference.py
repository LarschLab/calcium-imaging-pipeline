"""Compare the dots runner with the stored reference of its triggers, frames and CSVs."""

import json
import unittest

from tests import dots_reference


class DotsReferenceTests(unittest.TestCase):
    """The runner must do exactly what the stored reference says."""

    maxDiff = 2000

    def test_runs_match_reference(self):
        """Every protocol gives the stored pin changes, frames and CSVs."""
        reference = json.loads(dots_reference.REFERENCE_PATH.read_text(encoding="utf-8"))
        records = json.loads(json.dumps(dots_reference.record_all_runs()))
        self.assertEqual(records.keys(), reference.keys())
        for run_name, expected in reference.items():
            record = records[run_name]
            self.assertEqual(record["csvs"].keys(), expected["csvs"].keys())
            with self.subTest(run=run_name, part="actions"):
                self.assertEqual(record["actions"], expected["actions"])
            for artifact, rows in expected["csvs"].items():
                with self.subTest(run=run_name, part=artifact):
                    self.assertEqual(record["csvs"][artifact], rows)


if __name__ == "__main__":
    unittest.main()
