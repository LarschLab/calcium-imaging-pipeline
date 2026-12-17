"""Run a planned dots experiment: trigger ScanImage, show the stimuli and save what happened.

The same sequence of events is used on the rig and in a mock run; only the rig object differs
(see `dots_rig.py`). Run files are named, saved and copied by `run_files.py`.
"""

import datetime
import sys
import time
import traceback
from pathlib import Path

import pandas as pd

import run_files
from dots_protocol import MODE_LOOP_STIMULI, plan_to_planned_block_rows, plan_to_schedule_rows
from dots_rig import (
    DEFAULT_DOT_RADIUS_CM,
    RADIUS_MODE_PER_FRAME,
    HardwareRig,
    MockRig,
    StopRequested,
    never_stop,
)

# The repository's utils.py must win over any installed package with the same name
_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT in sys.path:
    sys.path.remove(_REPO_ROOT)
sys.path.insert(0, _REPO_ROOT)

from utils import init_experiment_tree  # noqa: E402

# Saving waits for a pause of at least this length, so it can never delay the next trigger
MIN_SAVE_PAUSE_SEC = 0.5
SLOW_SAVE_SEC = 0.05
MOCK_LOCAL_RUNS_FOLDER = "local_runs"

DEFAULT_ANATOMY_PARAMS = {
    "frames_per_slice_anatomy": 90,
    "step_size_um_anatomy": 2,
    "wavelenght_anatomy": 850,
    "AOM_anatomy": 57,
}


class EventLog:
    """Events of one run, timed from the start of the run and from the start of the block."""

    def __init__(self, rig, on_progress=None):
        """Start both clocks.

        Args:
            rig (HardwareRig | MockRig): Rig that gives the time.
            on_progress (callable): Called with the current state at every event, or None.
        """
        self.rig = rig
        self.on_progress = on_progress
        self.block_num = 0
        self.block_start_unix_sec = time.time()
        self.trial_index = None
        self.run_start_sec = rig.get_time()
        self.block_start_sec = self.run_start_sec
        self.run_events = []
        self.block_events = []
        self.trial_sequence = []

    def start_block(self, block_num):
        """Restart the block clock.

        Args:
            block_num (int): Number of the block, from 0.
        """
        self.block_start_sec = self.rig.get_time()
        self.block_num = block_num
        self.block_start_unix_sec = time.time()
        self.trial_index = None

    def add(self, event_name):
        """Add an event at the current time.

        Args:
            event_name (str): Event, e.g. ``B1_start``.
        """
        time_sec = self.rig.get_time()
        self.run_events.append({"event": event_name, "timestamp": time_sec - self.run_start_sec})
        self.block_events.append({"event": event_name, "timestamp": time_sec - self.block_start_sec})
        if self.on_progress is not None:
            self.on_progress(self.get_progress(event_name))

    def start_trial(self, trial_index, stimulus):
        """Note which trial is shown.

        Args:
            trial_index (int): Number of the trial in the whole run, from 0.
            stimulus (str | Path): Stimulus for the trial sequence.
        """
        self.trial_index = trial_index
        self.trial_sequence.append(stimulus)

    def get_progress(self, event_name):
        """Describe where the run is. Each description is complete, so a lost one does not matter.

        Args:
            event_name (str): Event that just happened.

        Returns:
            dict: Event, block and trial, with clock times that another process can use.
        """
        progress = {
            "event": event_name,
            "unix_sec": time.time(),
            "block_num": self.block_num,
            "block_start_unix_sec": self.block_start_unix_sec,
            "trial_index": self.trial_index,
        }
        return progress


class RunSaver:
    """Save the event log of a running experiment on the rig PC, in pauses only."""

    def __init__(self, record, log, get_time):
        """Keep what is needed for every save.

        Args:
            record (run_files.RunRecord): Run to save.
            log (EventLog): Events of the run.
            get_time (callable): Function that returns the rig time in seconds.
        """
        self.record = record
        self.log = log
        self.get_time = get_time
        self.is_save_due = False

    def request_save(self):
        """Ask for a save in the next pause that is long enough."""
        self.is_save_due = True

    def get_pause_task(self, pause_sec):
        """Return what to do in a pause.

        Args:
            pause_sec (float): Length of the pause in seconds.

        Returns:
            callable | None: Function that saves, or None if no save is due or the pause is too short.
        """
        is_long_enough = float(pause_sec) >= MIN_SAVE_PAUSE_SEC
        task = self.save_during_run if self.is_save_due and is_long_enough else None
        return task

    def save_during_run(self):
        """Save the events so far. A slow or failing disk is noted but never ends the experiment."""
        self.is_save_due = False
        start_sec = self.get_time()
        try:
            save_events(self.record, self.log)
        except OSError as error:
            self.add_warning(f"The event log could not be saved during the run: {error}")
            return
        save_sec = self.get_time() - start_sec
        if save_sec > SLOW_SAVE_SEC:
            self.add_warning(f"Saving the event log took {save_sec * 1000:.0f} ms during a pause.")

    def add_warning(self, message):
        """Keep a problem for the operator.

        Args:
            message (str): What went wrong.
        """
        print(f"Warning: {message}")
        self.record.warnings.append(message)


def print_status(message):
    """Print a message that stands out from PsychoPy's own output.

    Args:
        message (str): Message for the terminal.
    """
    print(f"[dots_runner] {message}", flush=True)


def prepare_run(plan):
    """Create the folders of a run and fix its name.

    Args:
        plan (DotsRunPlan): What to show, when, and where to save it.

    Returns:
        run_files.RunRecord: Record of the new run.

    Raises:
        OSError: If the data drive cannot be reached or the name is taken.
    """
    record = reserve_local_run(plan, create_metadata_dir(plan))
    return record


def present_run(plan, record, should_stop=never_stop, on_progress=None):
    """Present an experiment and save it on this PC. Errors end up in the saved record.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run; its status is changed and saved.
        should_stop (callable): Checked before every frame; must return at once.
        on_progress (callable): Called with the current state at every event, or None.
    """
    is_mock = bool(plan.runtime.get("mock_mode"))
    print_status(f"starting {plan.mode} ({'mock' if is_mock else 'hardware'})")
    rig = None
    try:
        rig = MockRig(should_stop) if is_mock else HardwareRig(plan, should_stop)
        save_plan(record, plan)
    except (Exception, KeyboardInterrupt) as error:
        if rig is not None:
            rig.close()
        traceback.print_exc()
        record.error = str(error) or type(error).__name__
        record.status = run_files.STATUS_NOT_STARTED
        run_files.save_record(record)
        return
    present_and_save(plan, rig, EventLog(rig, on_progress), record)
    print_status("experiment ended")


def present_and_save(plan, rig, log, record):
    """Present the experiment, close the rig and save the events, however the presentation ends.

    Args:
        plan (DotsRunPlan): What to show and when.
        rig (HardwareRig | MockRig): Open rig.
        log (EventLog): Log to fill.
        record (run_files.RunRecord): Run to save; its status is changed.
    """
    status = run_files.STATUS_COMPLETE
    try:
        present_experiment(plan, rig, log, RunSaver(record, log, rig.get_time))
    except (StopRequested, KeyboardInterrupt):
        status = run_files.STATUS_STOPPED
        print_status("stopped by the operator")
    except Exception as error:
        status = run_files.STATUS_CRASHED
        record.error = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    if status != run_files.STATUS_COMPLETE:
        set_pins_low_or_warn(rig)
    record.n_dropped_frames = rig.get_dropped_frames()
    frame_intervals = rig.get_frame_intervals()
    close_or_warn(rig)  # before saving, so a stopped stimulus disappears at once
    # One file that cannot be saved must not hide the others, or how the run ended
    for save, values in ((save_events, log), (save_frame_intervals, frame_intervals)):
        try:
            save(record, values)
        except OSError as error:
            message = f"{save.__name__} failed at the end of the run: {error}"
            print(f"Warning: {message}")
            record.warnings.append(message)
    run_files.finish_run(record, status)


def set_pins_low_or_warn(rig):
    """Set the trigger pins low. A lost Arduino must not prevent saving.

    Args:
        rig (HardwareRig | MockRig): Open rig.
    """
    try:
        rig.set_pins_low()
    except Exception as error:
        print(f"Warning: the trigger pins could not be set low: {error}")


def close_or_warn(rig):
    """Close the rig. A failure here must not prevent saving.

    Args:
        rig (HardwareRig | MockRig): Open rig.
    """
    try:
        rig.close()
    except Exception as error:
        print(f"Warning: the rig was not closed properly: {error}")


def present_experiment(plan, rig, log, saver):
    """Present all stimuli and triggers in their planned order.

    Args:
        plan (DotsRunPlan): What to show and when.
        rig (HardwareRig | MockRig): Open rig.
        log (EventLog): Log to fill.
        saver (RunSaver): Saves the log during pauses.
    """
    if plan.mode == MODE_LOOP_STIMULI:
        present_loop_stimuli(plan, rig, log, saver)
    else:
        present_blocks(plan, rig, log, saver)


def present_loop_stimuli(plan, rig, log, saver):
    """Present the Loop Stimuli protocol, which triggers ScanImage for every stimulus.

    Args:
        plan (DotsRunPlan): What to show and when.
        rig (HardwareRig | MockRig): Open rig.
        log (EventLog): Log to fill.
        saver (RunSaver): Saves the log during pauses.
    """
    params = plan.stimuli_params
    stimuli_by_key = {stimulus.runtime_key: stimulus for stimulus in plan.stimuli_catalog}
    has_loom_markers = bool(plan.runtime.get("use_loom_markers"))

    rig.pulse_acquisition()
    log.add("B0_start")
    rig.show_blank(params.get("pre_stim_resting_sec", 0))
    for trial in plan.trials:
        event_stem = f"B0_stim{trial.trial_index}_{trial.stimulus_key}"
        log.start_trial(trial.trial_index, Path(trial.stimulus_path))
        log.add(f"B0_prestim{trial.trial_index}_pause")
        show_pause(rig, params["pre_stim_pause_sec"], saver)

        rig.pulse_acquisition()
        log.add(f"B0_acq_start_stim{trial.trial_index}")
        rig.pulse_aux()
        print(trial.stimulus_key, "started")
        log.add(event_stem)
        on_loom_start = build_loom_handler(rig, log, event_stem) if has_loom_markers else None
        rig.show_stimulus(
            stimuli_by_key[trial.stimulus_key], get_radius_mode(plan), get_fixed_radius(plan), on_loom_start
        )
        rig.pulse_aux()

        log.add(f"B0_poststim{trial.trial_index}_pause")
        saver.request_save()
        show_pause(rig, params["post_stim_pause_sec"], saver)
    log.add("B0_end")


def build_loom_handler(rig, log, event_stem):
    """Build the function that marks the start of a loom in the log and on the marker pin.

    Args:
        rig (HardwareRig | MockRig): Open rig.
        log (EventLog): Log to fill.
        event_stem (str): Event name of the stimulus.

    Returns:
        callable: Function that takes the frame number of the loom start.
    """

    def mark_loom_start(frame):
        """Log the loom start and pulse the marker pin.

        Args:
            frame (int): Frame number of the loom start.
        """
        log.add(f"{event_stem}_loom_start")
        rig.pulse_aux()
        print(f"loom presentation, frame: {frame}")

    return mark_loom_start


def present_blocks(plan, rig, log, saver):
    """Present the protocols that trigger ScanImage once per block.

    Args:
        plan (DotsRunPlan): What to show and when.
        rig (HardwareRig | MockRig): Open rig.
        log (EventLog): Log to fill.
        saver (RunSaver): Saves the log during pauses.
    """
    last_block_num = plan.planned_blocks[-1].block_num
    for block in plan.planned_blocks:
        rig.pulse_acquisition()
        log.start_block(block.block_num)
        log.add(f"B{block.block_num}_start")
        if block.block_kind == "baseline_rest":
            rig.show_blank(block.duration_sec)
        for trial_index in block.trial_indices:
            present_block_trial(plan, rig, log, saver, plan.trials[trial_index])
        log.add(f"B{block.block_num}_end")
        if block.block_num != last_block_num:
            log.add(f"B{block.block_num}_interblock_pause")
            saver.request_save()
            show_pause(rig, plan.stimuli_params["inter_block_pause_sec"], saver)


def present_block_trial(plan, rig, log, saver, trial):
    """Present one stimulus of a block with the pauses before and after it.

    Args:
        plan (DotsRunPlan): What to show and when.
        rig (HardwareRig | MockRig): Open rig.
        log (EventLog): Log to fill.
        saver (RunSaver): Saves the log during pauses.
        trial (PlannedTrial): Stimulus to show.
    """
    event_prefix = f"B{trial.block_num}"
    stimulus = next(stimulus for stimulus in plan.stimuli_catalog if stimulus.runtime_key == trial.stimulus_key)
    log.start_trial(trial.trial_index, trial.stimulus_name)
    log.add(f"{event_prefix}_prestim{trial.trial_index}_pause")
    show_pause(rig, plan.stimuli_params["pre_stim_pause_sec"], saver)

    rig.set_aux(1)
    print(trial.stimulus_name, "started")
    log.add(f"{event_prefix}_stim{trial.trial_index}_{trial.stimulus_name}")
    rig.show_stimulus(stimulus, get_radius_mode(plan), get_fixed_radius(plan))
    rig.set_aux(0)

    log.add(f"{event_prefix}_poststim{trial.trial_index}_pause")
    show_pause(rig, plan.stimuli_params["post_stim_pause_sec"], saver)


def show_pause(rig, pause_sec, saver):
    """Show a pause, and save the log in it if a save is due and the pause is long enough.

    Args:
        rig (HardwareRig | MockRig): Open rig.
        pause_sec (float): Length of the pause in seconds.
        saver (RunSaver): Saves the log.
    """
    rig.show_blank(pause_sec, task=saver.get_pause_task(pause_sec))


def get_radius_mode(plan):
    """Return where the dot radius comes from.

    Args:
        plan (DotsRunPlan): Plan with the radius mode in ``runtime``.

    Returns:
        str: ``per_frame`` to use the stimulus file, else a fixed radius is used.
    """
    default_mode = "fixed" if plan.mode == MODE_LOOP_STIMULI else RADIUS_MODE_PER_FRAME
    radius_mode = plan.runtime.get("dot_radius_mode", default_mode)
    return radius_mode


def get_fixed_radius(plan):
    """Return the dot radius for stimuli that do not use the radii in their file.

    Args:
        plan (DotsRunPlan): Plan with a radius in ``stimuli_params`` or ``runtime``.

    Returns:
        float: Radius in cm.
    """
    runtime_radius = plan.runtime.get("dot_radius_cm")
    form_radius = plan.stimuli_params.get("dot_radius_cm")
    candidates = [runtime_radius, form_radius] if plan.mode == MODE_LOOP_STIMULI else [form_radius, runtime_radius]
    radius_cm = float(next((radius for radius in candidates if radius), DEFAULT_DOT_RADIUS_CM))
    return radius_cm


def create_metadata_dir(plan):
    """Create the folder tree of the fish.

    Args:
        plan (DotsRunPlan): Plan with the fish ID and the data root.

    Returns:
        Path: Metadata folder of the fish.
    """
    if plan.runtime.get("mock_mode"):
        base_dir = Path(plan.runtime["mock_output_root"])
    else:
        base_dir = Path(plan.runtime["data_path"]) / str(plan.metadata["experimenter"])
    data_root_suffix = plan.runtime.get("data_root_suffix")
    if data_root_suffix:
        base_dir = base_dir / data_root_suffix
    meta_dir = init_experiment_tree(base_dir, str(plan.metadata["fish_ID"]))["raw_2p_metadata"]
    print_status(f"metadata folder: {meta_dir}")
    return meta_dir


def reserve_local_run(plan, meta_dir):
    """Fix the name of the run and create its folder on this PC.

    Args:
        plan (DotsRunPlan): Plan with the fish ID and session.
        meta_dir (Path): Metadata folder of the fish on the data drive.

    Returns:
        run_files.RunRecord: Record of the new run.
    """
    default_root = run_files.LOCAL_RUNS_DIR
    if plan.runtime.get("mock_mode"):
        default_root = Path(plan.runtime["mock_output_root"]) / MOCK_LOCAL_RUNS_FOLDER
    local_root = Path(plan.runtime.get("local_runs_dir", default_root))
    record = run_files.reserve_run(
        local_root, meta_dir, plan.metadata, datetime.datetime.now(), plan.total_duration_sec
    )
    print_status(f"saving on this PC in {record.local_dir}")
    return record


def save_plan(record, plan):
    """Save the plan and all settings on this PC, before the first trigger.

    Args:
        record (run_files.RunRecord): Run to save.
        plan (DotsRunPlan): Plan to save.
    """
    tables = {
        "planned_blocks": pd.DataFrame(plan_to_planned_block_rows(plan)),
        "planned_schedule": pd.DataFrame(plan_to_schedule_rows(plan)),
        run_files.METADATA_ARTIFACT: pd.DataFrame(
            build_metadata_rows(plan, record.status), columns=["parameter", "value"]
        ),
    }
    for artifact, table in tables.items():
        run_files.save_table(table, run_files.get_artifact_path(record.local_dir, record.stem, artifact))


def save_events(record, log):
    """Save the events so far on this PC.

    Args:
        record (run_files.RunRecord): Run to save.
        log (EventLog): Events to save.
    """
    tables = {
        "experiment_log": pd.DataFrame(log.run_events, columns=["event", "timestamp"]),
        "block_log": pd.DataFrame(log.block_events, columns=["event", "timestamp"]),
        "trial_sequence": pd.DataFrame(log.trial_sequence, columns=["stimulus"]),
    }
    for artifact, table in tables.items():
        run_files.save_table(table, run_files.get_artifact_path(record.local_dir, record.stem, artifact))


def save_frame_intervals(record, frame_intervals):
    """Save the time between frames on this PC, to look into late frames later. It is not copied.

    Args:
        record (run_files.RunRecord): Run to save.
        frame_intervals (list[float]): Intervals in seconds. Nothing is saved if empty.
    """
    if not frame_intervals:
        return
    table = pd.DataFrame({"frame_interval_sec": frame_intervals})
    run_files.save_table(table, run_files.get_artifact_path(record.local_dir, record.stem, "frame_intervals"))


def build_metadata_rows(plan, run_status):
    """List all settings of a run.

    Args:
        plan (DotsRunPlan): Plan with the settings.
        run_status (str): One of the ``STATUS_`` values of `run_files.py`.

    Returns:
        list[tuple]: Parameter names and values.
    """
    block_durations = ", ".join(f"{block.duration_sec:.6f}" for block in plan.planned_blocks)
    block_frame_counts = ", ".join(str(frame_count) for frame_count in plan.planned_block_frame_counts)
    run_values = {
        "dots_mode": plan.mode,
        "planned_total_duration_sec": round(plan.total_duration_sec, 6),
        "planned_total_trials": plan.total_trials,
        "planned_block_count": plan.planned_block_count,
        "planned_block_durations_sec": block_durations,
        "planned_block_frame_counts": block_frame_counts,
        "planned_total_acquisition_frames": plan.planned_total_acquisition_frames,
        "planned_order_locked": True,
        "mock_mode": bool(plan.runtime.get("mock_mode")),
        "run_status": run_status,
    }
    rows = []
    for values in (plan.metadata, run_values, plan.stimuli_params, plan.functional_params):
        rows.extend(values.items())
    return rows


def publish_or_warn(record):
    """Copy a run to the data drive. If that fails, say where the files are.

    Args:
        record (run_files.RunRecord): Ended run.
    """
    try:
        run_files.publish_run(record)
    except OSError as error:
        print(f"Warning: the run was not copied to the data drive: {error}")
        print(f"All files are in {record.local_dir}")


def ask_post_run_metadata(record, plan):
    """Ask for the fish's status and the anatomy settings, and add them to the metadata.

    Args:
        record (run_files.RunRecord): Ended run.
        plan (DotsRunPlan): Plan with the metadata shown in the dialog.
    """
    new_values = {"fish_died": False, **DEFAULT_ANATOMY_PARAMS}
    if not plan.runtime.get("mock_mode"):
        new_values = show_post_run_dialogs(plan)
        if new_values is None:
            return
    run_files.update_local_metadata(record, new_values)
    publish_or_warn(record)


def show_post_run_dialogs(plan):
    """Show the PsychoPy dialogs after a run.

    Args:
        plan (DotsRunPlan): Plan with the metadata to show.

    Returns:
        dict | None: Edited values, or None if a dialog was cancelled.
    """
    from psychopy import gui  # only on the rig

    metadata = {**plan.metadata, "fish_died": False}
    anatomy_params = dict(DEFAULT_ANATOMY_PARAMS)
    # The fish ID and session are part of the file names, which are fixed when the run starts
    metadata_dialog = gui.DlgFromDict(metadata, title="Metadata", sortKeys=False, fixed=["fish_ID", "session"])
    if not metadata_dialog.OK:
        return None
    anatomy_dialog = gui.DlgFromDict(anatomy_params, title="Anatomy", sortKeys=False)
    if not anatomy_dialog.OK:
        return None
    new_values = {**metadata, **anatomy_params}
    return new_values
