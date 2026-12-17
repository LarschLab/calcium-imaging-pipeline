"""Window that stays open while an experiment runs: shows where it is and can stop it."""

import tkinter as tk
from tkinter import messagebox, ttk

from gui_theme import DARK_CONSOLE_THEME

REFRESH_MS = 250
PADDING_PX = 16
STATUS_WIDTH_CHARS = 60


class RunWindow:
    """Follow one experiment. Nothing in this window can slow down the stimulus process."""

    def __init__(self, parent, run_process, on_finished):
        """Open the window and start following the run.

        Args:
            parent (tkinter.Tk): Main window.
            run_process (run_process.RunProcess): Started experiment.
            on_finished (callable): Called with the run record after the experiment has ended.
        """
        self.run_process = run_process
        self.on_finished = on_finished
        self.status_var = tk.StringVar(value="Starting")
        self.window = tk.Toplevel(parent)
        self.window.title(f"Experiment running: {run_process.record.stem}")
        self.window.configure(background=DARK_CONSOLE_THEME["panel_bg"])
        self.window.protocol("WM_DELETE_WINDOW", self.ask_stop)
        self._build_widgets()
        self._refresh()

    def _build_widgets(self):
        """Create the status line and the stop button."""
        frame = ttk.Frame(self.window, padding=PADDING_PX)
        frame.grid(row=0, column=0, sticky="nsew")
        ttk.Label(frame, textvariable=self.status_var, width=STATUS_WIDTH_CHARS).grid(row=0, column=0, sticky="w")
        self.stop_button = ttk.Button(frame, text="Stop experiment", command=self.ask_stop)
        self.stop_button.grid(row=1, column=0, sticky="e", pady=(PADDING_PX, 0))

    def _refresh(self):
        """Show the latest state, and hand over when the experiment has ended."""
        progress = self.run_process.read_progress()
        if progress is not None:
            self.show_progress(progress)
        if self.run_process.is_running():
            self.window.after(REFRESH_MS, self._refresh)
            return
        self.window.destroy()
        self.on_finished(self.run_process.finish())

    def show_progress(self, progress):
        """Show where the experiment is.

        Args:
            progress (dict): State from `dots_runner.EventLog.get_progress`.
        """
        self.status_var.set(f"Block {progress['block_num']}: {progress['event']}")

    def ask_stop(self):
        """Stop the experiment if the operator confirms."""
        question = "Stop the experiment now?\n\nThe logs up to now are kept as an incomplete run."
        if messagebox.askyesno("Stop experiment", question, parent=self.window, default=messagebox.NO):
            self.run_process.request_stop()
            if not self.window.winfo_exists():  # the experiment ended while the question was open
                return
            self.stop_button.configure(state="disabled", text="Stopping")
