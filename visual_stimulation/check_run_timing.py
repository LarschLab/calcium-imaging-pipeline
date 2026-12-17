"""Check on the rig whether frames are late, with and without the live timeline.

Runs four short experiments with the sample stimuli, the real projector and the real triggers, in the same
windows as a real experiment. No fish is needed. Start it with the Python of the dots GUI:

    python visual_stimulation/check_run_timing.py

All results end up in one zip file in `tmp/timing_checks`. Nothing is written to the data drive.
"""

import datetime
import shutil
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import messagebox

import pandas as pd

import dots_runner
import run_files
from dots_protocol import (
    MODE_LOOP_BLOCKS,
    SAMPLE_STIMULI_DIR,
    build_run_plan,
    compute_block_volumes,
    format_duration,
    get_mode_defaults,
    load_stimuli_catalog,
    prepare_run_config,
)
from gui_theme import apply_dark_theme
from run_process import RunProcess, run_worker, run_worker_without_progress
from run_window import RunWindow

OUTPUT_ROOT = Path(__file__).resolve().parent.parent / "tmp" / "timing_checks"
TEST_FISH_ID = "TEST_f01"
N_REPETITIONS = 2
TEST_PAUSES = {"pre_stim_pause_sec": 1.0, "post_stim_pause_sec": 1.0, "inter_block_pause_sec": 20.0}
# Mirrored, so something that gets slowly worse or better affects both conditions equally
TIMELINE_ORDER = (True, False, False, True)
PAUSE_BETWEEN_RUNS_SEC = 20  # ScanImage saves the last block of a run before the next trigger
LATE_FRAME_FACTOR = 1.2  # the same limit as PsychoPy
MS_PER_SEC = 1000


def build_check_plan():
    """Build the short experiment: a baseline block and a block with every sample stimulus twice.

    Returns:
        DotsRunPlan: Plan with a fixed stimulus order, so all runs are the same.
    """
    settings = get_mode_defaults(MODE_LOOP_BLOCKS)
    stimuli_catalog = load_stimuli_catalog(SAMPLE_STIMULI_DIR, MODE_LOOP_BLOCKS)
    settings["metadata"]["fish_ID"] = TEST_FISH_ID
    settings["runtime"]["stimulus_order"] = "sequential"
    settings["stimuli_params"].update(
        {**TEST_PAUSES, "n_rep_stim": N_REPETITIONS, "n_trials_per_block": N_REPETITIONS * len(stimuli_catalog)}
    )
    groups = [settings[name] for name in ("metadata", "functional_params", "stimuli_params", "runtime")]
    prepared = prepare_run_config(MODE_LOOP_BLOCKS, *groups, SAMPLE_STIMULI_DIR)
    plan = build_run_plan(MODE_LOOP_BLOCKS, *prepared, stimuli_catalog)
    return plan


def describe_check(plan):
    """Tell the operator what to prepare.

    Args:
        plan (DotsRunPlan): Plan of one run.

    Returns:
        str: Instructions.
    """
    n_runs = len(TIMELINE_ORDER)
    total_sec = n_runs * plan.total_duration_sec + (n_runs - 1) * PAUSE_BETWEEN_RUNS_SEC
    instructions = (
        f"{n_runs} short runs, about {format_duration(total_sec)} in total. No fish is needed.\n\n"
        "In ScanImage, as for an experiment:\n"
        f"- {plan.functional_params['n_frames']} frames x {plan.functional_params['n_slices']} planes, "
        f"{compute_block_volumes(plan).total} volumes\n"
        f"- at least {n_runs * plan.planned_block_count} acquisitions\n"
        "- external trigger armed, started with Loop\n\n"
        "Then leave the PC alone until the results appear. Start now?"
    )
    return instructions


def measure_block_durations(experiment_log, n_blocks):
    """Read how long the blocks really took.

    Args:
        experiment_log (pandas.DataFrame): Events with ``event`` and ``timestamp``.
        n_blocks (int): Number of blocks.

    Returns:
        list[float]: Seconds from the start to the end of each block.
    """
    times = experiment_log.set_index("event")["timestamp"]
    durations_sec = [times[f"B{block_num}_end"] - times[f"B{block_num}_start"] for block_num in range(n_blocks)]
    return durations_sec


def summarize_run(record, plan, has_timeline):
    """Compute the timing of one complete run from its files.

    Args:
        record (run_files.RunRecord): Complete run.
        plan (DotsRunPlan): Its plan.
        has_timeline (bool): Whether the live timeline was shown.

    Returns:
        dict: One row of the summary.
    """
    intervals_path = run_files.get_artifact_path(record.local_dir, record.stem, "frame_intervals")
    intervals_sec = pd.read_csv(intervals_path)["frame_interval_sec"]
    typical_sec = intervals_sec.median()
    late_intervals_sec = intervals_sec[intervals_sec > LATE_FRAME_FACTOR * typical_sec]
    log_path = run_files.get_artifact_path(record.local_dir, record.stem, "experiment_log")
    block_durations_sec = measure_block_durations(pd.read_csv(log_path), plan.planned_block_count)
    planned_sec = sum(block.duration_sec for block in plan.planned_blocks)
    summary = {
        "run": record.stem,
        "timeline": "yes" if has_timeline else "no",
        "frames": len(intervals_sec),
        "late_frames": record.n_dropped_frames,
        "late_percent": round(100 * record.n_dropped_frames / len(intervals_sec), 3),
        "late_extra_sec": round((late_intervals_sec - typical_sec).sum(), 3),
        "longest_frame_ms": round(intervals_sec.max() * MS_PER_SEC, 1),
        "typical_frame_ms": round(typical_sec * MS_PER_SEC, 3),
        "blocks_longer_than_planned_percent": round(100 * (sum(block_durations_sec) / planned_sec - 1), 3),
    }
    return summary


class TimingCheck:
    """Present the runs one after the other and collect their timing."""

    def __init__(self, root, plan, output_dir, workers=(run_worker_without_progress, run_worker)):
        """Prepare the check.

        Args:
            root (tkinter.Tk): Hidden main window.
            plan (DotsRunPlan): Plan of every run.
            output_dir (Path): New folder for all files.
            workers (Sequence[callable]): What the stimulus process runs without and with the timeline.
        """
        self.root = root
        self.plan = plan
        self.output_dir = output_dir
        self.workers = workers
        self.summaries = []
        self.error = None
        root.report_callback_exception = self._on_error

    def start_next_run(self):
        """Start the next run in the same way as the GUI."""
        has_timeline = TIMELINE_ORDER[len(self.summaries)]
        run_number = len(self.summaries) + 1
        print(f"[check_run_timing] run {run_number} of {len(TIMELINE_ORDER)}", flush=True)
        run_folder = self.output_dir / f"run_{run_number}_{'with' if has_timeline else 'without'}_timeline"
        self.plan.runtime["local_runs_dir"] = str(run_folder)  # keeps these runs apart from real ones
        record = dots_runner.reserve_local_run(self.plan, run_folder)
        run_process = RunProcess(self.plan, record, self.workers[has_timeline])
        run_process.start()
        RunWindow(self.root, run_process, self.plan, self._on_run_finished, has_timeline)

    def _on_run_finished(self, record):
        """Keep the timing of a run, then go on or end.

        Args:
            record (run_files.RunRecord): Ended run.
        """
        if record.status != run_files.STATUS_COMPLETE:
            self.error = f"Run {len(self.summaries) + 1} was not completed ({record.status}): {record.error or ''}"
            self.root.quit()
            return
        self.summaries.append(summarize_run(record, self.plan, TIMELINE_ORDER[len(self.summaries)]))
        if len(self.summaries) == len(TIMELINE_ORDER):
            self.root.quit()
            return
        self.root.after(int(PAUSE_BETWEEN_RUNS_SEC * MS_PER_SEC), self.start_next_run)

    def _on_error(self, error_type, error, error_traceback):
        """End the check after an unexpected error. Otherwise it would wait forever without a window.

        Args:
            error_type (type): Class of the error.
            error (Exception): What went wrong.
            error_traceback (types.TracebackType): Where it went wrong.
        """
        traceback.print_exception(error_type, error, error_traceback)
        self.error = f"Run {len(self.summaries) + 1}: {error_type.__name__}: {error}"
        self.root.quit()


def save_results(check):
    """Save the summary and pack all files of the check.

    Args:
        check (TimingCheck): Ended check.

    Returns:
        tuple[str, Path]: Summary for the operator, and the zip file.
    """
    summary = pd.DataFrame(check.summaries)
    summary.to_csv(check.output_dir / "summary.csv", index=False)
    zip_path = Path(shutil.make_archive(str(check.output_dir), "zip", check.output_dir))
    lines = [
        f"Run {number}, timeline {row['timeline']}: {row['late_frames']} of {row['frames']} frames late "
        f"({row['late_percent']} %)"
        for number, row in enumerate(check.summaries, start=1)
    ]
    if check.error:
        lines.append(check.error)
    summary_text = "\n".join(lines)
    return summary_text, zip_path


def main():
    """Ask to start, present all runs and show the results."""
    root = tk.Tk()
    root.withdraw()
    apply_dark_theme(root)
    plan = build_check_plan()
    if not messagebox.askokcancel("Check the timing", describe_check(plan)):
        return
    output_dir = OUTPUT_ROOT / f"timing_check_{datetime.datetime.now():%Y-%m-%d-%H%M%S}"
    output_dir.mkdir(parents=True)
    check = TimingCheck(root, plan, output_dir)
    check.start_next_run()
    root.mainloop()
    summary_text, zip_path = save_results(check)
    print(f"{summary_text}\n\nAll files: {zip_path}")
    messagebox.showinfo("Timing check", f"{summary_text}\n\nAll files:\n{zip_path}")


if __name__ == "__main__":
    main()
