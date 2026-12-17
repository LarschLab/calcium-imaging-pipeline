import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

from dots_protocol import (  # noqa: E402
    MODE_LOOP_BLOCKS,
    MODE_LOOP_STIMULI,
    build_run_plan,
    get_mode_defaults,
    load_stimuli_catalog,
    prepare_run_config,
)
from plan_texts import explain_why_not_runnable  # noqa: E402


class RunnablePlanTests(unittest.TestCase):
    """Check which plans ScanImage can record."""

    def test_equal_blocks_can_run(self):
        """Blocks with the same number of volumes can run, also if there is only one with stimuli."""
        for n_trials_per_block, n_blocks in ((2, 3), (4, 2)):
            with self.subTest(n_trials_per_block=n_trials_per_block), tempfile.TemporaryDirectory() as folder:
                plan = self._build_block_mode_plan(self._write_stimuli(folder, "abcd"), n_trials_per_block)
                self.assertEqual(plan.planned_block_count, n_blocks)
                self.assertIsNone(explain_why_not_runnable(plan))

    def test_unequal_blocks_cannot_run(self):
        """ScanImage records the same number of volumes for every trigger."""
        with tempfile.TemporaryDirectory() as folder:
            plan = self._build_block_mode_plan(self._write_stimuli(folder, "abc"), 2)
        self.assertEqual(plan.planned_block_frame_counts, [4, 4, 2])
        self.assertIn("unequal volume counts", explain_why_not_runnable(plan))

    def test_loop_stimuli_can_run(self):
        """Loop Stimuli has no blocks that must be equal."""
        with tempfile.TemporaryDirectory() as folder:
            stimuli_dir = self._write_stimuli(folder, "ab")
            defaults = get_mode_defaults(MODE_LOOP_STIMULI)
            groups = [defaults[name] for name in ("metadata", "functional_params", "stimuli_params", "runtime")]
            prepared = prepare_run_config(MODE_LOOP_STIMULI, *groups, stimuli_dir)
            plan = build_run_plan(MODE_LOOP_STIMULI, *prepared, load_stimuli_catalog(stimuli_dir, MODE_LOOP_STIMULI))
        self.assertIsNone(explain_why_not_runnable(plan))

    def _write_stimuli(self, folder, names):
        """Write stimuli of 1 s.

        Args:
            folder (str): Where to write them.
            names (str): One letter per stimulus.

        Returns:
            Path: Folder with the stimuli.
        """
        for name in names:
            self._write_stimulus(Path(folder) / f"stim_{name}.csv", frames=60)
        return Path(folder)

    @staticmethod
    def _write_stimulus(path: Path, frames: int) -> None:
        data = pd.DataFrame(
            {
                "dot0_x": list(range(frames)),
                "dot0_y": list(range(frames)),
                "dot0_radius": [0.2] * frames,
            }
        )
        data.to_csv(path, index=False)

    @staticmethod
    def _build_block_mode_plan(
        stimuli_dir: Path,
        n_trials_per_block: int = 2,
        inter_block_pause_sec: float = 3.5,
    ):
        defaults = get_mode_defaults(MODE_LOOP_BLOCKS)
        defaults["stimuli_params"]["n_rep_stim"] = 1
        defaults["stimuli_params"]["n_trials_per_block"] = n_trials_per_block
        defaults["stimuli_params"]["pre_stim_resting_sec"] = 2.5
        defaults["stimuli_params"]["pre_stim_pause_sec"] = 0
        defaults["stimuli_params"]["post_stim_pause_sec"] = 0
        defaults["stimuli_params"]["inter_block_pause_sec"] = inter_block_pause_sec
        metadata, functional, stimuli_params, runtime = prepare_run_config(
            MODE_LOOP_BLOCKS,
            defaults["metadata"],
            defaults["functional_params"],
            defaults["stimuli_params"],
            defaults["runtime"],
            stimuli_dir,
        )
        catalog = load_stimuli_catalog(stimuli_dir, MODE_LOOP_BLOCKS)
        return build_run_plan(MODE_LOOP_BLOCKS, metadata, functional, stimuli_params, runtime, catalog)


if __name__ == "__main__":
    unittest.main()
