"""Plan a dots experiment: defaults, stimulus files, order of trials, blocks and their timing.

Nothing here shows a stimulus or writes a file. `dots_runner.py` presents the plan that is built here.
"""

from __future__ import annotations  # the rig runs an older Python, which cannot read `int | None`

import copy
import datetime as dt
import math
import random
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from dots_defaults import (
    CONTINUOUS_SESSION_DEFAULTS,
    LOOP_BLOCKS_DEFAULTS,
    LOOP_STIMULI_DEFAULTS,
    MOCK_OUTPUT_ROOT,
    VISUAL_STIMULATION_DIR,
)

FPS = 60
STIMULUS_MEDIA_CSV = "csv"
STIMULUS_MEDIA_VIDEO = "video"
SUPPORTED_STIMULUS_SUFFIXES = {".csv", ".mp4"}
COLUMNS_PER_DOT = 3  # x, y and radius, for files whose columns are not named dot0_x, dot0_y, ...
MICROSCOPE_BASE_FRAME_RATE_HZ = 30
EXPERIMENT_DATE_FORMAT = "%Y-%m-%d-%H%M"
BIRTH_DATE_FORMAT = "%Y-%m-%d"
SORT_NUMBER_WITHOUT_DIGITS = 10**9  # file names without a number come last
CSV_DECIMALS = 6
# Recorded blocks last 0.32 % longer than planned, because the projector shows about 59.8 instead of
# 60 frames per second (23 runs from May to December 2026, event logs in 01_raw/2p/metadata)
PROJECTOR_LAG_FRACTION = 0.0032
# Recording goes on this long after the block has ended. The 23 measured blocks differ by 0.5 s, so 2 s is
# enough (requirement C2 in docs/dots-gui-update/spec.md)
VOLUME_BUFFER_SPARE_SEC = 2.0
# ScanImage needs time to save a block before it accepts the next trigger. Runs with a gap of 15 s
# recorded every block (1840 volumes, L989_f05 and L989_f06); shorter gaps are untested
SHORTEST_TESTED_GAP_SEC = 15.0
SAMPLE_STIMULI_DIR = VISUAL_STIMULATION_DIR / "sample_stimuli" / "dots_mock"

BLOCK_KIND_BASELINE = "baseline_rest"
BLOCK_KIND_STIMULI = "stimulus_block"

MODE_LOOP_STIMULI = "loop_stimuli"
MODE_LOOP_BLOCKS = "loop_blocks"
MODE_CONTINUOUS_SESSION = "continuous_session"

MODE_LABELS = {
    MODE_LOOP_STIMULI: "Loop Stimuli",
    MODE_LOOP_BLOCKS: "Loop Blocks",
    MODE_CONTINUOUS_SESSION: "Continuous Session",
}

MODE_CHOICES = (
    MODE_LOOP_STIMULI,
    MODE_LOOP_BLOCKS,
    MODE_CONTINUOUS_SESSION,
)

DEFAULTS_BY_MODE = {
    MODE_LOOP_STIMULI: LOOP_STIMULI_DEFAULTS,
    MODE_LOOP_BLOCKS: LOOP_BLOCKS_DEFAULTS,
    MODE_CONTINUOUS_SESSION: CONTINUOUS_SESSION_DEFAULTS,
}


@dataclass(frozen=True)
class StimulusSpec:
    """One stimulus file.

    Attributes:
        runtime_key: Identifies the stimulus in a plan: the full path for Loop Stimuli, else the file stem.
        display_name: File stem.
        path: Stimulus file.
        frame_count: Number of frames at ``FPS``.
        n_dots: Number of dots, 0 for a video.
        duration_sec: Duration.
        data_frame: Dot positions with one row per frame, None for a video.
        media_type: ``STIMULUS_MEDIA_CSV`` or ``STIMULUS_MEDIA_VIDEO``.
    """

    runtime_key: str
    display_name: str
    path: Path
    frame_count: int
    n_dots: int
    duration_sec: float
    data_frame: pd.DataFrame | None = None
    media_type: str = STIMULUS_MEDIA_CSV


@dataclass(frozen=True)
class PlannedTrial:
    """One presentation of a stimulus.

    Attributes:
        trial_index: Number in the whole run, from 0.
        block_num: Block it belongs to.
        stimulus_key: ``runtime_key`` of the stimulus.
        stimulus_name: Name of the stimulus.
        stimulus_path: Stimulus file.
        frame_count: Number of frames.
        n_dots: Number of dots.
        duration_sec: Duration without pauses.
        media_type: Type of the stimulus file.
    """

    trial_index: int
    block_num: int
    stimulus_key: str
    stimulus_name: str
    stimulus_path: Path
    frame_count: int
    n_dots: int
    duration_sec: float
    media_type: str = STIMULUS_MEDIA_CSV


@dataclass(frozen=True)
class PlannedBlock:
    """One recording of ScanImage.

    Attributes:
        block_num: Number, from 0.
        trial_indices: Trials in this block, empty for the baseline.
        start_sec: Start in the run.
        end_sec: End in the run.
        duration_sec: Duration.
        acquisition_frame_count: Volumes that fit into the block, without buffer.
        block_kind: ``BLOCK_KIND_BASELINE`` or ``BLOCK_KIND_STIMULI``.
    """

    block_num: int
    trial_indices: list[int]
    start_sec: float
    end_sec: float
    duration_sec: float
    acquisition_frame_count: int
    block_kind: str = BLOCK_KIND_STIMULI


@dataclass(frozen=True)
class TimelineSegment:
    """One pause, stimulus or trigger in the schedule.

    Attributes:
        order: Position in the schedule, from 0.
        kind: ``rest``, ``prestim_pause``, ``stimulus``, ``poststim_pause``, ``interblock_pause`` or ``trigger``.
        start_sec: Start in the run.
        duration_sec: Duration, 0 for a trigger.
        label: Text for the operator, or the event name of a trigger.
        trial_index: Trial it belongs to, or None.
        block_num: Block it belongs to, or None.
        stimulus_key: Stimulus it belongs to, or None.
        stimulus_name: Name of that stimulus, or None.
        stimulus_path: File of that stimulus, or None.
    """

    order: int
    kind: str
    start_sec: float
    duration_sec: float
    label: str
    trial_index: int | None = None
    block_num: int | None = None
    stimulus_key: str | None = None
    stimulus_name: str | None = None
    stimulus_path: str | None = None

    @property
    def end_sec(self):
        """End in the run.

        Returns:
            float: Time in seconds.
        """
        return self.start_sec + self.duration_sec


@dataclass(frozen=True)
class DotsRunPlan:
    """Everything that is decided before a run starts.

    Attributes:
        mode: Protocol.
        metadata: Fish and experiment.
        functional_params: Microscope settings.
        stimuli_params: Pauses, repetitions and blocks.
        runtime: Rig settings.
        stimuli_catalog: Stimulus files.
        trials: Presentations in their order.
        planned_blocks: Blocks in their order.
        timeline: Schedule of the run.
        total_duration_sec: Planned duration of the run.
    """

    mode: str
    metadata: dict
    functional_params: dict
    stimuli_params: dict
    runtime: dict
    stimuli_catalog: list[StimulusSpec]
    trials: list[PlannedTrial]
    planned_blocks: list[PlannedBlock]
    timeline: list[TimelineSegment]
    total_duration_sec: float

    @property
    def total_trials(self):
        """Number of presentations.

        Returns:
            int: Number of trials.
        """
        return len(self.trials)

    @property
    def planned_block_count(self):
        """Number of blocks with the baseline.

        Returns:
            int: Number of blocks.
        """
        return len(self.planned_blocks)

    @property
    def planned_block_frame_counts(self):
        """Volumes of every block, without buffer.

        Returns:
            list[int]: Volumes per block.
        """
        return [block.acquisition_frame_count for block in self.planned_blocks]

    @property
    def planned_total_acquisition_frames(self):
        """Volumes of all blocks together, without buffer.

        Returns:
            int: Number of volumes.
        """
        return sum(self.planned_block_frame_counts)


def derive_functional_framerate(functional_params):
    """Compute how many volumes the microscope records per second.

    Args:
        functional_params (dict): Microscope settings with ``n_frames`` per plane and ``n_slices``.

    Returns:
        float: Volumes per second.

    Raises:
        ValueError: If a number is missing or not positive.
    """
    n_frames = float(functional_params.get("n_frames", 0))
    n_slices = float(functional_params.get("n_slices", 0))
    if n_frames <= 0 or n_slices <= 0:
        raise ValueError("n_frames and n_slices must be greater than 0 to derive framerate")
    volume_rate_hz = MICROSCOPE_BASE_FRAME_RATE_HZ / n_frames / n_slices
    return volume_rate_hz


def normalize_session(value):
    """Check the session number.

    Args:
        value (object): Typed or remembered session.

    Returns:
        int: Session number.

    Raises:
        ValueError: If it is not a whole number from 1.
    """
    is_digits = isinstance(value, str) and value.strip().isdigit()
    is_whole_number = isinstance(value, int) and not isinstance(value, bool)
    session = int(value) if is_digits or is_whole_number else 0
    if session < 1:
        raise ValueError("session must be an integer greater than or equal to 1")
    return session


def get_mode_defaults(mode):
    """Copy the defaults of a protocol.

    Args:
        mode (str): Protocol.

    Returns:
        dict: ``metadata``, ``stimuli_params``, ``functional_params`` and ``runtime``, each a dict.

    Raises:
        ValueError: If the protocol does not exist.
    """
    if mode not in DEFAULTS_BY_MODE:
        raise ValueError(f"Unsupported dots mode: {mode}")
    defaults = copy.deepcopy(DEFAULTS_BY_MODE[mode])
    defaults["metadata"]["experiment_date"] = dt.datetime.now().strftime(EXPERIMENT_DATE_FORMAT)
    return defaults


def load_stimuli_catalog(stimuli_dir, mode):
    """Load all stimuli of a folder.

    Args:
        stimuli_dir (str | Path): Folder with CSV and MP4 files.
        mode (str): Protocol. Loop Stimuli shows the files in the order of the numbers in their names.

    Returns:
        list[StimulusSpec]: Stimuli in the order of the files.

    Raises:
        ValueError: If there are no stimuli, a file cannot be used, or two files have the same key.
    """
    stimuli_path = Path(stimuli_dir)
    is_loop_stimuli = mode == MODE_LOOP_STIMULI
    file_paths = [
        path
        for path in stimuli_path.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_STIMULUS_SUFFIXES
    ]
    file_paths.sort(key=_numeric_sort_key if is_loop_stimuli else _name_sort_key)
    if not file_paths:
        raise ValueError(f"No stimulus CSV/MP4 files found in {stimuli_path}")

    catalog = []
    runtime_keys = set()
    for file_path in file_paths:
        runtime_key = str(file_path) if is_loop_stimuli else file_path.stem
        if runtime_key in runtime_keys:
            raise ValueError(f"Duplicate stimulus key '{runtime_key}' from files in {stimuli_path}")
        runtime_keys.add(runtime_key)
        is_csv = file_path.suffix.lower() == ".csv"
        catalog.append(_load_csv_stimulus(file_path, runtime_key) if is_csv else _load_video(file_path, runtime_key))
    return catalog


def _load_csv_stimulus(file_path, runtime_key):
    """Load a stimulus made of dots.

    Args:
        file_path (Path): CSV with one row per frame.
        runtime_key (str): Key of the stimulus.

    Returns:
        StimulusSpec: Stimulus with its positions.

    Raises:
        ValueError: If the file has no rows.
    """
    data_frame = pd.read_csv(file_path)
    if data_frame.empty:
        raise ValueError(f"Stimulus file is empty: {file_path}")
    stimulus = StimulusSpec(
        runtime_key=runtime_key,
        display_name=file_path.stem,
        path=file_path,
        frame_count=len(data_frame),
        n_dots=_infer_n_dots(data_frame),
        duration_sec=len(data_frame) / FPS,
        data_frame=data_frame,
        media_type=STIMULUS_MEDIA_CSV,
    )
    return stimulus


def _load_video(file_path, runtime_key):
    """Describe a video without loading its frames.

    Args:
        file_path (Path): MP4 file.
        runtime_key (str): Key of the stimulus.

    Returns:
        StimulusSpec: Stimulus without positions.
    """
    duration_sec = _read_video_duration_sec(file_path)
    stimulus = StimulusSpec(
        runtime_key=runtime_key,
        display_name=file_path.stem,
        path=file_path,
        frame_count=max(1, round(duration_sec * FPS)),
        n_dots=0,
        duration_sec=duration_sec,
        data_frame=None,
        media_type=STIMULUS_MEDIA_VIDEO,
    )
    return stimulus


def prepare_run_config(mode, metadata, functional_params, stimuli_params, runtime, stimuli_dir):
    """Fill in everything that follows from the typed settings.

    Args:
        mode (str): Protocol.
        metadata (dict): Fish and experiment.
        functional_params (dict): Microscope settings.
        stimuli_params (dict): Pauses, repetitions and blocks.
        runtime (dict): Rig settings.
        stimuli_dir (str | Path): Folder with the stimuli.

    Returns:
        tuple[dict, dict, dict, dict]: New metadata, functional, stimulus and rig settings.

    Raises:
        ValueError: If a setting cannot be used.
    """
    metadata = copy.deepcopy(metadata)
    functional_params = copy.deepcopy(functional_params)
    runtime = copy.deepcopy(runtime)

    now_text = dt.datetime.now().strftime(EXPERIMENT_DATE_FORMAT)
    metadata["experiment_date"] = metadata.get("experiment_date") or now_text
    metadata["session"] = normalize_session(metadata.get("session", 1))
    metadata["fish_orientation"] = metadata.get("fish_orientation") or "bottom-left"
    metadata["path_to_stimuli"] = str(Path(stimuli_dir))
    metadata["fish_age_dpf"] = compute_fish_age_days(metadata.get("fish_birth"))

    runtime["stimuli_dir"] = str(Path(stimuli_dir))
    runtime["mode"] = mode
    runtime["mock_mode"] = bool(runtime.get("mock_mode", False))
    runtime["mock_output_root"] = str(Path(runtime.get("mock_output_root", MOCK_OUTPUT_ROOT)))
    functional_params["framerate"] = derive_functional_framerate(functional_params)
    return metadata, functional_params, copy.deepcopy(stimuli_params), runtime


class _ScheduleBuilder:
    """Put blocks, trials and pauses one after the other, and keep the time."""

    def __init__(self, stimuli_params, stimuli_catalog, volume_rate_hz):
        """Start an empty schedule.

        Args:
            stimuli_params (dict): Pauses in seconds.
            stimuli_catalog (list[StimulusSpec]): Stimuli that can be shown.
            volume_rate_hz (float): Volumes per second.
        """
        self.pre_pause_sec = float(stimuli_params.get("pre_stim_pause_sec", 0))
        self.post_pause_sec = float(stimuli_params.get("post_stim_pause_sec", 0))
        self.block_pause_sec = float(stimuli_params.get("inter_block_pause_sec", 0))
        self.stimulus_by_key = {stimulus.runtime_key: stimulus for stimulus in stimuli_catalog}
        self.volume_rate_hz = volume_rate_hz
        self.time_sec = 0.0
        self.timeline = []
        self.trials = []
        self.blocks = []

    def compute_duration(self, stimulus_keys):
        """Compute how long some stimuli take with their pauses.

        Args:
            stimulus_keys (list[str]): Stimuli.

        Returns:
            float: Duration in seconds.
        """
        duration_sec = sum(
            self.pre_pause_sec + self.stimulus_by_key[key].duration_sec + self.post_pause_sec for key in stimulus_keys
        )
        return duration_sec

    def add_phase(self, kind, duration_sec, label, **place):
        """Add a pause or a stimulus. One without duration is left out.

        Args:
            kind (str): Kind of the segment.
            duration_sec (float): Duration.
            label (str): Text for the operator.
            **place (object): Block, trial and stimulus of the segment.
        """
        if duration_sec <= 0:
            return
        self.timeline.append(
            TimelineSegment(len(self.timeline), kind, self.time_sec, float(duration_sec), label, **place)
        )
        self.time_sec += float(duration_sec)

    def add_trigger(self, event_name, **place):
        """Add a trigger, which takes no time in the plan.

        Args:
            event_name (str): Name of the event.
            **place (object): Block, trial and stimulus of the trigger.
        """
        self.timeline.append(TimelineSegment(len(self.timeline), "trigger", self.time_sec, 0.0, event_name, **place))

    def add_trial(self, block_num, stimulus_key):
        """Add a stimulus with its pauses and triggers.

        Args:
            block_num (int): Block of the trial.
            stimulus_key (str): Stimulus to show.

        Returns:
            int: Number of the trial.
        """
        stimulus = self.stimulus_by_key[stimulus_key]
        trial_index = len(self.trials)
        self.trials.append(
            PlannedTrial(
                trial_index=trial_index,
                block_num=block_num,
                stimulus_key=stimulus.runtime_key,
                stimulus_name=stimulus.display_name,
                stimulus_path=stimulus.path,
                frame_count=stimulus.frame_count,
                n_dots=stimulus.n_dots,
                duration_sec=stimulus.duration_sec,
                media_type=stimulus.media_type,
            )
        )
        place = {
            "trial_index": trial_index,
            "block_num": block_num,
            "stimulus_key": stimulus.runtime_key,
            "stimulus_name": stimulus.display_name,
            "stimulus_path": str(stimulus.path),
        }
        self.add_phase("prestim_pause", self.pre_pause_sec, f"Trial {trial_index + 1} pre-pause", **place)
        self.add_trigger(f"B{block_num}_acq_start_stim{trial_index}", **place)
        self.add_trigger(f"B{block_num}_aux_pulse_stim{trial_index}", **place)
        self.add_phase("stimulus", stimulus.duration_sec, stimulus.display_name, **place)
        self.add_trigger(f"B{block_num}_aux_pulse_end_stim{trial_index}", **place)
        self.add_phase("poststim_pause", self.post_pause_sec, f"Trial {trial_index + 1} post-pause", **place)
        return trial_index

    def finish_block(self, block_num, start_sec, trial_indices, block_kind):
        """End a block at the current time.

        Args:
            block_num (int): Number of the block.
            start_sec (float): Start of the block.
            trial_indices (list[int]): Trials in the block.
            block_kind (str): ``BLOCK_KIND_BASELINE`` or ``BLOCK_KIND_STIMULI``.
        """
        self.add_trigger(f"B{block_num}_end", block_num=block_num)
        duration_sec = self.time_sec - start_sec
        self.blocks.append(
            PlannedBlock(
                block_num=block_num,
                trial_indices=trial_indices,
                start_sec=start_sec,
                end_sec=self.time_sec,
                duration_sec=duration_sec,
                acquisition_frame_count=math.ceil(duration_sec * self.volume_rate_hz),
                block_kind=block_kind,
            )
        )

    def add_baseline_block(self, duration_sec):
        """Add block 0 without stimuli, and the pause after it.

        Args:
            duration_sec (float): Duration of the baseline.
        """
        self.add_trigger("B0_start", block_num=0)
        start_sec = self.time_sec
        self.add_phase("rest", duration_sec, "Baseline rest", block_num=0)
        self.finish_block(0, start_sec, [], BLOCK_KIND_BASELINE)
        self.add_block_pause(0)

    def add_stimulus_block(self, block_num, stimulus_keys, rest_sec=0.0):
        """Add a block with stimuli.

        Args:
            block_num (int): Number of the block.
            stimulus_keys (list[str]): Stimuli in their order.
            rest_sec (float): Rest between the trigger and the start of the block, for Loop Stimuli.
        """
        self.add_trigger(f"B{block_num}_start", block_num=block_num)
        self.add_phase("rest", rest_sec, "Pre-stimulus rest", block_num=block_num)
        start_sec = self.time_sec
        trial_indices = [self.add_trial(block_num, stimulus_key) for stimulus_key in stimulus_keys]
        self.finish_block(block_num, start_sec, trial_indices, BLOCK_KIND_STIMULI)

    def add_block_pause(self, block_num):
        """Add the pause after a block.

        Args:
            block_num (int): Block before the pause.
        """
        self.add_phase("interblock_pause", self.block_pause_sec, f"Block {block_num} pause", block_num=block_num)


def build_run_plan(mode, metadata, functional_params, stimuli_params, runtime, stimuli_catalog):
    """Build the schedule of a run.

    Loop Stimuli has one block with all stimuli. The other protocols start with a baseline block that is as
    long as the first block with stimuli.

    Args:
        mode (str): Protocol.
        metadata (dict): Fish and experiment.
        functional_params (dict): Microscope settings.
        stimuli_params (dict): Pauses, repetitions and blocks.
        runtime (dict): Rig settings.
        stimuli_catalog (list[StimulusSpec]): Stimuli to show.

    Returns:
        DotsRunPlan: Plan with copies of all settings.

    Raises:
        ValueError: If a setting cannot be used.
    """
    functional_params = copy.deepcopy(functional_params)
    functional_params["framerate"] = derive_functional_framerate(functional_params)
    stimuli_params = copy.deepcopy(stimuli_params)
    trial_order = _build_trial_order(runtime, stimuli_params, stimuli_catalog)
    schedule = _ScheduleBuilder(stimuli_params, stimuli_catalog, functional_params["framerate"])

    if mode == MODE_LOOP_STIMULI:
        schedule.add_stimulus_block(0, trial_order, rest_sec=float(stimuli_params.get("pre_stim_resting_sec", 0)))
    else:
        block_groups = _split_into_blocks(trial_order, int(stimuli_params.get("n_trials_per_block", 1)))
        if block_groups:
            baseline_sec = schedule.compute_duration(block_groups[0])
            stimuli_params["pre_stim_resting_sec"] = baseline_sec
            schedule.add_baseline_block(baseline_sec)
        for block_num, stimulus_keys in enumerate(block_groups, start=1):
            schedule.add_stimulus_block(block_num, stimulus_keys)
            if block_num < len(block_groups):
                schedule.add_block_pause(block_num)

    functional_params["n_volumes"] = sum(block.acquisition_frame_count for block in schedule.blocks)
    plan = DotsRunPlan(
        mode=mode,
        metadata=copy.deepcopy(metadata),
        functional_params=functional_params,
        stimuli_params=stimuli_params,
        runtime=copy.deepcopy(runtime),
        stimuli_catalog=list(stimuli_catalog),
        trials=schedule.trials,
        planned_blocks=schedule.blocks,
        timeline=schedule.timeline,
        total_duration_sec=schedule.time_sec,
    )
    return plan


@dataclass(frozen=True)
class BlockVolumes:
    """Volumes to record for every block.

    Attributes:
        computed: Volumes that fit into the planned block.
        buffer: Extra volumes, so the end of the block is recorded too.
        lag_sec: How much longer the block lasts because of the projector.
        gap_sec: Time from the end of a recording to the trigger of the next block.
    """

    computed: int
    buffer: int
    lag_sec: float
    gap_sec: float

    @property
    def total(self):
        """Number to enter in ScanImage.

        Returns:
            int: Computed volumes plus buffer.
        """
        return self.computed + self.buffer


def compute_block_volumes(plan):
    """Compute how many volumes ScanImage has to record per block.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        BlockVolumes | None: None for Loop Stimuli, which triggers ScanImage for every stimulus.
    """
    if plan.mode == MODE_LOOP_STIMULI or not plan.planned_blocks:
        return None
    longest_block = max(plan.planned_blocks, key=get_block_duration)
    volume_rate_hz = float(plan.functional_params["framerate"])
    pause_sec = float(plan.stimuli_params.get("inter_block_pause_sec", 0))
    lag_sec = longest_block.duration_sec * PROJECTOR_LAG_FRACTION
    buffer = math.ceil((lag_sec + VOLUME_BUFFER_SPARE_SEC) * volume_rate_hz)
    recording_sec = (longest_block.acquisition_frame_count + buffer) / volume_rate_hz
    trigger_spacing_sec = (longest_block.duration_sec + pause_sec) * (1 + PROJECTOR_LAG_FRACTION)
    block_volumes = BlockVolumes(
        computed=longest_block.acquisition_frame_count,
        buffer=buffer,
        lag_sec=lag_sec,
        gap_sec=trigger_spacing_sec - recording_sec,
    )
    return block_volumes


def get_block_duration(block):
    """Return the planned duration of a block, to sort by.

    Args:
        block (PlannedBlock): Block of a plan.

    Returns:
        float: Duration in seconds.
    """
    return block.duration_sec


def plan_to_schedule_rows(plan):
    """Convert the schedule to rows for its CSV.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        list[dict]: One row per segment.
    """
    rows = []
    for segment in plan.timeline:
        rows.append(
            {
                "mode": plan.mode,
                "order": segment.order,
                "kind": segment.kind,
                "label": segment.label,
                "start_sec": round(segment.start_sec, CSV_DECIMALS),
                "duration_sec": round(segment.duration_sec, CSV_DECIMALS),
                "end_sec": round(segment.end_sec, CSV_DECIMALS),
                "trial_index": segment.trial_index,
                "block_num": segment.block_num,
                "stimulus_key": segment.stimulus_key,
                "stimulus_name": segment.stimulus_name,
                "stimulus_path": segment.stimulus_path,
            }
        )
    return rows


def plan_to_planned_block_rows(plan):
    """Convert the blocks to rows for their CSV.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        list[dict]: One row per block.
    """
    rows = []
    for block in plan.planned_blocks:
        rows.append(
            {
                "mode": plan.mode,
                "block_num": block.block_num,
                "block_kind": block.block_kind,
                "trial_indices": ", ".join(str(trial_index) for trial_index in block.trial_indices),
                "start_sec": round(block.start_sec, CSV_DECIMALS),
                "end_sec": round(block.end_sec, CSV_DECIMALS),
                "duration_sec": round(block.duration_sec, CSV_DECIMALS),
                "acquisition_frame_count": block.acquisition_frame_count,
            }
        )
    return rows


def summarize_plan(plan):
    """Collect the main numbers of a plan.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        dict: Numbers for the preview, with the blocks only for protocols that have them.
    """
    summary = {
        "mode": plan.mode,
        "mode_label": MODE_LABELS[plan.mode],
        "total_duration_sec": round(plan.total_duration_sec, 3),
        "total_duration_pretty": format_duration(plan.total_duration_sec),
        "total_trials": plan.total_trials,
        "n_stimuli": len(plan.stimuli_catalog),
    }
    if plan.mode != MODE_LOOP_STIMULI:
        summary["planned_block_count"] = plan.planned_block_count
        summary["planned_block_durations_sec"] = [
            round(block.duration_sec, CSV_DECIMALS) for block in plan.planned_blocks
        ]
        summary["planned_block_frame_counts"] = plan.planned_block_frame_counts
        summary["planned_total_acquisition_frames"] = plan.planned_total_acquisition_frames
    return summary


def format_duration(total_seconds):
    """Format a duration for the operator.

    Args:
        total_seconds (float): Duration in seconds.

    Returns:
        str: For example ``46:15`` or ``1:02:03``.
    """
    hours, remainder = divmod(int(round(total_seconds)), 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:d}:{seconds:02d}"


def compute_fish_age_days(fish_birth):
    """Compute the age of the fish today.

    Args:
        fish_birth (str): Birth date such as ``2026-11-26``, or nothing.

    Returns:
        int: Age in days, or None without a birth date.

    Raises:
        ValueError: If the date has another format.
    """
    if not fish_birth:
        return None
    birth_date = dt.datetime.strptime(fish_birth, BIRTH_DATE_FORMAT)
    age_days = (dt.datetime.today() - birth_date).days
    return age_days


def _build_trial_order(runtime, stimuli_params, stimuli_catalog):
    """Decide in which order the stimuli are shown.

    Args:
        runtime (dict): ``stimulus_order``, and ``stimulus_shuffle_seed`` for a random order.
        stimuli_params (dict): ``n_rep_stim``, how often every stimulus is shown.
        stimuli_catalog (list[StimulusSpec]): Stimuli.

    Returns:
        list[str]: Stimulus keys. A random order is shuffled within every repetition.

    Raises:
        ValueError: If there are no repetitions.
    """
    n_repetitions = int(stimuli_params.get("n_rep_stim", 1))
    if n_repetitions <= 0:
        raise ValueError("n_rep_stim must be greater than 0")
    is_sequential = runtime.get("stimulus_order") == "sequential"
    generator = random.Random(runtime.get("stimulus_shuffle_seed"))
    trial_order = []
    for _ in range(n_repetitions):
        repetition = [stimulus.runtime_key for stimulus in stimuli_catalog]
        if not is_sequential:
            generator.shuffle(repetition)
        trial_order.extend(repetition)
    return trial_order


def _split_into_blocks(trial_order, block_size):
    """Split the trials into blocks.

    Args:
        trial_order (list[str]): Stimulus keys of all trials.
        block_size (int): Trials per block.

    Returns:
        list[list[str]]: Stimulus keys per block. The last block can be shorter.

    Raises:
        ValueError: If the blocks have no trials.
    """
    if block_size <= 0:
        raise ValueError("n_trials_per_block must be greater than 0")
    return [trial_order[start : start + block_size] for start in range(0, len(trial_order), block_size)]


def _name_sort_key(path):
    """Sort files by name.

    Args:
        path (Path): Stimulus file.

    Returns:
        str: File name.
    """
    return path.name


def _numeric_sort_key(path):
    """Sort files by the first number in their name, then by name.

    Args:
        path (Path): Stimulus file.

    Returns:
        tuple[int, str]: Number and file name.
    """
    match = re.search(r"\d+", path.stem)
    number = int(match.group()) if match else SORT_NUMBER_WITHOUT_DIGITS
    return number, path.name


def _infer_n_dots(data_frame):
    """Count the dots of a stimulus.

    Args:
        data_frame (pandas.DataFrame): Stimulus table.

    Returns:
        int: Number of dots.
    """
    x_columns = [column for column in data_frame.columns if re.match(r"dot\d+_x$", column)]
    n_dots = len(x_columns) or len(data_frame.columns) // COLUMNS_PER_DOT
    return n_dots


def _read_video_duration_sec(file_path):
    """Read the duration of a video with the first library that can.

    Args:
        file_path (Path): MP4 file.

    Returns:
        float: Duration in seconds.

    Raises:
        ValueError: If no library can read it.
    """
    duration_sec = _read_video_duration_with_cv2(file_path)
    if duration_sec is None:
        duration_sec = _read_video_duration_with_moviepy(file_path)
    if duration_sec is None or duration_sec <= 0:
        raise ValueError(f"Could not read MP4 stimulus duration: {file_path}")
    return duration_sec


def _read_video_duration_with_cv2(file_path):
    """Read the duration of a video with OpenCV.

    Args:
        file_path (Path): MP4 file.

    Returns:
        float: Duration in seconds, or None if OpenCV is missing or cannot read the file.
    """
    try:
        import cv2  # optional: only needed for video stimuli
    except ImportError:
        return None

    capture = cv2.VideoCapture(str(file_path))
    try:
        if not capture.isOpened():
            return None
        frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        frame_rate_hz = float(capture.get(cv2.CAP_PROP_FPS))
        if frame_count <= 0 or frame_rate_hz <= 0:
            return None
        duration_sec = frame_count / frame_rate_hz
        return duration_sec
    finally:
        capture.release()


def _read_video_duration_with_moviepy(file_path):
    """Read the duration of a video with MoviePy.

    Args:
        file_path (Path): MP4 file.

    Returns:
        float: Duration in seconds, or None if MoviePy is missing or cannot read the file.
    """
    try:  # optional: only needed for video stimuli
        from moviepy.editor import VideoFileClip  # MoviePy 1
    except ImportError:
        try:
            from moviepy import VideoFileClip  # MoviePy 2
        except ImportError:
            return None

    try:
        clip = VideoFileClip(str(file_path))
    except Exception:  # MoviePy raises many kinds of errors for files it cannot read
        return None
    try:
        duration_sec = float(clip.duration)
    finally:
        clip.close()
    return duration_sec if duration_sec > 0 else None
