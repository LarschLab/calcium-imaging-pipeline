"""Window of the visual test: settings, start and stop, and what the projector shows now."""

import time
import tkinter as tk
from tkinter import ttk

import visual_test
from gui_theme import DARK_CONSOLE_THEME
from timeline_view import (
    COLOR_ACTIVE,
    COLOR_EMPTY,
    COLOR_STILL,
    BarSegment,
    PositionBar,
    StatePanel,
    build_legend,
    format_time_left,
)

REFRESH_MS = 100
STOP_TIMEOUT_SEC = 0.8  # a process that does not react, for example while PsychoPy loads, is ended
WINDOW_WIDTH_PX = 860
PADDING_PX = 16
ROW_GAP_PX = 10
ENTRY_WIDTH_CHARS = 6
BOUT_WIDTH_PX = 6
REPETITION_GAP_FRACTION = 0.01
SETTINGS = {
    "repetitions": ("Repetitions", visual_test.DEFAULT_REPETITIONS),
    "pause_before": ("Pause before (s)", visual_test.DEFAULT_PAUSE_SEC),
    "pause_after": ("Pause after (s)", visual_test.DEFAULT_PAUSE_SEC),
    "radius": ("Dot radius (cm)", visual_test.DEFAULT_RADIUS_CM),
}
PHASE_TITLES = {
    visual_test.PHASE_BLANK: "Blank",
    visual_test.PHASE_STILL: "Dots visible, not moving",
    visual_test.PHASE_MOVING: "Dots moving",
}
PHASE_COLORS = {
    visual_test.PHASE_BLANK: COLOR_EMPTY,
    visual_test.PHASE_STILL: COLOR_STILL,
    visual_test.PHASE_MOVING: COLOR_ACTIVE,
}


def build_test_segments(test):
    """Build the bar of the whole test.

    Args:
        test (visual_test.VisualTest): Test to show.

    Returns:
        tuple[list[BarSegment], list[tuple[float, str]]]: Segments, and the repetition numbers.
    """
    segments = []
    labels = []
    gap_sec = test.repetition_sec * REPETITION_GAP_FRACTION
    for repetition in range(test.n_repetitions):
        start_sec = repetition * test.repetition_sec
        segments.append(BarSegment(start_sec, test.repetition_sec - gap_sec, COLOR_EMPTY))
        segments.append(BarSegment(start_sec + test.pause_before_sec, test.stimulus_sec, COLOR_STILL))
        moving_sec = test.movement_end_sec - test.movement_start_sec
        segments.append(BarSegment(start_sec + test.movement_start_sec, moving_sec, COLOR_ACTIVE))
        labels.append((start_sec + test.repetition_sec / 2, str(repetition + 1)))
    return segments, labels


def build_repetition_segments(test):
    """Build the bar of one repetition, with every bout.

    Args:
        test (visual_test.VisualTest): Test to show.

    Returns:
        tuple[list[BarSegment], list[tuple[float, str]]]: Segments, and the times of the changes.
    """
    stimulus_end_sec = test.pause_before_sec + test.stimulus_sec
    segments = [
        BarSegment(0, test.repetition_sec, COLOR_EMPTY),
        BarSegment(test.pause_before_sec, test.stimulus_sec, COLOR_STILL),
    ]
    for movement_sec in test.movement_times_sec:
        segments.append(BarSegment(test.pause_before_sec + movement_sec, 0, COLOR_ACTIVE, BOUT_WIDTH_PX))
    movement_middle_sec = (test.movement_start_sec + test.movement_end_sec) / 2
    labels = [
        (test.pause_before_sec, f"dots appear {test.pause_before_sec:.3g} s"),
        (movement_middle_sec, f"moving {test.movement_start_sec:.3g} to {test.movement_end_sec:.3g} s"),
        (stimulus_end_sec, f"dots gone {stimulus_end_sec:.3g} s"),
    ]
    return segments, labels


class VisualTestWindow:
    """Start, follow and stop visual tests. Stays in front of all other windows."""

    def __init__(
        self, parent, get_orientation, is_projector_free, create_process=visual_test.create_test_process, on_close=None
    ):
        """Open the window with the default settings.

        Args:
            parent (tkinter.Misc): Main window.
            get_orientation (callable): Returns the selected fish orientation.
            is_projector_free (callable): Returns whether nothing else uses the projector.
            create_process (callable): Creates the process from the test and the orientation.
            on_close (callable): Called after the window has closed, or None.
        """
        self.get_orientation = get_orientation
        self.is_projector_free = is_projector_free
        self.create_process = create_process
        self.on_close = on_close
        self.stimulus = visual_test.load_test_stimulus()
        self.process = None
        self.test = None
        self.stop_deadline = None
        self.is_closing = False
        self.window = tk.Toplevel(parent)
        self.window.title("Visual test bouts")
        self.window.configure(background=DARK_CONSOLE_THEME["panel_bg"])
        self.window.attributes("-topmost", True)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.setting_vars = {}
        self.orientation_var = tk.StringVar(master=self.window)
        self.time_left_var = tk.StringVar(master=self.window)
        self.problem_var = tk.StringVar(master=self.window)
        self._build_widgets()
        self._show_settings()
        self._refresh()

    def _build_widgets(self):
        """Create the parts of the window from top to bottom."""
        frame = ttk.Frame(self.window, padding=PADDING_PX)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1, minsize=WINDOW_WIDTH_PX)
        self.window.columnconfigure(0, weight=1)
        self._build_settings(frame).grid(row=0, column=0, sticky="ew")
        self.state_panel = StatePanel(frame)
        self.state_panel.grid(row=1, column=0, sticky="ew", pady=ROW_GAP_PX)

        titles = ttk.Frame(frame)
        titles.grid(row=2, column=0, sticky="ew")
        titles.columnconfigure(0, weight=1)
        ttk.Label(titles, text="Whole test").grid(row=0, column=0, sticky="w")
        ttk.Label(titles, textvariable=self.time_left_var, style="Muted.TLabel").grid(row=0, column=1)
        self.test_bar = PositionBar(frame)
        self.test_bar.grid(row=3, column=0, sticky="ew")
        ttk.Label(frame, text="This repetition").grid(row=4, column=0, sticky="w")
        self.repetition_bar = PositionBar(frame)
        self.repetition_bar.grid(row=5, column=0, sticky="ew")
        legend_entries = [(PHASE_TITLES[phase], color) for phase, color in PHASE_COLORS.items()]
        legend_entries.append(("Now", DARK_CONSOLE_THEME["text_fg"]))
        build_legend(frame, legend_entries).grid(row=6, column=0, sticky="w")
        ttk.Label(frame, textvariable=self.problem_var, style="Warning.TLabel", wraplength=WINDOW_WIDTH_PX).grid(
            row=7, column=0, sticky="w", pady=(ROW_GAP_PX, 0)
        )
        self._build_buttons(frame).grid(row=8, column=0, sticky="e")

    def _build_settings(self, frame):
        """Create the entries and the orientation text.

        Args:
            frame (ttk.Frame): Frame to add to.

        Returns:
            ttk.Frame: Row to place.
        """
        row = ttk.Frame(frame)
        self.setting_entries = []
        for index, (name, (label, default)) in enumerate(SETTINGS.items()):
            variable = tk.StringVar(master=self.window, value=f"{default:g}")
            variable.trace_add("write", self._on_setting_changed)
            self.setting_vars[name] = variable
            ttk.Label(row, text=label).grid(row=0, column=2 * index, padx=(0, ROW_GAP_PX))
            entry = ttk.Entry(row, textvariable=variable, width=ENTRY_WIDTH_CHARS)
            entry.grid(row=0, column=2 * index + 1, padx=(0, PADDING_PX))
            self.setting_entries.append(entry)
        orientation_column = 2 * len(SETTINGS)
        row.columnconfigure(orientation_column, weight=1)
        ttk.Label(row, textvariable=self.orientation_var, style="Muted.TLabel").grid(
            row=0, column=orientation_column, sticky="e"
        )
        return row

    def _build_buttons(self, frame):
        """Create the buttons.

        Args:
            frame (ttk.Frame): Frame to add to.

        Returns:
            ttk.Frame: Row to place.
        """
        row = ttk.Frame(frame)
        ttk.Button(row, text="Close", command=self.close).grid(row=0, column=0, padx=ROW_GAP_PX)
        self.start_button = ttk.Button(row, text="Start test", command=self._toggle, style="Accent.TButton")
        self.start_button.grid(row=0, column=1)
        return row

    def _on_setting_changed(self, *_):
        """Update the bars while typing.

        Args:
            *_ (object): Arguments of a Tk variable trace, not used.
        """
        if len(self.setting_vars) == len(SETTINGS):
            self._show_settings()

    def _show_settings(self):
        """Read the settings and draw the test they describe, or say what is wrong.

        Returns:
            bool: Whether the settings can be used.
        """
        try:
            values = {name: variable.get() for name, variable in self.setting_vars.items()}
            self.test = visual_test.parse_visual_test(**values, stimulus=self.stimulus)
        except ValueError as error:
            self.problem_var.set(str(error))
            return False
        self.problem_var.set("")
        self.test_bar.show(*build_test_segments(self.test), self.test.total_sec)
        self.repetition_bar.show(*build_repetition_segments(self.test), self.test.repetition_sec)
        self._show_position(0, 0)
        self.state_panel.show("Ready", f"{self.test.n_repetitions} repetitions")
        return True

    def is_running(self):
        """Check whether a test uses the projector.

        Returns:
            bool: True from the start until its process has ended.
        """
        return self.process is not None

    def _toggle(self):
        """Start a test, or stop the running one."""
        if self.is_running():
            self.stop()
        else:
            self.start()

    def start(self):
        """Start a test with the settings in the window."""
        if not self._show_settings():
            return
        if not self.is_projector_free():
            self.problem_var.set("The projector is in use.")
            return
        self.process = self.create_process(self.test, self.get_orientation())
        self.process.start()
        self.stop_deadline = None
        self._lock_settings(True)
        self.state_panel.show("Opening the projector", "This takes a few seconds")

    def stop(self):
        """Ask the running test to stop. If it does not react, its process is ended."""
        if self.is_running() and self.stop_deadline is None:
            self.process.request_stop()
            self.stop_deadline = time.monotonic() + STOP_TIMEOUT_SEC

    def close(self):
        """Stop the test and close the window once the projector is free."""
        self.is_closing = True
        self.stop()
        self.window.withdraw()

    def _lock_settings(self, is_locked):
        """Allow changes only while no test runs.

        Args:
            is_locked (bool): Whether a test runs.
        """
        for entry in self.setting_entries:
            entry.configure(state="disabled" if is_locked else "normal")
        self.start_button.configure(text="Stop test" if is_locked else "Start test")

    def _refresh(self):
        """Follow the process, and close the window when that was asked for."""
        if self.is_running():
            self._follow_process()
        else:
            self.orientation_var.set(f"Orientation: {self.get_orientation()}")
        if self.is_closing and not self.is_running():
            self.window.destroy()
            if self.on_close is not None:
                self.on_close()
            return
        self.window.after(REFRESH_MS, self._refresh)

    def _follow_process(self):
        """Show the current moment, or the result after the process has ended."""
        has_ended = not self.process.is_running()  # checked first, so the last message is not missed
        progress = self.process.read_progress() or {}
        if has_ended:
            self._show_end(progress.get("error"))
            return
        if self.stop_deadline is not None:
            self.state_panel.show("Stopping", "")
            if time.monotonic() > self.stop_deadline:
                self.process.process.kill()
            return
        if "repetition" in progress:
            self._show_progress(progress["repetition"], time.time() - progress["start_unix_sec"])

    def _show_end(self, error_text):
        """Show how the test ended and allow the next one.

        Args:
            error_text (str): Error reported by the process, or None.
        """
        is_stopped = self.stop_deadline is not None
        exit_code = self.process.process.exitcode
        self.process = None
        self._lock_settings(False)
        if error_text is None and exit_code != 0 and not is_stopped:
            error_text = f"the process ended unexpectedly (exit code {exit_code})"
        if is_stopped:
            self.state_panel.show("Test stopped", "")
            self._show_position(0, 0)
        elif error_text is not None:
            self.state_panel.show("Test failed", "", stripe_color=DARK_CONSOLE_THEME["danger"])
            self.problem_var.set(f"The test could not be shown: {error_text}")
        else:
            self.state_panel.show("Test finished", "")
            self._show_position(self.test.n_repetitions - 1, self.test.repetition_sec)

    def _show_progress(self, repetition, time_sec):
        """Show what is on the projector now.

        Args:
            repetition (int): Current repetition, counted from 0.
            time_sec (float): Time since this repetition started.
        """
        state = visual_test.compute_test_state(self.test, repetition, time_sec)
        is_moving = state.phase == visual_test.PHASE_MOVING
        caption = "" if state.next_change_sec is None else "stops in" if is_moving else "next movement in"
        self.state_panel.show(
            PHASE_TITLES[state.phase],
            f"Repetition {repetition + 1} of {self.test.n_repetitions}",
            caption,
            state.next_change_sec,
            stripe_color=PHASE_COLORS[state.phase],
            is_active=is_moving,
        )
        self._show_position(repetition, time_sec)

    def _show_position(self, repetition, time_sec):
        """Move both markers.

        Args:
            repetition (int): Current repetition, counted from 0.
            time_sec (float): Time since this repetition started.
        """
        elapsed_sec = visual_test.compute_test_state(self.test, repetition, time_sec).elapsed_sec
        self.repetition_bar.set_position(elapsed_sec - repetition * self.test.repetition_sec)
        self.test_bar.set_position(elapsed_sec)
        self.time_left_var.set(format_time_left(elapsed_sec, self.test.total_sec))
