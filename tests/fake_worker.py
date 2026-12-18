"""Stimulus processes for tests: the real worker on the simulated rig instead of real hardware."""

import json
import sys
import time
from pathlib import Path
from unittest.mock import patch

import dots_runner
import line_fish_alignment
import run_process
import visual_test
from tests import fake_rig

ACTIONS_FILE_NAME = "actions.json"


def run_on_fake_rig(
    plan, record, messages, stop_flag, seconds_per_frame=0.0, worker=run_process.run_worker
):
    """Run the real worker on the simulated rig and save the rig's actions.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Queue for progress messages.
        stop_flag (run_process.StopFlag): Stops the run.
        seconds_per_frame (float): Real time to spend on every frame.
        worker (callable): Worker to run.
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
        worker(plan, record, messages, stop_flag)
    rig.close_frames()
    (record.local_dir / ACTIONS_FILE_NAME).write_text(json.dumps(rig.actions), encoding="utf-8")


def run_with_frame_times(plan, record, messages, stop_flag):
    """Run on the simulated rig, and save frame times as the real rig does.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Queue for progress messages.
        stop_flag (run_process.StopFlag): Stops the run.
    """
    run_on_fake_rig(plan, record, messages, stop_flag)
    dots_runner.save_frame_intervals(record, [1 / 60] * 100)


def run_slowly(plan, record, messages, stop_flag):
    """Run on the simulated rig with 1 ms per frame, so a test can act during the run.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Queue for progress messages.
        stop_flag (run_process.StopFlag): Stops the run.
    """
    run_on_fake_rig(plan, record, messages, stop_flag, seconds_per_frame=0.001)


def run_without_progress(plan, record, messages, stop_flag):
    """Run the worker of ``--no-timeline`` on the simulated rig.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Queue that stays empty.
        stop_flag (run_process.StopFlag): Stops the run.
    """
    run_on_fake_rig(plan, record, messages, stop_flag, worker=run_process.run_worker_without_progress)


def run_visual_test_on_fake_rig(actions_path, seconds_per_frame, test, fish_orientation, messages, stop_flag):
    """Run the real visual test on the simulated rig and save the rig's actions.

    Args:
        actions_path (Path): JSON file for the actions.
        seconds_per_frame (float): Real time to spend on every frame.
        test (visual_test.VisualTest): What to show.
        fish_orientation (str): ``bottom-left`` or ``top-right``.
        messages (multiprocessing.Queue): Queue for messages to the window.
        stop_flag (run_process.StopFlag): Stops the test.
    """
    rig = fake_rig.SimulatedRig()
    simulate_flip = rig.flip

    def flip_slowly():
        """Show one frame in real time."""
        time.sleep(seconds_per_frame)
        simulate_flip()

    rig.flip = flip_slowly
    with patch.dict(sys.modules, fake_rig.build_fake_modules(rig)):
        visual_test.present_visual_test(test, fish_orientation, messages, stop_flag)
    rig.close_frames()
    actions_path.write_text(json.dumps(rig.actions), encoding="utf-8")


def ignore_stop(test, fish_orientation, messages, stop_flag):
    """Behave like a frozen process.

    Args:
        test (visual_test.VisualTest): Not used.
        fish_orientation (str): Not used.
        messages (multiprocessing.Queue): Not used.
        stop_flag (run_process.StopFlag): Not used.
    """
    time.sleep(60)


def fail_at_start(test, fish_orientation, messages, stop_flag):
    """Behave like a rig without projector.

    Args:
        test (visual_test.VisualTest): What to show.
        fish_orientation (str): ``bottom-left`` or ``top-right``.
        messages (multiprocessing.Queue): Queue for messages to the window.
        stop_flag (run_process.StopFlag): Stops the test.
    """
    with patch.object(visual_test, "Projector", side_effect=RuntimeError("no projector")):
        visual_test.present_visual_test(test, fish_orientation, messages, stop_flag)


def show_marker_until_stopped(dot_position, runtime, messages, stop_flag):
    """Behave like the orientation marker on a projector that gets no key.

    Args:
        dot_position (str): Not used.
        runtime (dict): Not used.
        messages (multiprocessing.Queue): Not used.
        stop_flag (run_process.StopFlag): Set by the GUI to close the marker.
    """
    while not run_process.is_stop_requested_or_gui_gone(stop_flag):
        time.sleep(0.01)


MARKER_STARTED = "started"
MARKER_STOPPED = "stopped"
MARKER_GAVE_UP = "gave up"
MARKER_LIFETIME_SEC = 20  # a marker that is never stopped ends by itself, so a failing test leaves nothing behind


def report_marker_end(state_path, dot_position, runtime, messages, stop_flag):
    """Behave like the marker, and write to a file when it starts and why it ended.

    Args:
        state_path (str): File that gets ``MARKER_STARTED``, then ``MARKER_STOPPED`` or ``MARKER_GAVE_UP``.
        dot_position (str): Not used.
        runtime (dict): Not used.
        messages (multiprocessing.Queue): Not used.
        stop_flag (run_process.StopFlag): Set by the GUI to close the marker.
    """
    Path(state_path).write_text(MARKER_STARTED, encoding="utf-8")
    deadline = time.monotonic() + MARKER_LIFETIME_SEC
    while not run_process.is_stop_requested_or_gui_gone(stop_flag):
        if time.monotonic() > deadline:
            Path(state_path).write_text(MARKER_GAVE_UP, encoding="utf-8")
            return
        time.sleep(0.01)
    Path(state_path).write_text(MARKER_STOPPED, encoding="utf-8")


def ignore_marker_stop(dot_position, runtime, messages, stop_flag):
    """Behave like a frozen marker process.

    Args:
        dot_position (str): Not used.
        runtime (dict): Not used.
        messages (multiprocessing.Queue): Not used.
        stop_flag (run_process.StopFlag): Not used.
    """
    time.sleep(60)


def fail_marker_at_start(dot_position, runtime, messages, stop_flag):
    """Behave like a rig without projector.

    Args:
        dot_position (str): Corner with the dot.
        runtime (dict): Rig settings.
        messages (multiprocessing.Queue): Queue for messages to the GUI.
        stop_flag (run_process.StopFlag): Closes the marker.
    """
    with patch.object(line_fish_alignment, "_open_projector_window", side_effect=RuntimeError("no projector")):
        line_fish_alignment.present_fish_alignment(dot_position, runtime, messages, stop_flag)
