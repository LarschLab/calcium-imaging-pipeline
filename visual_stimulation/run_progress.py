"""Where a running experiment is: computed from its plan and from the last event it reported.

The stimulus process reports every event with its clock time. The position in the plan starts again
from the real time of each event, so it cannot drift away from the projector.
"""

import bisect
import time
from dataclasses import dataclass

from dots_protocol import MODE_LOOP_STIMULI, PROJECTOR_LAG_FRACTION

KIND_STIMULUS = "stimulus"
KIND_REST = "rest"
KIND_BLOCK_PAUSE = "interblock_pause"
KIND_TRIGGER = "trigger"
TIME_DECIMALS = 6  # planned times are sums of seconds; rounding makes equal moments exactly equal


@dataclass(frozen=True)
class RunState:
    """What the operator sees at one moment of an experiment.

    Attributes:
        title: What happens now.
        detail: Block and stimulus.
        caption: What the countdown counts to.
        countdown_sec: Time until that happens.
        elapsed_sec: Position in the plan.
        is_stimulus_on: Whether a stimulus is shown.
    """

    title: str
    detail: str
    caption: str
    countdown_sec: float
    elapsed_sec: float
    is_stimulus_on: bool


def compute_event_times(plan):
    """Look up when every event of a run is planned.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        dict[str, float]: Event name, as in the event log, to planned time in seconds. Loom starts are
            not planned, and they are not reported either.
    """
    event_times = {segment.label: segment.start_sec for segment in plan.timeline if segment.kind == KIND_TRIGGER}
    for block in plan.planned_blocks:
        event_times[f"B{block.block_num}_interblock_pause"] = block.end_sec
    for trial in plan.trials:
        prefix = f"B{trial.block_num}"
        index = trial.trial_index
        stimulus_start_sec = event_times[f"{prefix}_acq_start_stim{index}"]
        pre_pause_sec = float(plan.stimuli_params["pre_stim_pause_sec"])
        name = trial.stimulus_key if plan.mode == MODE_LOOP_STIMULI else trial.stimulus_name
        event_times[f"{prefix}_prestim{index}_pause"] = stimulus_start_sec - pre_pause_sec
        event_times[f"{prefix}_stim{index}_{name}"] = stimulus_start_sec
        event_times[f"{prefix}_poststim{index}_pause"] = event_times[f"{prefix}_aux_pulse_end_stim{index}"]
    rounded_times = {event: round(time_sec, TIME_DECIMALS) for event, time_sec in event_times.items()}
    return rounded_times


def format_clock_time(unix_sec):
    """Format a clock time for the operator.

    Args:
        unix_sec (float): Seconds since 1970.

    Returns:
        str: Local time, for example ``14:52:12``.
    """
    local_time = time.localtime(unix_sec)
    return time.strftime("%H:%M:%S", local_time)


class RunTracker:
    """Follow one experiment through its plan."""

    def __init__(self, plan):
        """Prepare the planned times.

        Args:
            plan (DotsRunPlan): Plan of the run.
        """
        self.plan = plan
        self.event_times = compute_event_times(plan)
        self.sorted_times = sorted(set(self.event_times.values()))
        self.phases = [segment for segment in plan.timeline if segment.duration_sec > 0]
        self.phase_starts = [round(phase.start_sec, TIME_DECIMALS) for phase in self.phases]
        self.stimuli = [phase for phase in self.phases if phase.kind == KIND_STIMULUS]
        self.last_block_num = plan.planned_blocks[-1].block_num
        self.synced_plan_sec = 0.0
        self.synced_unix_sec = None
        self.progress = None

    def update(self, progress):
        """Take over the latest report of the stimulus process.

        Args:
            progress (dict): State from `dots_runner.EventLog.get_progress`.
        """
        self.progress = progress
        self.synced_plan_sec = self.event_times[progress["event"]]
        self.synced_unix_sec = progress["unix_sec"]

    def compute_elapsed(self, unix_sec):
        """Compute the position in the plan. It waits at the next event until that is reported.

        Args:
            unix_sec (float): Current clock time.

        Returns:
            float: Planned time in seconds, 0 before the first report.
        """
        if self.synced_unix_sec is None:
            return 0.0
        since_event_sec = max(0.0, unix_sec - self.synced_unix_sec) / (1 + PROJECTOR_LAG_FRACTION)
        next_index = bisect.bisect_right(self.sorted_times, self.synced_plan_sec)
        next_event_sec = self.sorted_times[next_index] if next_index < len(self.sorted_times) else self.synced_plan_sec
        elapsed_sec = min(self.synced_plan_sec + since_event_sec, next_event_sec)
        return elapsed_sec

    def compute_state(self, unix_sec):
        """Describe the current moment.

        Args:
            unix_sec (float): Current clock time.

        Returns:
            RunState: Texts and times for the window.
        """
        elapsed_sec = self.compute_elapsed(unix_sec)
        phase = self._find_phase(elapsed_sec)
        phase_end_sec = phase.start_sec + phase.duration_sec
        remaining_sec = phase_end_sec - elapsed_sec
        detail = self._describe_place(phase)
        if phase.kind == KIND_STIMULUS:
            return RunState("Stimulus on", detail, "ends in", remaining_sec, elapsed_sec, True)
        if phase.kind == KIND_BLOCK_PAUSE:
            title, caption = "Pause between blocks", f"block {phase.block_num + 1} in"
            return RunState(title, detail, caption, remaining_sec, elapsed_sec, False)
        if phase.kind == KIND_REST and self.plan.mode != MODE_LOOP_STIMULI:
            return RunState("Baseline, no stimulus", detail, "ends in", remaining_sec, elapsed_sec, False)
        caption, next_sec = self._find_next_change(phase)
        until_next_sec = next_sec - elapsed_sec
        return RunState("Pause", detail, caption, until_next_sec, elapsed_sec, False)

    def _find_phase(self, elapsed_sec):
        """Find the pause or stimulus at a position.

        Args:
            elapsed_sec (float): Planned time in seconds.

        Returns:
            TimelineSegment: Phase that contains the position. While waiting for the report of the next
                event, this is still the phase before it.
        """
        is_waiting = elapsed_sec > self.synced_plan_sec and elapsed_sec in self.phase_starts
        search = bisect.bisect_left if is_waiting else bisect.bisect_right
        index = max(0, search(self.phase_starts, elapsed_sec) - 1)
        return self.phases[index]

    def _find_next_change(self, phase):
        """Find what follows a pause between stimuli.

        Args:
            phase (TimelineSegment): Current pause.

        Returns:
            tuple[str, float]: Caption, and planned time of the next stimulus of this block or of the end.
        """
        for stimulus in self.stimuli:
            if stimulus.start_sec > phase.start_sec and stimulus.block_num == phase.block_num:
                return "next stimulus in", stimulus.start_sec
        end_text = "experiment ends in" if phase.block_num == self.last_block_num else "block ends in"
        return end_text, phase.end_sec

    def _describe_place(self, phase):
        """Describe block and stimulus.

        Args:
            phase (TimelineSegment): Current phase.

        Returns:
            str: For example ``Block 1 of 2, stimulus 7 of 20: name``.
        """
        has_blocks = self.plan.mode != MODE_LOOP_STIMULI
        if has_blocks and phase.kind == KIND_REST:
            return "Block 0, baseline"
        block_text = f"Block {phase.block_num} of {self.last_block_num}" if has_blocks else ""
        if phase.trial_index is None:
            return block_text
        trials_of_block = [trial for trial in self.plan.trials if trial.block_num == phase.block_num]
        place = 1 + phase.trial_index - trials_of_block[0].trial_index
        stimulus_text = f"stimulus {place} of {len(trials_of_block)}: {phase.stimulus_name}"
        description = f"{block_text}, {stimulus_text}" if has_blocks else stimulus_text.capitalize()
        return description

    def describe_trigger(self):
        """Say what ScanImage should have done, so a missed trigger is noticed. The GUI cannot see ScanImage.

        Returns:
            str: Text for the window, empty before the first trigger.
        """
        if self.progress is None:
            return ""
        block_num = self.progress["block_num"]
        trigger_time = format_clock_time(self.progress["block_start_unix_sec"])
        if self.plan.mode != MODE_LOOP_STIMULI:
            acquisition = block_num + 1  # the baseline is the first one
            trigger_text = f"Block {block_num} was triggered at {trigger_time}."
            return f"{trigger_text} ScanImage should be on acquisition {acquisition}."
        n_triggers = self._count_loop_stimuli_triggers()
        return f"The run started at {trigger_time}. ScanImage should have received {n_triggers} triggers."

    def _count_loop_stimuli_triggers(self):
        """Count the triggers that were really sent: one at the start, and one when each stimulus starts.

        Returns:
            int: Number of triggers.
        """
        trial_index = self.progress["trial_index"]
        if trial_index is None:
            return 1
        is_before_stimulus = self.progress["event"] == f"B0_prestim{trial_index}_pause"
        n_stimuli = trial_index if is_before_stimulus else trial_index + 1
        return 1 + n_stimuli
