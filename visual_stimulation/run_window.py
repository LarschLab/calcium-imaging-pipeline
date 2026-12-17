"""Window that stays open while an experiment runs: shows where it is and can stop it."""

import time
import tkinter as tk
from tkinter import ttk

from dots_protocol import MODE_LABELS, MODE_LOOP_STIMULI
from gui_theme import DARK_CONSOLE_THEME
from run_progress import KIND_REST, KIND_STIMULUS, RunTracker
from timeline_view import (
    COLOR_ACTIVE,
    COLOR_BASELINE,
    COLOR_EMPTY,
    BarSegment,
    PositionBar,
    StatePanel,
    format_time_left,
)

REFRESH_MS = 250
WINDOW_WIDTH_PX = 860
PADDING_PX = 16
ROW_GAP_PX = 10
STOP_QUESTION = "Stop the experiment? Logs so far are kept and marked incomplete."


def build_run_segments(plan):
    """Build the bar of the whole experiment.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        tuple[list[BarSegment], list[tuple[float, str]]]: Segments, and the names of the blocks.
    """
    segments = []
    labels = []
    has_blocks = plan.mode != MODE_LOOP_STIMULI
    for block in plan.planned_blocks:
        segments.append(BarSegment(block.start_sec, block.duration_sec, COLOR_EMPTY))
        if has_blocks:
            name = "block 0, baseline" if block.block_num == 0 else f"block {block.block_num}"
            labels.append((block.start_sec + block.duration_sec / 2, name))
    for segment in plan.timeline:
        if segment.kind == KIND_STIMULUS:
            segments.append(BarSegment(segment.start_sec, segment.duration_sec, COLOR_ACTIVE))
        elif segment.kind == KIND_REST and has_blocks:
            segments.append(BarSegment(segment.start_sec, segment.duration_sec, COLOR_BASELINE))
    return segments, labels


class RunWindow:
    """Follow one experiment. Nothing in this window can slow down the stimulus process."""

    def __init__(self, parent, run_process, plan, on_finished, has_timeline=True):
        """Open the window and start following the run.

        Args:
            parent (tkinter.Tk): Main window.
            run_process (run_process.RunProcess): Started experiment.
            plan (DotsRunPlan): Plan of the experiment.
            on_finished (callable): Called with the run record after the experiment has ended.
            has_timeline (bool): Whether to show where the experiment is.
        """
        self.run_process = run_process
        self.plan = plan
        self.on_finished = on_finished
        self.has_timeline = has_timeline
        self.tracker = RunTracker(plan)
        self.is_stopping = False
        self.window = tk.Toplevel(parent)
        self.window.title(f"Experiment running: {run_process.record.stem}")
        self.window.configure(background=DARK_CONSOLE_THEME["panel_bg"])
        self.window.protocol("WM_DELETE_WINDOW", self.ask_stop)
        self.window.columnconfigure(0, weight=1)
        self.time_left_var = tk.StringVar(master=self.window)
        self.trigger_var = tk.StringVar(master=self.window)
        self._build_widgets()
        self._refresh()

    def _build_widgets(self):
        """Create the parts of the window from top to bottom."""
        frame = ttk.Frame(self.window, padding=PADDING_PX)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1, minsize=WINDOW_WIDTH_PX)
        fish_text = f"{self.plan.metadata['fish_ID']}, session {self.plan.metadata['session']}"
        self._add_title_row(frame, 0, fish_text, text=MODE_LABELS[self.plan.mode])
        self.state_panel = StatePanel(frame)
        self.state_panel.grid(row=1, column=0, sticky="ew", pady=ROW_GAP_PX)
        self.state_panel.show("Opening the projector", "This takes a few seconds")
        if self.has_timeline:
            self._add_title_row(frame, 2, "Whole experiment", textvariable=self.time_left_var)
            self.run_bar = PositionBar(frame)
            self.run_bar.grid(row=3, column=0, sticky="ew")
            self.run_bar.show(*build_run_segments(self.plan), self.plan.total_duration_sec)
            ttk.Label(frame, textvariable=self.trigger_var).grid(row=4, column=0, sticky="w", pady=ROW_GAP_PX)
        self._build_stop_row(frame).grid(row=5, column=0, sticky="ew")

    def _add_title_row(self, frame, row, title, **right_text):
        """Add a line with a title on the left and a muted text on the right.

        Args:
            frame (ttk.Frame): Frame to add to.
            row (int): Grid row.
            title (str): Text on the left.
            **right_text (object): ``text`` or ``textvariable`` of the label on the right.
        """
        line = ttk.Frame(frame)
        line.grid(row=row, column=0, sticky="ew")
        line.columnconfigure(0, weight=1)
        ttk.Label(line, text=title).grid(row=0, column=0, sticky="w")
        ttk.Label(line, style="Muted.TLabel", **right_text).grid(row=0, column=1, sticky="e")

    def _build_stop_row(self, frame):
        """Create the stop button, and the question that replaces it after a click.

        Args:
            frame (ttk.Frame): Frame to add to.

        Returns:
            ttk.Frame: Row to place.
        """
        row = ttk.Frame(frame)
        row.columnconfigure(0, weight=1)
        self.stop_button = ttk.Button(row, text="Stop experiment", command=self.ask_stop)
        self.stop_button.grid(row=0, column=0, sticky="e")
        self.question_row = ttk.Frame(row)
        self.question_row.columnconfigure(0, weight=1)
        ttk.Label(self.question_row, text=STOP_QUESTION, style="Warning.TLabel").grid(row=0, column=0, sticky="w")
        keep_button = ttk.Button(self.question_row, text="Keep running", command=self.keep_running)
        keep_button.grid(row=0, column=1, padx=ROW_GAP_PX)
        self.confirm_button = ttk.Button(self.question_row, text="Stop", command=self.stop)
        self.confirm_button.grid(row=0, column=2)
        return row

    def ask_stop(self):
        """Ask before stopping, inside the window so the display goes on."""
        if not self.is_stopping:
            self.stop_button.grid_remove()
            self.question_row.grid(row=0, column=0, sticky="ew")

    def keep_running(self):
        """Take back the question."""
        self.question_row.grid_remove()
        self.stop_button.grid()

    def stop(self):
        """Stop the experiment at the next frame."""
        self.is_stopping = True
        self.run_process.request_stop()
        self.keep_running()
        self.stop_button.configure(state="disabled", text="Stopping")
        self.state_panel.show("Stopping", "")

    def _refresh(self):
        """Show the latest state, and hand over when the experiment has ended."""
        if not self.run_process.is_running():
            self.window.destroy()
            self.on_finished(self.run_process.finish())
            return
        if not self.has_timeline and not self.is_stopping:
            self.state_panel.show("Experiment running", "The timeline is switched off (--no-timeline)")
        elif not self.is_stopping:
            self._show_progress(time.time())
        self.window.after(REFRESH_MS, self._refresh)

    def _show_progress(self, unix_sec):
        """Show where the experiment is.

        Args:
            unix_sec (float): Current clock time.
        """
        progress = self.run_process.read_progress()
        if progress is None:
            return
        self.tracker.update(progress)
        state = self.tracker.compute_state(unix_sec)
        self.state_panel.show(
            state.title, state.detail, state.caption, state.countdown_sec, is_active=state.is_stimulus_on
        )
        self.run_bar.set_position(state.elapsed_sec)
        self.time_left_var.set(format_time_left(state.elapsed_sec, self.plan.total_duration_sec))
        self.trigger_var.set(self.tracker.describe_trigger(unix_sec))
