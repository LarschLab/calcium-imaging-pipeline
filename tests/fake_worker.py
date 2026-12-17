"""Stimulus processes for tests: the real worker on the simulated rig instead of real hardware."""

import json
import sys
import time
from unittest.mock import patch

import run_process
from tests import fake_rig

ACTIONS_FILE_NAME = "actions.json"


def run_on_fake_rig(plan, record, messages, stop_flag, seconds_per_frame=0.0):
    """Run the real worker on the simulated rig and save the rig's actions.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Queue for progress messages.
        stop_flag (run_process.StopFlag): Stops the run.
        seconds_per_frame (float): Real time to spend on every frame.
    """
    rig = fake_rig.SimulatedRig()
    if seconds_per_frame:
        simulate_flip = rig.flip

        def flip_slowly():
            """Show one frame in real time."""
            time.sleep(seconds_per_frame)
            simulate_flip()

        rig.flip = flip_slowly
    with patch.dict(sys.modules, fake_rig.build_fake_modules(rig)):
        run_process.run_worker(plan, record, messages, stop_flag)
    rig.close_frames()
    (record.local_dir / ACTIONS_FILE_NAME).write_text(json.dumps(rig.actions), encoding="utf-8")


def run_slowly(plan, record, messages, stop_flag):
    """Run on the simulated rig with 1 ms per frame, so a test can act during the run.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Queue for progress messages.
        stop_flag (run_process.StopFlag): Stops the run.
    """
    run_on_fake_rig(plan, record, messages, stop_flag, seconds_per_frame=0.001)
