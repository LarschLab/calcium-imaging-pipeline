"""Record what the dots runner does, so later changes can be compared with it.

The real runner is run on real stimulus files with the simulated rig of ``fake_rig.py``. Every
trigger pin change, every drawn frame and every CSV is recorded, including the final metadata.

Rewrite the stored reference only when a change in behaviour is intended:
    python -m tests.dots_reference --write
"""

import argparse
import contextlib
import csv
import io
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "visual_stimulation"))

import dots_dialogs  # noqa: E402
import dots_protocol  # noqa: E402
import dots_runner  # noqa: E402
import run_files  # noqa: E402
from tests.fake_rig import SimulatedRig, build_fake_modules  # noqa: E402

REFERENCE_PATH = Path(__file__).with_name("reference") / "dots_runs.json"
SHUFFLE_SEED = 7
TIME_DECIMALS = 6
MOCK_PREFIX = "mock "
# Unequal pauses: a mix-up between the pauses before and after a stimulus changes the record
TEST_PAUSES = {"pre_stim_pause_sec": 1.0, "post_stim_pause_sec": 2.0, "inter_block_pause_sec": 3.0}
TEST_REPETITIONS = {"n_rep_stim": 2, "n_trials_per_block": 4}


def build_reference_plan(mode, output_root, mock_mode=False):
    """Build a short, fixed plan from the sample stimuli.

    Args:
        mode (str): Protocol, one of ``dots_protocol.MODE_CHOICES``.
        output_root (Path): Folder that takes the place of the data drive.
        mock_mode (bool): Whether the run only simulates the rig.

    Returns:
        dots_protocol.DotsRunPlan: Plan with unequal pauses and a fixed stimulus order.
    """
    config = dots_protocol.get_mode_defaults(mode)
    config["metadata"].update({"experiment_date": "2026-01-01-1200", "fish_birth": None, "fish_ID": "X000_f01"})
    config["stimuli_params"].update({**TEST_PAUSES, **TEST_REPETITIONS})
    config["runtime"].update(
        {
            "data_path": str(output_root / "data_drive"),
            "mock_mode": mock_mode,
            "mock_output_root": str(output_root / "mock_runs"),
            "local_runs_dir": str(output_root / "local_runs"),
            "stimulus_shuffle_seed": SHUFFLE_SEED,
        }
    )
    stimuli_dir = dots_protocol.SAMPLE_STIMULI_DIR
    prepared = dots_protocol.prepare_run_config(
        mode,
        config["metadata"],
        config["functional_params"],
        config["stimuli_params"],
        config["runtime"],
        stimuli_dir,
    )
    plan = dots_protocol.build_run_plan(mode, *prepared, dots_protocol.load_stimuli_catalog(stimuli_dir, mode))
    return plan


def run_in_this_process(plan):
    """Do everything the GUI does for a run, but without a second process.

    Args:
        plan (dots_protocol.DotsRunPlan): What to show and when.

    Returns:
        run_files.RunRecord: Record of the ended run.
    """
    record = dots_runner.prepare_run(plan)
    dots_runner.present_run(plan, record)
    if record.status != run_files.STATUS_NOT_STARTED:
        run_files.try_to_publish(record)
        run_files.update_local_metadata(record, {"fish_died": False, **dots_dialogs.DEFAULT_ANATOMY_PARAMS})
        run_files.try_to_publish(record)
    return record


def read_run_csvs(meta_dir):
    """Read all CSVs of one run, independent of run time and machine.

    Args:
        meta_dir (Path): Folder with the CSVs of a single run.

    Returns:
        dict: Artifact name (e.g. ``block_log``) to its rows.
    """
    tables = {}
    for csv_path in sorted(meta_dir.glob("*.csv")):
        artifact = csv_path.stem.split("X000_f01_", 1)[1]
        text = csv_path.read_text(encoding="utf-8").replace(str(REPO_ROOT), "<repo>").replace("\\", "/")
        rows = list(csv.reader(io.StringIO(text)))
        if rows[0] == ["event", "timestamp"]:
            # The last digits of a float depend on the order of additions
            rows[1:] = [[event, f"{float(timestamp):.{TIME_DECIMALS}f}"] for event, timestamp in rows[1:]]
        tables[artifact] = rows
    return tables


def record_run(mode, mock_mode=False):
    """Run one protocol on the simulated rig and record what it did.

    Args:
        mode (str): Protocol, one of ``dots_protocol.MODE_CHOICES``.
        mock_mode (bool): Whether to record a mock run, which has no actions.

    Returns:
        dict: ``actions`` (pin changes and frames in order) and ``csvs``.
    """
    rig = SimulatedRig()
    with tempfile.TemporaryDirectory() as output_root:
        plan = build_reference_plan(mode, Path(output_root), mock_mode)
        with (
            patch.dict(sys.modules, build_fake_modules(rig)),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            run = run_in_this_process(plan)
        rig.close_frames()
        record = {"actions": rig.actions, "csvs": read_run_csvs(run.published_dir)}
    return record


def record_all_runs():
    """Record every protocol, on the simulated rig and as a mock run.

    Returns:
        dict: Run name to its record. Mock runs are named ``mock <protocol>``.
    """
    records = {mode: record_run(mode) for mode in dots_protocol.MODE_CHOICES}
    records.update({f"{MOCK_PREFIX}{mode}": record_run(mode, mock_mode=True) for mode in dots_protocol.MODE_CHOICES})
    return records


def main():
    """Rewrite the stored reference when asked to with ``--write``."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", required=True, help="Replace the stored reference.")
    parser.parse_args()
    REFERENCE_PATH.parent.mkdir(exist_ok=True)
    REFERENCE_PATH.write_text(json.dumps(record_all_runs(), indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {REFERENCE_PATH}")


if __name__ == "__main__":
    main()
