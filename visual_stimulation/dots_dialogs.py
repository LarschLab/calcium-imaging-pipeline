"""Windows before and after an experiment: the checklist, and the questions about fish and anatomy."""

import tkinter as tk
from tkinter import ttk

import run_files
from gui_theme import DARK_CONSOLE_THEME

PADDING_PX = 16
ROW_GAP_PX = 8
TEXT_WIDTH_PX = 560

ANATOMY_FIELDS = {
    "frames_per_slice_anatomy": "Frames / slice",
    "step_size_um_anatomy": "Step size (um)",
    "wavelenght_anatomy": "Wavelength (nm)",  # spelled like this in all existing metadata files
    "AOM_anatomy": "AOM",
}
# These are used in calculations later, so they must be numbers. The AOM can be a range such as 40-70
NUMERIC_ANATOMY_FIELDS = ("frames_per_slice_anatomy", "step_size_um_anatomy")
DEFAULT_ANATOMY_PARAMS = {
    "frames_per_slice_anatomy": 90,
    "step_size_um_anatomy": 2,
    "wavelenght_anatomy": 850,
    "AOM_anatomy": 57,
}

FISH_ALIVE = "alive"
FISH_DIED = "died"


def parse_post_run_values(fish_status, comments, anatomy_texts):
    """Check the answers given after a run and convert them to metadata.

    Args:
        fish_status (str): ``FISH_ALIVE``, ``FISH_DIED`` or empty.
        comments (str): General comments.
        anatomy_texts (dict): Anatomy parameter name to typed text. All empty means that no
            anatomy stack was taken.

    Returns:
        dict: Metadata parameter name to value, without anatomy parameters if none was taken.

    Raises:
        ValueError: With one line per problem, for the operator.
    """
    problems = []
    if fish_status not in (FISH_ALIVE, FISH_DIED):
        problems.append("Choose whether the fish is alive or died.")
    anatomy_values = {name: text.strip() for name, text in anatomy_texts.items()}
    if not any(anatomy_values.values()):
        anatomy_values = {}
    for name in anatomy_values:
        if not anatomy_values[name]:
            problems.append(f"{ANATOMY_FIELDS[name]} is empty. Leave all four empty if there is no anatomy stack.")
        elif name in NUMERIC_ANATOMY_FIELDS:
            try:
                anatomy_values[name] = parse_positive_number(anatomy_values[name])
            except ValueError:
                problems.append(f"{ANATOMY_FIELDS[name]} must be a number above 0.")
    if problems:
        raise ValueError("\n".join(problems))
    new_values = {"fish_died": fish_status == FISH_DIED, "general_comments": comments.strip(), **anatomy_values}
    return new_values


def parse_positive_number(text):
    """Convert typed text to a number above 0.

    Args:
        text (str): Typed text.

    Returns:
        int | float: The number, as int if it is a whole number.

    Raises:
        ValueError: If it is not a finite number above 0.
    """
    number = float(text)
    if not 0 < number < float("inf"):
        raise ValueError(f"{text} is not a number above 0")
    number = int(number) if number.is_integer() else number
    return number


def describe_run_end(record):
    """Describe how a run ended, for the top of the window.

    Args:
        record (run_files.RunRecord): Ended run.

    Returns:
        str: One or more lines.
    """
    headlines = {
        run_files.STATUS_COMPLETE: "Run complete.",
        run_files.STATUS_STOPPED: "Run stopped. Everything up to that point is kept and marked incomplete.",
        run_files.STATUS_CRASHED: "Run ended by an error. Everything saved up to that point is marked incomplete.",
    }
    lines = [headlines[record.status]]
    if record.error:
        lines.append(record.error)
    lines.extend(record.warnings)
    if record.n_dropped_frames:
        lines.append(f"{record.n_dropped_frames} frames came late.")
    description = "\n".join(lines)
    return description


class PreRunChecklistDialog:
    """List of things to confirm. **Start** only works when all are ticked."""

    def __init__(self, parent, checklist_items):
        """Open the window and wait until it is closed.

        Args:
            parent (tkinter.Tk): Main window.
            checklist_items (list[str]): One text per item.
        """
        self.accepted = False
        self.window = tk.Toplevel(parent)
        self.window.title("Pre-run checklist")
        self.window.configure(background=DARK_CONSOLE_THEME["panel_bg"])
        self.window.transient(parent)
        self.window.grab_set()
        self.window.protocol("WM_DELETE_WINDOW", self.window.destroy)
        self.item_vars = [tk.BooleanVar(master=self.window, value=False) for _ in checklist_items]
        self._build_widgets(checklist_items)
        parent.wait_window(self.window)

    def _build_widgets(self, checklist_items):
        """Create the items and the buttons.

        Args:
            checklist_items (list[str]): One text per item.
        """
        frame = ttk.Frame(self.window, padding=PADDING_PX)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        intro = "Confirm each item before starting the experiment."
        ttk.Label(frame, text=intro).grid(row=0, column=0, sticky="ew", pady=(0, ROW_GAP_PX))
        for row, (item_text, item_var) in enumerate(zip(checklist_items, self.item_vars, strict=True), start=1):
            item = ttk.Checkbutton(frame, text=item_text, variable=item_var, command=self._update_start_state)
            item.grid(row=row, column=0, sticky="w", pady=ROW_GAP_PX / 2)
        buttons = ttk.Frame(frame)
        buttons.grid(row=len(checklist_items) + 1, column=0, sticky="ew", pady=(PADDING_PX, 0))
        buttons.columnconfigure((0, 1), weight=1)
        cancel_button = ttk.Button(buttons, text="Cancel", command=self.window.destroy)
        cancel_button.grid(row=0, column=0, sticky="ew", padx=(0, ROW_GAP_PX))
        self.start_button = ttk.Button(
            buttons, text="Start", command=self._start, state="disabled", style="Accent.TButton"
        )
        self.start_button.grid(row=0, column=1, sticky="ew")

    def _update_start_state(self):
        """Allow starting only when every item is ticked."""
        all_checked = all(item_var.get() for item_var in self.item_vars)
        self.start_button.configure(state="normal" if all_checked else "disabled")

    def _start(self):
        """Accept the checklist and close the window."""
        self.accepted = True
        self.window.destroy()


class PostRunDialog:
    """Ask what is only known after the run, and save it with the run.

    The stimulus logs are safe before this window opens, so closing it loses nothing.
    """

    def __init__(self, parent, record, comments, anatomy_params, copy_error=None, on_saved=None):
        """Open the window and wait until it is closed.

        Args:
            parent (tkinter.Tk): Main window, may be hidden.
            record (run_files.RunRecord): Ended run.
            comments (str): General comments typed before the run.
            anatomy_params (dict): Anatomy values to start with.
            copy_error (str): Why copying to the data drive failed, or None.
            on_saved (callable): Called with the entered anatomy values once they are saved.
        """
        self.record = record
        self.copy_error = copy_error
        self.on_saved = on_saved
        self.is_saved = False
        self.window = tk.Toplevel(parent)
        self.window.title("After the run")
        self.window.configure(background=DARK_CONSOLE_THEME["panel_bg"])
        self.window.protocol("WM_DELETE_WINDOW", self.window.destroy)
        self.fish_status_var = tk.StringVar(master=self.window, value="")
        self.comments_var = tk.StringVar(master=self.window, value=comments or "")
        self.anatomy_vars = {
            name: tk.StringVar(master=self.window, value=str(anatomy_params[name])) for name in ANATOMY_FIELDS
        }
        self.copy_status_var = tk.StringVar(master=self.window)
        self.problem_var = tk.StringVar(master=self.window)
        self._build_widgets()
        self._show_copy_status()
        self.window.grab_set()
        self.window.lift()
        parent.wait_window(self.window)

    def _build_widgets(self):
        """Create the parts of the window from top to bottom."""
        frame = ttk.Frame(self.window, padding=PADDING_PX)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        is_fine = self.record.status == run_files.STATUS_COMPLETE and not self.record.warnings
        headline_style = "TLabel" if is_fine else "Warning.TLabel"
        self._add_text(frame, 0, headline_style, text=describe_run_end(self.record))
        self._add_text(frame, 1, "Muted.TLabel", textvariable=self.copy_status_var)
        self._build_fish_section(frame, row=2)
        self._build_anatomy_section(frame, row=3)
        self._add_text(frame, 4, "Warning.TLabel", textvariable=self.problem_var)
        self._build_buttons(frame, row=5)

    def _add_text(self, frame, row, style, **options):
        """Add a line of text over the full width.

        Args:
            frame (ttk.Frame): Frame to add to.
            row (int): Grid row.
            style (str): Label style.
            **options (object): ``text`` or ``textvariable``.
        """
        label = ttk.Label(frame, style=style, wraplength=TEXT_WIDTH_PX, justify="left", **options)
        label.grid(row=row, column=0, sticky="w", pady=(0, ROW_GAP_PX))

    def _build_fish_section(self, frame, row):
        """Add fish ID and session as fixed text, then status and comments.

        Args:
            frame (ttk.Frame): Frame to add to.
            row (int): Grid row.
        """
        section = ttk.LabelFrame(frame, text="Fish after the run", padding=PADDING_PX)
        section.grid(row=row, column=0, sticky="ew", pady=ROW_GAP_PX)
        section.columnconfigure(1, weight=1)
        ttk.Label(section, text="Run").grid(row=0, column=0, sticky="w")
        ttk.Label(section, text=self.record.stem).grid(row=0, column=1, sticky="w", padx=ROW_GAP_PX)
        ttk.Label(section, text="Fish status").grid(row=1, column=0, sticky="w", pady=ROW_GAP_PX)
        choices = ttk.Frame(section)
        choices.grid(row=1, column=1, sticky="w", padx=ROW_GAP_PX)
        for column, (status, label) in enumerate(((FISH_ALIVE, "Alive"), (FISH_DIED, "Died"))):
            button = ttk.Radiobutton(choices, text=label, value=status, variable=self.fish_status_var)
            button.grid(row=0, column=column, padx=(0, PADDING_PX))
        ttk.Label(section, text="Comments").grid(row=2, column=0, sticky="w")
        ttk.Entry(section, textvariable=self.comments_var).grid(row=2, column=1, sticky="ew", padx=ROW_GAP_PX)

    def _build_anatomy_section(self, frame, row):
        """Add the four anatomy fields.

        Args:
            frame (ttk.Frame): Frame to add to.
            row (int): Grid row.
        """
        section = ttk.LabelFrame(frame, text="Anatomy stack", padding=PADDING_PX)
        section.grid(row=row, column=0, sticky="ew", pady=ROW_GAP_PX)
        hint = "Filled in from your last run, or with defaults. Leave all four empty if there is no anatomy stack."
        ttk.Label(section, text=hint, style="Muted.TLabel").grid(row=0, column=0, columnspan=4, sticky="w")
        for column, (name, label) in enumerate(ANATOMY_FIELDS.items()):
            section.columnconfigure(column, weight=1)
            ttk.Label(section, text=label).grid(row=1, column=column, sticky="w", pady=(ROW_GAP_PX, 0))
            entry = ttk.Entry(section, textvariable=self.anatomy_vars[name], width=12)
            entry.grid(row=2, column=column, sticky="ew", padx=(0, ROW_GAP_PX))

    def _build_buttons(self, frame, row):
        """Add the buttons. **Try again** only shows while files are missing on the data drive.

        Args:
            frame (ttk.Frame): Frame to add to.
            row (int): Grid row.
        """
        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, sticky="e", pady=(ROW_GAP_PX, 0))
        self.retry_button = ttk.Button(buttons, text="Try again to copy", command=self._publish)
        self.retry_button.grid(row=0, column=0, padx=ROW_GAP_PX)
        self.skip_button = ttk.Button(buttons, text="Skip, keep logs only", command=self.window.destroy)
        self.skip_button.grid(row=0, column=1, padx=ROW_GAP_PX)
        self.save_button = ttk.Button(buttons, text="Save", command=self.save, style="Accent.TButton")
        self.save_button.grid(row=0, column=2)

    def _show_copy_status(self):
        """Say where the files are, and offer to try again if they are not on the data drive."""
        if self.copy_error is None:
            self.copy_status_var.set(f"Logs are in {self.record.published_dir}")
            self.retry_button.grid_remove()
            return
        self.copy_status_var.set(
            f"Not on the data drive: {self.copy_error}\nAll files are safe on this PC in {self.record.local_dir}"
        )
        self.retry_button.grid()

    def save(self):
        """Save the answers with the run, and close the window if everything arrived."""
        anatomy_texts = {name: variable.get() for name, variable in self.anatomy_vars.items()}
        try:
            new_values = parse_post_run_values(self.fish_status_var.get(), self.comments_var.get(), anatomy_texts)
            # An earlier save may have written anatomy values that were emptied since
            emptied_names = [name for name in ANATOMY_FIELDS if name not in new_values]
            run_files.update_local_metadata(self.record, new_values, emptied_names)
        except (ValueError, OSError) as error:
            self.problem_var.set(str(error))
            return
        self.problem_var.set("")
        self.is_saved = True
        self.skip_button.configure(text="Close")
        anatomy_values = {name: new_values[name] for name in ANATOMY_FIELDS if name in new_values}
        if anatomy_values and self.on_saved is not None:
            self.on_saved(anatomy_values)
        self._publish()

    def _publish(self):
        """Copy what is missing to the data drive. Close the window if that was the last step."""
        self.copy_error = run_files.try_to_publish(self.record)
        self._show_copy_status()
        if self.is_saved and self.copy_error is None:
            self.window.destroy()
