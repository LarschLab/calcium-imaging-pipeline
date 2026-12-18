"""Visual test before an experiment: what is shown, when, and the process that shows it.

The test repeats one stimulus in which both dots move in bouts. Nothing is recorded. The window that
starts and follows it is in `visual_test_window.py`.
"""

import math
import time
from dataclasses import dataclass
from functools import partial

import pandas as pd

import run_process
from dots_protocol import (
    FPS,
    MODE_LOOP_BLOCKS,
    STIMULUS_MEDIA_CSV,
    VISUAL_STIMULATION_DIR,
    StimulusSpec,
    get_mode_defaults,
)
from dots_rig import Projector, StopRequested

VISUAL_TEST_STIMULUS = VISUAL_STIMULATION_DIR / "sample_stimuli" / "visual_test" / "both_dots_bouts.csv"
DEFAULT_REPETITIONS = 6
DEFAULT_PAUSE_SEC = 5.0
DEFAULT_RADIUS_CM = 0.2
MAX_REPETITIONS = 30
N_COORDINATES = 2  # every dot has a column for x and one for y
RADIUS_MODE_FIXED = "fixed"

PHASE_BLANK = "blank"
PHASE_STILL = "still"
PHASE_MOVING = "moving"


@dataclass(frozen=True)
class VisualTest:
    """Settings and timing of one visual test.

    Attributes:
        n_repetitions: How often the stimulus is shown.
        pause_before_sec: Blank time before every repetition.
        pause_after_sec: Blank time after every repetition.
        radius_cm: Dot radius.
        stimulus_sec: Duration of the stimulus.
        movement_times_sec: Start of every bout, counted from the start of the stimulus.
    """

    n_repetitions: int
    pause_before_sec: float
    pause_after_sec: float
    radius_cm: float
    stimulus_sec: float
    movement_times_sec: tuple

    @property
    def repetition_sec(self):
        """Duration of one repetition with its pauses.

        Returns:
            float: Duration in seconds.
        """
        repetition_sec = self.pause_before_sec + self.stimulus_sec + self.pause_after_sec
        return repetition_sec

    @property
    def total_sec(self):
        """Duration of the whole test.

        Returns:
            float: Duration in seconds.
        """
        return self.n_repetitions * self.repetition_sec

    @property
    def movement_start_sec(self):
        """First bout, counted from the start of a repetition.

        Returns:
            float: Time in seconds.
        """
        return self.pause_before_sec + self.movement_times_sec[0]

    @property
    def movement_end_sec(self):
        """Last bout, counted from the start of a repetition.

        Returns:
            float: Time in seconds.
        """
        return self.pause_before_sec + self.movement_times_sec[-1]


@dataclass(frozen=True)
class TestState:
    """What the projector shows at one moment.

    Attributes:
        phase: ``PHASE_BLANK``, ``PHASE_STILL`` or ``PHASE_MOVING``.
        next_change_sec: Time until the dots stop (while moving) or start to move. None after the
            last movement of the test.
        elapsed_sec: Time since the start of the test.
    """

    phase: str
    next_change_sec: float
    elapsed_sec: float


def load_test_stimulus(stimulus_path=VISUAL_TEST_STIMULUS):
    """Load the stimulus of the visual test.

    Args:
        stimulus_path (Path): CSV with an x and a y column per dot and one row per frame.

    Returns:
        StimulusSpec: Stimulus for `dots_rig.Projector`.
    """
    table = pd.read_csv(stimulus_path)
    stimulus = StimulusSpec(
        runtime_key=stimulus_path.stem,
        display_name=stimulus_path.stem,
        path=stimulus_path,
        frame_count=len(table),
        n_dots=len(table.columns) // N_COORDINATES,
        duration_sec=len(table) / FPS,
        data_frame=table,
        media_type=STIMULUS_MEDIA_CSV,
    )
    return stimulus


def find_movement_times(table):
    """Find when the dots start to move.

    Args:
        table (pandas.DataFrame): Dot positions, one row per frame.

    Returns:
        tuple[float]: Start of every movement in seconds.

    Raises:
        ValueError: If no dot ever moves.
    """
    is_moving = table.diff().abs().gt(0).any(axis=1)
    is_start = is_moving & ~is_moving.shift(fill_value=False)
    movement_times_sec = tuple(frame / FPS for frame in table.index[is_start])
    if not movement_times_sec:
        raise ValueError("The stimulus of the visual test has no moving dots.")
    return movement_times_sec


def parse_visual_test(repetitions, pause_before, pause_after, radius, stimulus):
    """Check the typed settings.

    Args:
        repetitions (str): Number of repetitions.
        pause_before (str): Pause before every repetition in seconds.
        pause_after (str): Pause after every repetition in seconds.
        radius (str): Dot radius in cm.
        stimulus (StimulusSpec): Stimulus to repeat.

    Returns:
        VisualTest: Settings with the timing of the stimulus.

    Raises:
        ValueError: If a setting cannot be used, with a text for the operator.
    """
    try:
        n_repetitions = int(repetitions)
        pauses_sec = (float(pause_before), float(pause_after))
        radius_cm = float(radius)
    except ValueError as error:
        raise ValueError("Enter a number in every field, and a whole number of repetitions.") from error
    if not 1 <= n_repetitions <= MAX_REPETITIONS:
        raise ValueError(f"Enter 1 to {MAX_REPETITIONS} repetitions.")
    if not all(math.isfinite(pause_sec) and pause_sec >= 0 for pause_sec in pauses_sec):
        raise ValueError("Enter pauses of 0 s or more.")
    if not (math.isfinite(radius_cm) and radius_cm > 0):
        raise ValueError("Enter a dot radius above 0 cm.")
    movement_times_sec = find_movement_times(stimulus.data_frame)
    return VisualTest(n_repetitions, *pauses_sec, radius_cm, stimulus.duration_sec, movement_times_sec)


def compute_test_state(test, repetition, time_sec):
    """Compute what the projector shows.

    Args:
        test (VisualTest): Running test.
        repetition (int): Current repetition, counted from 0.
        time_sec (float): Time since this repetition really started.

    Returns:
        TestState: State at this moment.
    """
    time_sec = max(0.0, min(time_sec, test.repetition_sec))  # wait at the end if the projector is late
    is_last = repetition == test.n_repetitions - 1
    stimulus_end_sec = test.pause_before_sec + test.stimulus_sec
    if test.movement_start_sec <= time_sec <= test.movement_end_sec:
        phase, next_change_sec = PHASE_MOVING, test.movement_end_sec - time_sec
    else:
        phase = PHASE_STILL if test.pause_before_sec <= time_sec < stimulus_end_sec else PHASE_BLANK
        if time_sec < test.movement_start_sec:
            next_change_sec = test.movement_start_sec - time_sec
        elif is_last:
            next_change_sec = None
        else:
            next_change_sec = test.repetition_sec - time_sec + test.movement_start_sec
    state = TestState(phase, next_change_sec, elapsed_sec=repetition * test.repetition_sec + time_sec)
    return state


def present_visual_test(test, fish_orientation, messages, stop_flag):
    """Show the test on the projector. This is what the process runs.

    Args:
        test (VisualTest): What to show.
        fish_orientation (str): ``bottom-left`` or ``top-right``.
        messages (multiprocessing.Queue): Gets one message per repetition start, or one error. There are
            never more than fit into the queue.
        stop_flag (run_process.StopFlag): Set by the GUI to stop the test.
    """
    projector = None
    try:
        stimulus = load_test_stimulus()
        runtime = get_mode_defaults(MODE_LOOP_BLOCKS)["runtime"]
        should_stop = partial(run_process.is_stop_requested_or_gui_gone, stop_flag)
        projector = Projector(runtime, stimulus.n_dots, fish_orientation, should_stop=should_stop)
        for repetition in range(test.n_repetitions):
            messages.put({"repetition": repetition, "start_unix_sec": time.time()})
            projector.show_blank(test.pause_before_sec)
            projector.show_stimulus(stimulus, RADIUS_MODE_FIXED, test.radius_cm)
            projector.show_blank(test.pause_after_sec)
    except StopRequested:
        pass
    except Exception as error:  # reported in the test window, which cannot see this process
        messages.put({"error": f"{type(error).__name__}: {error}"})
    finally:
        if projector is not None:
            projector.close()


def create_test_process(test, fish_orientation, worker=present_visual_test):
    """Prepare the process that shows the test. It ends with the GUI.

    Args:
        test (VisualTest): What to show.
        fish_orientation (str): ``bottom-left`` or ``top-right``.
        worker (callable): Function to run, with the arguments of ``present_visual_test``.

    Returns:
        run_process.StimulusProcess: Process that is not started yet.
    """
    return run_process.StimulusProcess(worker, (test, fish_orientation), ends_with_gui=True)
