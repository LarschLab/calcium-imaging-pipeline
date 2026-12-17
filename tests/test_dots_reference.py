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
        for mode, expected in reference.items():
            record = json.loads(json.dumps(dots_reference.record_run(mode)))
            with self.subTest(mode=mode, part="actions"):
                self.assertEqual(record["actions"], expected["actions"])
            for artifact, rows in expected["csvs"].items():
                with self.subTest(mode=mode, part=artifact):
                    self.assertEqual(record["csvs"][artifact], rows)


if __name__ == "__main__":
    unittest.main()
