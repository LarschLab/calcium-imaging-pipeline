"""Main window of the dots experiments: enter the settings, review the plan and start the run."""

import argparse
import datetime as dt
import random
import time
import tkinter as tk
from functools import partial
from tkinter import filedialog, messagebox, ttk

import dots_runner
import run_files
from dots_dialogs import DEFAULT_ANATOMY_PARAMS, PostRunDialog, PreRunChecklistDialog
from dots_gui_fields import (
    DERIVED_FUNCTIONAL_FIELDS,
    DERIVED_METADATA_FIELDS,
    FIELD_DISPLAY_LABELS,
    FIELD_GROUP_NAMES,
    FIELD_HELP_TEXT,
    FISH_ORIENTATIONS,
    SECTION_COLUMNS,
    SECTION_FISH,
    SECTION_MICROSCOPE,
    SECTION_MORE,
    SECTION_ORIENTATION,
    SECTION_RESPONSES,
    sort_fields_into_sections,
)
from dots_gui_settings import (
    ANATOMY_KEY,
    AUTO_BLOCK_FIELD_NAME,
    AUTO_REST_FIELD_NAME,
    FUNCTIONAL_PARAMS_BY_MODE_KEY,
    NEVER_REMEMBERED_FIELDS,
    REMEMBERED_METADATA_FIELDS,
    STIMULI_PARAMS_BY_MODE_KEY,
    build_remembered_gui_settings,
    get_dict,
    load_gui_settings,
    save_gui_settings,
)
from dots_protocol import (
    MOCK_OUTPUT_ROOT,
    MODE_CHOICES,
    MODE_LABELS,
    MODE_LOOP_BLOCKS,
    MODE_LOOP_STIMULI,
    SAMPLE_STIMULI_DIR,
    build_run_plan,
    compute_block_volumes,
    get_mode_defaults,
    load_stimuli_catalog,
    prepare_run_config,
)
from gui_theme import DARK_CONSOLE_THEME, apply_dark_theme
from gui_tooltip import DelayedTooltip
from line_fish_alignment import create_alignment_process
from plan_texts import (
    build_compact_preview_summary,
    build_pre_run_checklist_items,
    explain_block_volumes,
    explain_why_not_runnable,
    format_block_volume_count,
    warn_short_gap,
)
from review_timeline import ReviewTimeline
from run_process import RunProcess, run_worker, run_worker_without_progress
from run_window import RunWindow
from visual_test_window import VisualTestWindow

AUTO_PREVIEW_DEBOUNCE_MS = 400
ALIGNMENT_REFRESH_MS = 100
ALIGNMENT_STOP_TIMEOUT_SEC = 0.8  # a marker that does not react, for example while PsychoPy loads, is ended
ORIENT_BUTTON_TEXT = "Orient fish"
CLOSE_MARKER_BUTTON_TEXT = "Close marker"
DEFAULT_WINDOW_WIDTH_PX = 1400
DEFAULT_WINDOW_HEIGHT_PX = 900
MIN_WINDOW_WIDTH_PX = 1100
MIN_WINDOW_HEIGHT_PX = 1
SMALLEST_SCREEN_WIDTH_PX = 640
SMALLEST_SCREEN_HEIGHT_PX = 480
OUTER_PADDING_PX = 12
SECTION_PADDING_PX = 8
FIELD_GAP_PX = 8
WINDOW_SAFETY_MARGIN_PX = 80
MOUSEWHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")  # Windows and macOS, Linux up, Linux down
MOUSEWHEEL_STEP = 120  # size of one step of the wheel on Windows
DEFAULT_ORIENTATION = "bottom-left"
DEFAULT_INITIAL_MODE = MODE_LOOP_BLOCKS
REPETITIONS_PER_BLOCK = 2
STIMULUS_SHUFFLE_SEED_LIMIT = 2**32
NO_PLAN_SUMMARY = "Load a stimulus folder and review parameters. Preview refreshes automatically."
PREVIEW_PENDING_RUN_BLOCK_REASON = "Wait for auto-preview to refresh current settings before running."


def derive_standard_trials_per_block(stimuli_catalog):
    """Compute how many trials a block has if every stimulus is shown the standard number of times.

    Args:
        stimuli_catalog (list[StimulusSpec]): Stimuli.

    Returns:
        int: Trials per block.
    """
    n_stimuli = len({stimulus.runtime_key for stimulus in stimuli_catalog})
    return n_stimuli * REPETITIONS_PER_BLOCK


def format_field_label(group, field):
    """Get the label of a field.

    Args:
        group (str): Field group.
        field (str): Parameter name.

    Returns:
        str: Label with its unit, or the parameter name if it has no label.
    """
    plain_name = field.replace("_", " ")
    label = FIELD_DISPLAY_LABELS.get(group, {}).get(field, plain_name)
    return label


def coerce_value(raw_value, default_value):
    """Convert a typed value to the type of its default.

    Args:
        raw_value (str | bool): Value of the input field.
        default_value (object): Default of the parameter.

    Returns:
        object: Value as bool, int, float or text; None for an empty field without a default.

    Raises:
        ValueError: If a number is expected and the text is none.
    """
    if isinstance(default_value, bool):
        return bool(raw_value)
    if raw_value == "" and default_value is None:
        return None
    if isinstance(default_value, (int, float)):
        return type(default_value)(raw_value)
    return raw_value


def compute_scroll_units(event):
    """Convert a turn of the mouse wheel to lines.

    Args:
        event (tkinter.Event): Wheel event of Windows, macOS or Linux.

    Returns:
        int: Lines to scroll down, negative for up, or None if the wheel did not move.
    """
    linux_units = {4: -1, 5: 1}.get(getattr(event, "num", None))
    if linux_units is not None:
        return linux_units
    wheel_turn = int(getattr(event, "delta", 0))
    if wheel_turn == 0:
        return None
    if abs(wheel_turn) >= MOUSEWHEEL_STEP:
        n_steps = int(-wheel_turn / MOUSEWHEEL_STEP)
        return n_steps
    return -1 if wheel_turn > 0 else 1


class DotsGuiApp:
    """Main window. Every change of a setting makes a new plan, and only a current plan can run."""

    def __init__(self, root, initial_mode, has_timeline=True):
        """Create the window and load the remembered settings.

        Args:
            root (tkinter.Tk): Main window.
            initial_mode (str): Protocol to start with.
            has_timeline (bool): Whether a running experiment shows where it is.
        """
        self.root = root
        self.has_timeline = has_timeline
        self.root.title("Dots Experiment Launcher")
        self._configure_window_geometry()

        self.mode_var = tk.StringVar(value=initial_mode)
        self.stimuli_dir_var = tk.StringVar()
        self.mock_mode_var = tk.BooleanVar(value=False)
        self.mock_output_root_var = tk.StringVar(value=str(MOCK_OUTPUT_ROOT))
        self.summary_var = tk.StringVar(value=NO_PLAN_SUMMARY)
        self.status_var = tk.StringVar(value="Waiting for input.")
        self.volumes_title_var = tk.StringVar()
        self.volumes_parts_var = tk.StringVar()
        self.volumes_total_var = tk.StringVar()
        self.volumes_warning_var = tk.StringVar()
        self.volumes_footer_var = tk.StringVar()
        self.volumes_explanation_var = tk.StringVar()

        self.field_vars = {}  # group to field to variable
        self.runtime_defaults = {}
        self.current_plan = None
        self._preview_after_id = None
        self.preview_is_current = False
        self.run_block_reason = PREVIEW_PENDING_RUN_BLOCK_REASON
        self.remembered_settings = load_gui_settings()
        self.stimulus_shuffle_seed = random.randrange(STIMULUS_SHUFFLE_SEED_LIMIT)
        self.auto_n_trials_per_block = True
        self._is_setting_derived_value = False
        self.visual_test_window = None
        self.alignment_process = None
        self.alignment_stop_deadline = None
        self.is_experiment_running = False

        apply_dark_theme(self.root)
        self._build_layout()
        self._load_mode(initial_mode)

    def _build_layout(self):
        """Create the window in the order of work at the rig.

        Packing order decides what stays visible on a small screen: the footer with volumes and
        **Run** first, then steps 1 to 4, then the timeline. Step 5 takes the rest and scrolls.
        """
        self.section_frames = {}
        self._build_footer().pack(side="bottom", fill="x")
        self._build_protocol_section().pack(side="top", fill="x", padx=OUTER_PADDING_PX, pady=(OUTER_PADDING_PX, 0))
        self._build_fish_sections().pack(side="top", fill="x", padx=OUTER_PADDING_PX, pady=(FIELD_GAP_PX, 0))
        self._build_review_section().pack(side="bottom", fill="x", padx=OUTER_PADDING_PX, pady=FIELD_GAP_PX)
        self._build_microscope_section().pack(
            side="top", fill="both", expand=True, padx=OUTER_PADDING_PX, pady=(FIELD_GAP_PX, 0)
        )
        self.stimuli_dir_var.trace_add("write", self._on_stimuli_dir_change)
        self.mock_output_root_var.trace_add("write", self._on_mock_output_root_change)
        self._update_mock_output_visibility()

    def _build_protocol_section(self):
        """Create step 1: protocol, stimulus folder and mock run.

        Returns:
            ttk.LabelFrame: Section to place in the window.
        """
        section = ttk.LabelFrame(self.root, text="1. Protocol", padding=SECTION_PADDING_PX)
        section.columnconfigure(2, weight=1)
        self.mode_menu = ttk.Combobox(section, state="readonly", values=[MODE_LABELS[mode] for mode in MODE_CHOICES])
        self.mode_menu.current(MODE_CHOICES.index(self.mode_var.get()))
        self.mode_menu.bind("<<ComboboxSelected>>", self._on_mode_selected)
        stimuli_dir_entry = ttk.Entry(section, textvariable=self.stimuli_dir_var)
        self.mock_mode_button = ttk.Checkbutton(
            section, text="Mock run", variable=self.mock_mode_var, command=self._on_mock_mode_toggle
        )
        first_row = (
            self.mode_menu,
            ttk.Label(section, text="Stimulus folder"),
            stimuli_dir_entry,
            ttk.Button(section, text="Browse", command=self._browse_stimuli_dir),
            ttk.Button(section, text="Use sample", command=self._use_sample_stimuli),
            self.mock_mode_button,
        )
        for column, widget in enumerate(first_row):
            widget.grid(row=0, column=column, sticky="ew", padx=(0, FIELD_GAP_PX))

        self.mock_output_label = ttk.Label(section, text="Mock output folder")
        self.mock_output_label.grid(row=1, column=1, sticky="w", padx=(0, FIELD_GAP_PX), pady=(FIELD_GAP_PX, 0))
        self.mock_output_row = ttk.Frame(section)
        self.mock_output_row.grid(row=1, column=2, columnspan=2, sticky="ew", pady=(FIELD_GAP_PX, 0))
        self.mock_output_row.columnconfigure(0, weight=1)
        mock_output_entry = ttk.Entry(self.mock_output_row, textvariable=self.mock_output_root_var)
        mock_output_entry.grid(row=0, column=0, sticky="ew", padx=(0, FIELD_GAP_PX))
        ttk.Button(self.mock_output_row, text="Browse", command=self._browse_mock_output_root).grid(row=0, column=1)
        for widget in (self.mode_menu, stimuli_dir_entry, mock_output_entry):
            self._bind_mousewheel(widget, self._on_non_scrollable_input_mousewheel)
        return section

    def _on_mode_selected(self, _):
        """Load the protocol that was chosen in the list.

        Args:
            _ (tkinter.Event): Not used.
        """
        self._load_mode(MODE_CHOICES[self.mode_menu.current()])

    def _build_fish_sections(self):
        """Create steps 2 to 4: fish, orientation and responses.

        Returns:
            ttk.Frame: Row with the three sections.
        """
        row = ttk.Frame(self.root, style="Root.TFrame")
        row.columnconfigure(0, weight=3)
        row.columnconfigure((1, 2), weight=2)
        titles = {
            SECTION_FISH: "2. Fish",
            SECTION_ORIENTATION: "3. Orient fish",
            SECTION_RESPONSES: "4. Check responses",
        }
        sections = {}
        for column, (section_name, title) in enumerate(titles.items()):
            section = ttk.LabelFrame(row, text=title, padding=SECTION_PADDING_PX)
            gap_px = 0 if column == 0 else FIELD_GAP_PX
            section.grid(row=0, column=column, sticky="nsew", padx=(gap_px, 0))
            section.columnconfigure(0, weight=1)
            sections[section_name] = section

        self.section_frames[SECTION_FISH] = ttk.Frame(sections[SECTION_FISH])
        self.section_frames[SECTION_FISH].grid(row=0, column=0, sticky="ew")

        orientation_section = sections[SECTION_ORIENTATION]
        self.section_frames[SECTION_ORIENTATION] = ttk.Frame(orientation_section)
        self.section_frames[SECTION_ORIENTATION].grid(row=0, column=0, sticky="ew")
        self.orient_button = ttk.Button(
            orientation_section, text=ORIENT_BUTTON_TEXT, command=self._toggle_fish_alignment
        )
        self.orient_button.grid(row=0, column=1, padx=(FIELD_GAP_PX, 0))
        hint = "Also sets the direction of the test bouts and stimuli."
        ttk.Label(orientation_section, text=hint, style="Muted.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(FIELD_GAP_PX, 0)
        )

        visual_test_button = ttk.Button(
            sections[SECTION_RESPONSES], text="Visual test bouts", command=self._open_visual_test
        )
        visual_test_button.grid(row=0, column=0, sticky="ew", pady=(0, FIELD_GAP_PX))
        self.section_frames[SECTION_RESPONSES] = ttk.Frame(sections[SECTION_RESPONSES])
        self.section_frames[SECTION_RESPONSES].grid(row=1, column=0, sticky="ew")
        return row

    def _build_microscope_section(self):
        """Create step 5: microscope, stimulus timing, volume count and the folded extra settings.

        Returns:
            ttk.LabelFrame: Section to place in the window; its content scrolls if it does not fit.
        """
        section = ttk.LabelFrame(self.root, text="5. Microscope and stimulus timing", padding=SECTION_PADDING_PX)
        section.columnconfigure(0, weight=1)
        section.rowconfigure(0, weight=1)
        self.forms_canvas = tk.Canvas(
            section, highlightthickness=0, borderwidth=0, background=DARK_CONSOLE_THEME["panel_bg"]
        )
        self.forms_canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(section, orient="vertical", command=self.forms_canvas.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.forms_canvas.configure(yscrollcommand=scrollbar.set)
        self.forms_canvas.bind("<Configure>", self._on_forms_canvas_resize)
        self.forms_canvas.bind("<Enter>", self._bind_forms_mousewheel)
        self.forms_canvas.bind("<Leave>", self._unbind_forms_mousewheel)

        content = ttk.Frame(self.forms_canvas)
        content.columnconfigure(0, weight=3)
        content.columnconfigure(1, weight=2)
        content.bind("<Configure>", self._sync_forms_scrollregion)
        self.forms_canvas_window = self.forms_canvas.create_window((0, 0), window=content, anchor="nw")
        self.forms_container = content

        self.section_frames[SECTION_MICROSCOPE] = ttk.Frame(content)
        self.section_frames[SECTION_MICROSCOPE].grid(row=0, column=0, sticky="new")
        self._build_volume_panel(content).grid(row=0, column=1, sticky="new", padx=(2 * OUTER_PADDING_PX, 0))
        ttk.Label(content, text="More settings").grid(row=1, column=0, sticky="w", pady=FIELD_GAP_PX)
        self.section_frames[SECTION_MORE] = ttk.Frame(content)
        self.section_frames[SECTION_MORE].grid(row=2, column=0, columnspan=2, sticky="ew")
        return section

    def _build_volume_panel(self, parent):
        """Create the text that says how many volumes to enter in ScanImage.

        Args:
            parent (ttk.Frame): Frame to add to.

        Returns:
            ttk.Frame: Panel to place.
        """
        panel = ttk.Frame(parent)
        ttk.Label(panel, textvariable=self.volumes_title_var).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(panel, textvariable=self.volumes_parts_var).grid(row=1, column=0, sticky="sw")
        ttk.Label(panel, textvariable=self.volumes_total_var, style="Total.TLabel").grid(
            row=1, column=1, sticky="w", padx=(FIELD_GAP_PX, 0)
        )
        ttk.Label(panel, textvariable=self.volumes_explanation_var, style="Muted.TLabel", justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(panel, textvariable=self.volumes_warning_var, style="Warning.TLabel", justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w"
        )
        return panel

    def _build_review_section(self):
        """Create step 6: summary, timeline and legend.

        Returns:
            ttk.LabelFrame: Section to place in the window.
        """
        section = ttk.LabelFrame(self.root, text="6. Review", padding=SECTION_PADDING_PX)
        section.columnconfigure(0, weight=1)
        ttk.Label(section, textvariable=self.summary_var, style="Muted.TLabel").grid(row=0, column=0, sticky="ew")
        self.review_timeline = ReviewTimeline(section)
        self.review_timeline.grid(row=1, column=0, sticky="ew", pady=(FIELD_GAP_PX, 0))
        return section

    def _build_footer(self):
        """Create the line that is always visible: status, volumes, Quit and Run.

        Returns:
            ttk.Frame: Footer to place in the window.
        """
        footer = ttk.Frame(self.root, padding=OUTER_PADDING_PX)
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status_var, style="Muted.TLabel").grid(row=0, column=0, sticky="ew")
        ttk.Label(footer, textvariable=self.volumes_footer_var).grid(row=0, column=1, padx=OUTER_PADDING_PX)
        ttk.Button(footer, text="Quit", command=self.root.destroy).grid(row=0, column=2, padx=(0, FIELD_GAP_PX))
        self.run_button = ttk.Button(
            footer, text="Run", width=20, command=self.run_plan, state="disabled", style="Accent.TButton"
        )
        self.run_button.grid(row=0, column=3)
        return footer

    def _configure_window_geometry(self):
        """Make the window as large as planned, or smaller if the screen is."""
        available_width = max(self.root.winfo_screenwidth() - WINDOW_SAFETY_MARGIN_PX, SMALLEST_SCREEN_WIDTH_PX)
        available_height = max(self.root.winfo_screenheight() - WINDOW_SAFETY_MARGIN_PX, SMALLEST_SCREEN_HEIGHT_PX)
        startup_width = min(DEFAULT_WINDOW_WIDTH_PX, available_width)
        startup_height = min(DEFAULT_WINDOW_HEIGHT_PX, available_height)
        self.root.geometry(f"{startup_width}x{startup_height}")
        self.root.minsize(min(MIN_WINDOW_WIDTH_PX, available_width), MIN_WINDOW_HEIGHT_PX)

    def _load_mode(self, mode):
        """Show the fields of a protocol with its remembered settings.

        Args:
            mode (str): Protocol.
        """
        self.mode_var.set(mode)
        self._refresh_stimulus_shuffle_seed()
        self.auto_n_trials_per_block = True
        defaults = get_mode_defaults(mode)
        self.runtime_defaults = defaults["runtime"]
        # The fish stays the same, also if the last changes were not saved by a successful preview
        entered_metadata = {
            field: variable.get()
            for field, variable in self.field_vars.get("metadata", {}).items()
            if field in REMEMBERED_METADATA_FIELDS
        }
        self._create_fields(defaults)
        self._sync_forms_scrollregion()
        self.forms_canvas.yview_moveto(0)
        self._apply_remembered_settings()
        for field, value in entered_metadata.items():
            self.field_vars["metadata"][field].set(value)
        self.current_plan = None
        self._mark_outdated("Protocol changed. Preview will refresh automatically.")

    def _create_fields(self, defaults):
        """Replace all input fields by those of a protocol.

        Args:
            defaults (dict): Field group to default values.
        """
        for frame in self.section_frames.values():
            for child in frame.winfo_children():
                child.destroy()
        # In the order of the defaults, because the metadata CSV is written in this order
        self.field_vars = {
            group: {
                field: self._create_variable(group, field, value)
                for field, value in defaults[group].items()
                if not (group == "functional_params" and field in DERIVED_FUNCTIONAL_FIELDS)
            }
            for group in FIELD_GROUP_NAMES
        }
        for section, fields in sort_fields_into_sections(defaults).items():
            frame = self.section_frames[section]
            column_count = SECTION_COLUMNS[section]
            for column in range(column_count):
                frame.columnconfigure(2 * column + 1, weight=1)
            for index, (group, field) in enumerate(fields):
                row, column = divmod(index, column_count)
                self._place_field(frame, group, field, row, 2 * column)
                is_in_scrolled_area = section in (SECTION_MICROSCOPE, SECTION_MORE)
                self._bind_mousewheel(
                    frame.grid_slaves(row=row, column=2 * column + 1)[0],
                    self._on_forms_mousewheel if is_in_scrolled_area else self._on_non_scrollable_input_mousewheel,
                )

    def _create_variable(self, group, field, value):
        """Create the variable that holds one field.

        Args:
            group (str): Field group.
            field (str): Parameter name.
            value (object): Default value.

        Returns:
            tkinter.Variable: Variable that marks the preview as outdated when it changes.
        """
        if isinstance(value, bool):
            variable = tk.BooleanVar(value=value)
        else:
            variable = tk.StringVar(value="" if value is None else str(value))
        variable.trace_add("write", partial(self._on_field_change, group, field))
        return variable

    def _place_field(self, frame, group, field, row, column):
        """Create the label and the input of one field.

        Args:
            frame (ttk.Frame): Frame of the section.
            group (str): Field group.
            field (str): Parameter name.
            row (int): Grid row.
            column (int): Grid column of the label; the input is in the next one.
        """
        variable = self.field_vars[group][field]
        label = ttk.Label(frame, text=format_field_label(group, field))
        label.grid(row=row, column=column, sticky="w", padx=(0, FIELD_GAP_PX))
        self._install_label_tooltip(label, group, field)
        if field == "fish_orientation":
            # Locked while the marker is shown, also when a protocol change rebuilds the fields
            state = "disabled" if self._is_alignment_shown() else "readonly"
            widget = ttk.Combobox(frame, textvariable=variable, state=state, values=FISH_ORIENTATIONS, width=12)
            self.orientation_selector = widget
        elif isinstance(variable, tk.BooleanVar):
            widget = ttk.Checkbutton(frame, variable=variable)
        else:
            is_derived = group == "metadata" and field in DERIVED_METADATA_FIELDS
            widget = ttk.Entry(frame, textvariable=variable, state="readonly" if is_derived else "normal", width=12)
        widget.grid(row=row, column=column + 1, sticky="ew", padx=(0, FIELD_GAP_PX), pady=2)

    def _on_field_change(self, group, field, *_):
        """Plan again after the operator has changed a field. New timing also gets a new stimulus order.

        Args:
            group (str): Field group.
            field (str): Parameter name.
            *_ (str): What Tk reports about the variable, not used.
        """
        if self._is_setting_derived_value:
            return
        is_stimulus_field = group == "stimuli_params"
        if is_stimulus_field and field == AUTO_BLOCK_FIELD_NAME:
            self.auto_n_trials_per_block = False
        self._mark_outdated(randomize_stimulus_order=is_stimulus_field)

    def _install_label_tooltip(self, label, group_key, field_name):
        """Explain a field when the mouse rests on its label.

        Args:
            label (ttk.Label): Label of the field.
            group_key (str): Field group.
            field_name (str): Parameter name.
        """
        help_text = FIELD_HELP_TEXT[group_key][field_name]
        DelayedTooltip(label, help_text)

    def _sync_forms_scrollregion(self, _=None):
        """Ask for enough height for the whole content, and scroll over it if there is less.

        Args:
            _ (tkinter.Event): Not used.
        """
        self.forms_canvas.configure(
            scrollregion=self.forms_canvas.bbox("all"), height=self.forms_container.winfo_reqheight()
        )

    def _on_forms_canvas_resize(self, event):
        """Make the content as wide as the section.

        Args:
            event (tkinter.Event): New size.
        """
        self.forms_canvas.itemconfigure(self.forms_canvas_window, width=event.width)

    def _bind_forms_mousewheel(self, _):
        """Scroll with the wheel while the mouse is over the microscope section.

        Args:
            _ (tkinter.Event): Not used.
        """
        for event_name in MOUSEWHEEL_EVENTS:
            self.forms_canvas.bind_all(event_name, self._on_forms_mousewheel)

    def _unbind_forms_mousewheel(self, _):
        """Stop scrolling when the mouse leaves the microscope section.

        Args:
            _ (tkinter.Event): Not used.
        """
        for event_name in MOUSEWHEEL_EVENTS:
            self.forms_canvas.unbind_all(event_name)

    def _on_forms_mousewheel(self, event):
        """Scroll the microscope section, if it does not fit completely.

        Args:
            event (tkinter.Event): Wheel event.

        Returns:
            str: ``break``, so the wheel does not change an input as well.
        """
        scroll_units = compute_scroll_units(event)
        is_scrollable = self.forms_canvas.yview() != (0.0, 1.0)
        if scroll_units is not None and is_scrollable:
            self.forms_canvas.yview_scroll(scroll_units, "units")
        return "break"

    def _on_non_scrollable_input_mousewheel(self, _):
        """Ignore the wheel over an input, so it cannot change the value by accident.

        Args:
            _ (tkinter.Event): Not used.

        Returns:
            str: ``break``.
        """
        return "break"

    def _bind_mousewheel(self, widget, handler):
        """Handle the wheel over one input.

        Args:
            widget (ttk.Widget): Input.
            handler (Callable): Called with the event.
        """
        for event_name in MOUSEWHEEL_EVENTS:
            widget.bind(event_name, handler, add="+")

    def _on_stimuli_dir_change(self, *_):
        """Plan again with a new stimulus order when the stimulus folder changes.

        Args:
            *_ (str): What Tk reports about the variable, not used.
        """
        self._mark_outdated(randomize_stimulus_order=True)

    def _on_mock_output_root_change(self, *_):
        """Plan again when the folder for mock runs changes.

        Args:
            *_ (str): What Tk reports about the variable, not used.
        """
        self._mark_outdated()

    def _browse_stimuli_dir(self):
        """Ask for the stimulus folder."""
        selected = filedialog.askdirectory(title="Select the folder containing the stimulus CSV/MP4 files")
        if selected:
            self.stimuli_dir_var.set(selected)
            self._mark_outdated("Stimulus folder changed. Refreshing preview.")

    def _use_sample_stimuli(self):
        """Use the stimuli that come with the code."""
        self.stimuli_dir_var.set(str(SAMPLE_STIMULI_DIR))
        self._mark_outdated("Sample stimulus folder selected. Refreshing preview.")

    def _browse_mock_output_root(self):
        """Ask for the folder for mock runs."""
        selected = filedialog.askdirectory(title="Select the root folder for mock-run outputs")
        if selected:
            self.mock_output_root_var.set(selected)
            self._mark_outdated("Mock output root changed. Refreshing preview.")

    def _on_mock_mode_toggle(self):
        """Show or hide the folder for mock runs, and plan again."""
        self._update_mock_output_visibility()
        mode_label = "enabled" if self.mock_mode_var.get() else "disabled"
        self._mark_outdated(f"Mock run {mode_label}. Refreshing preview.")

    def _selected_fish_orientation(self):
        """Read the orientation from its field.

        Returns:
            str: ``bottom-left`` or ``top-right``.
        """
        return self.field_vars["metadata"]["fish_orientation"].get() or DEFAULT_ORIENTATION

    def _toggle_fish_alignment(self):
        """Show the marker for orienting the fish, or close it if it is shown."""
        if self.alignment_process is not None:
            self._close_fish_alignment()
            return
        if self._is_visual_test_running():
            messagebox.showwarning("Projector in use", "Stop the visual test first.")
            return
        runtime = self.current_plan.runtime if self.current_plan else self.runtime_defaults
        try:
            process = create_alignment_process(self._selected_fish_orientation(), runtime)
            process.start()
        except Exception as error:  # for example when Windows cannot start a process
            messagebox.showerror("Fish orientation failed", str(error))
            self.status_var.set(f"Fish orientation failed: {error}")
            return
        self.alignment_process = process
        self.alignment_stop_deadline = None
        self.orient_button.configure(text=CLOSE_MARKER_BUTTON_TEXT)
        self.orientation_selector.configure(state="disabled")  # the marker shows the orientation it started with
        self.status_var.set("Marker on the projector. Close it here or with any key on the projector.")
        self.root.after(ALIGNMENT_REFRESH_MS, self._follow_fish_alignment)

    def _close_fish_alignment(self):
        """Ask the marker to close. If it does not react, its process is ended."""
        if self.alignment_process is not None and self.alignment_stop_deadline is None:
            self.alignment_process.request_stop()
            self.alignment_stop_deadline = time.monotonic() + ALIGNMENT_STOP_TIMEOUT_SEC

    def _follow_fish_alignment(self):
        """Check the marker's process until it has ended, then report how it ended."""
        process = self.alignment_process
        has_ended = not process.is_running()  # checked first, so the last message is not missed
        error_text = (process.read_progress() or {}).get("error")
        if not has_ended:
            if self.alignment_stop_deadline is not None and time.monotonic() > self.alignment_stop_deadline:
                process.process.kill()
            self.root.after(ALIGNMENT_REFRESH_MS, self._follow_fish_alignment)
            return
        self.alignment_process = None
        self.orient_button.configure(text=ORIENT_BUTTON_TEXT)
        self.orientation_selector.configure(state="readonly")
        if error_text:
            messagebox.showerror("Fish orientation failed", error_text)
            self.status_var.set(f"Fish orientation failed: {error_text}")
            return
        self.status_var.set("Fish orientation marker closed.")

    def _is_alignment_shown(self):
        """Check whether the marker uses the projector.

        Returns:
            bool: True from the start until its process has ended.
        """
        return self.alignment_process is not None

    def _is_visual_test_running(self):
        """Check whether the visual test is using the projector.

        Returns:
            bool: True while its process runs.
        """
        is_running = self.visual_test_window is not None and self.visual_test_window.is_running()
        return is_running

    def _is_projector_free(self):
        """Check whether a visual test may start.

        Returns:
            bool: False during an experiment or while the orientation marker is shown.
        """
        is_free = not (self.is_experiment_running or self._is_alignment_shown())
        return is_free

    def _open_visual_test(self):
        """Open the window of the visual test, or bring it to the front."""
        if self.visual_test_window is not None:
            self.visual_test_window.window.lift()
            return
        self.visual_test_window = VisualTestWindow(
            self.root,
            get_orientation=self._selected_fish_orientation,
            is_projector_free=self._is_projector_free,
            on_close=self._forget_visual_test,
        )

    def _forget_visual_test(self):
        """Allow opening a new test window after the last one has closed."""
        self.visual_test_window = None

    def _apply_remembered_settings(self):
        """Fill the fields with the settings of the last experiment."""
        metadata = get_dict(self.remembered_settings, "metadata")
        remembered_metadata = {field: metadata[field] for field in REMEMBERED_METADATA_FIELDS if field in metadata}
        self._fill_fields("metadata", remembered_metadata)
        stimuli_dir = self.remembered_settings.get("stimuli_dir")
        if isinstance(stimuli_dir, str) and stimuli_dir:
            self.stimuli_dir_var.set(stimuli_dir)
        mode = self.mode_var.get()
        stimuli_params_by_mode = get_dict(self.remembered_settings, STIMULI_PARAMS_BY_MODE_KEY)
        self._fill_fields("stimuli_params", get_dict(stimuli_params_by_mode, mode))
        functional_params_by_mode = get_dict(self.remembered_settings, FUNCTIONAL_PARAMS_BY_MODE_KEY)
        self._fill_fields("functional_params", get_dict(functional_params_by_mode, mode))

    def _fill_fields(self, group, values):
        """Fill fields of one group. Values without a field and values that are computed are left out.

        Args:
            group (str): Field group.
            values (dict): Parameter name to value.
        """
        variables = self.field_vars[group]
        for field, value in values.items():
            if field in variables and field not in NEVER_REMEMBERED_FIELDS:
                variables[field].set("" if value is None else str(value))

    def _update_mock_output_visibility(self):
        """Show the folder for mock runs only for a mock run."""
        for widget in (self.mock_output_label, self.mock_output_row):
            if self.mock_mode_var.get():
                widget.grid()
            else:
                widget.grid_remove()

    def _refresh_stimulus_shuffle_seed(self):
        """Draw a new stimulus order for the next plan."""
        self.stimulus_shuffle_seed = random.randrange(STIMULUS_SHUFFLE_SEED_LIMIT)

    def _mark_outdated(self, status=None, randomize_stimulus_order=False):
        """Block the run until there is a plan for the new settings.

        Args:
            status (str): Text for the status line, or None to keep it.
            randomize_stimulus_order (bool): Whether the next plan gets a new stimulus order.
        """
        if randomize_stimulus_order:
            self._refresh_stimulus_shuffle_seed()
        self.preview_is_current = False
        self._set_run_block_reason(PREVIEW_PENDING_RUN_BLOCK_REASON)
        self._show_volumes(None)
        if status:
            self.status_var.set(status)
        self._schedule_auto_preview()

    def _show_volumes(self, plan):
        """Show how many volumes to enter in ScanImage.

        Args:
            plan (DotsRunPlan): Current plan, or None while it is outdated, so no old number is shown.
        """
        for variable in (
            self.volumes_parts_var,
            self.volumes_total_var,
            self.volumes_explanation_var,
            self.volumes_warning_var,
            self.volumes_footer_var,
        ):
            variable.set("")
        if plan is None:
            return
        block_volumes = compute_block_volumes(plan)
        if block_volumes is None:
            self.volumes_title_var.set("Volumes to enter in ScanImage")
            self.volumes_total_var.set(format_block_volume_count(plan))
            self.volumes_footer_var.set(f"ScanImage: {format_block_volume_count(plan)}")
            return
        self.volumes_title_var.set("Volumes per block to enter in ScanImage")
        self.volumes_parts_var.set(f"{block_volumes.computed} computed + {block_volumes.buffer} buffer =")
        self.volumes_total_var.set(str(block_volumes.total))
        self.volumes_explanation_var.set(explain_block_volumes(plan))
        self.volumes_warning_var.set(warn_short_gap(block_volumes))
        self.volumes_footer_var.set(
            f"Volumes per block: {block_volumes.computed} + {block_volumes.buffer} = {block_volumes.total}"
        )

    def _set_run_block_reason(self, reason):
        """Allow or block **Run**.

        Args:
            reason (str): Why the experiment cannot run, or None if it can.
        """
        self.run_block_reason = reason
        can_run = self.preview_is_current and self.current_plan is not None and reason is None
        self.run_button.configure(state="normal" if can_run else "disabled")

    def _schedule_auto_preview(self):
        """Plan again shortly after the last change, not after every typed character."""
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
        self._preview_after_id = self.root.after(AUTO_PREVIEW_DEBOUNCE_MS, self._auto_preview)

    def _auto_preview(self):
        """Plan again, unless there is no stimulus folder yet."""
        self._preview_after_id = None
        if self.stimuli_dir_var.get().strip():
            self.preview_plan()

    def _collect_group_values(self, group):
        """Read the fields of one group.

        Args:
            group (str): Field group.

        Returns:
            dict: Parameter name to value, without the metadata that is computed.

        Raises:
            ValueError: If a number is expected and the text is none.
        """
        defaults = get_mode_defaults(self.mode_var.get())[group]
        values = {
            field: coerce_value(variable.get(), defaults[field])
            for field, variable in self.field_vars[group].items()
            if not (group == "metadata" and field in DERIVED_METADATA_FIELDS)
        }
        return values

    def _set_derived_value(self, group, field, text):
        """Show a computed value in its field, without this counting as a change by the operator.

        Args:
            group (str): Field group.
            field (str): Parameter name.
            text (str): Value to show.
        """
        self._is_setting_derived_value = True
        try:
            self.field_vars[group][field].set(text)
        finally:
            self._is_setting_derived_value = False

    def _build_current_plan(self):
        """Build the plan from the fields, and show the values that follow from it.

        Raises:
            ValueError: If a setting or a stimulus cannot be used.
        """
        mode = self.mode_var.get()
        stimuli_dir = self.stimuli_dir_var.get()
        if not stimuli_dir:
            raise ValueError("Select a stimulus folder before previewing.")
        metadata = self._collect_group_values("metadata")
        functional_params = self._collect_group_values("functional_params")
        stimuli_catalog = load_stimuli_catalog(stimuli_dir, mode)
        has_blocks = mode != MODE_LOOP_STIMULI
        if has_blocks and self.auto_n_trials_per_block:
            n_trials = derive_standard_trials_per_block(stimuli_catalog)
            self._set_derived_value("stimuli_params", AUTO_BLOCK_FIELD_NAME, str(n_trials))
        runtime = {
            **self.runtime_defaults,
            "mock_mode": bool(self.mock_mode_var.get()),
            "mock_output_root": self.mock_output_root_var.get() or str(MOCK_OUTPUT_ROOT),
            "stimulus_shuffle_seed": self.stimulus_shuffle_seed,
        }
        stimuli_params = self._collect_group_values("stimuli_params")
        prepared = prepare_run_config(mode, metadata, functional_params, stimuli_params, runtime, stimuli_dir)
        self.current_plan = build_run_plan(mode, *prepared, stimuli_catalog)

        age_days = self.current_plan.metadata["fish_age_dpf"]
        self._set_derived_value("metadata", "fish_age_dpf", "" if age_days is None else str(age_days))
        if has_blocks:
            rest_sec = self.current_plan.stimuli_params[AUTO_REST_FIELD_NAME]
            self._set_derived_value("stimuli_params", AUTO_REST_FIELD_NAME, f"{rest_sec:.6g}")

    def preview_plan(self):
        """Plan with the current settings and show the result, or why it is not possible."""
        try:
            self._build_current_plan()
        except Exception as error:  # any wrong setting or stimulus file blocks the run
            self.status_var.set(f"Preview failed: {error}")
            self.preview_is_current = False
            self._set_run_block_reason(f"Preview must succeed before running: {error}")
            return

        run_block_reason = explain_why_not_runnable(self.current_plan)
        self.summary_var.set(build_compact_preview_summary(self.current_plan))
        self._show_volumes(self.current_plan)
        if run_block_reason:
            self.status_var.set(f"Preview is current, but run is blocked: {run_block_reason}")
        else:
            self.status_var.set("Preview is current. Run will use this exact schedule.")
        self.preview_is_current = True
        self._set_run_block_reason(run_block_reason)
        self._remember_current_settings()
        self.review_timeline.show_plan(self.current_plan)

    def _remember_current_settings(self):
        """Keep the settings of the current plan for the next start."""
        settings = build_remembered_gui_settings(
            self.current_plan.metadata,
            self.current_plan.runtime["stimuli_dir"],
            self.current_plan.mode,
            self.current_plan.stimuli_params,
            self.remembered_settings,
            self.current_plan.functional_params,
        )
        try:
            save_gui_settings(settings)
            self.remembered_settings = settings
        except OSError as error:
            self.status_var.set(f"Preview is current, but GUI settings were not saved: {error}")

    def run_plan(self):
        """Check that the experiment can start, let the operator confirm the checklist, and start it."""
        print("[dots_gui] Run button handler entered", flush=True)
        if self.run_block_reason:
            title = "Run blocked" if self.preview_is_current else "Preview pending"
            messagebox.showwarning(title, self.run_block_reason)
            return
        if not self.current_plan:
            messagebox.showwarning("Preview pending", PREVIEW_PENDING_RUN_BLOCK_REASON)
            return
        if self._is_visual_test_running():
            messagebox.showwarning("Projector in use", "Stop the visual test first.")
            return
        if self._is_alignment_shown():
            messagebox.showwarning("Projector in use", "Close the orientation marker first.")
            return
        checklist = PreRunChecklistDialog(self.root, build_pre_run_checklist_items(self.current_plan))
        if not checklist.accepted:
            print("[dots_gui] Pre-run checklist cancelled", flush=True)
            return
        print("[dots_gui] Pre-run checklist accepted", flush=True)
        self._start_experiment()

    def _start_experiment(self):
        """Start the stimulus process and replace the main window by the window of the running experiment."""
        try:
            worker = run_worker if self.has_timeline else run_worker_without_progress
            run_process = RunProcess(self.current_plan, dots_runner.prepare_run(self.current_plan), worker)
            run_process.start()
        except Exception as error:
            print(f"[dots_gui] The experiment could not be started: {error}", flush=True)
            messagebox.showerror("Run failed", str(error))
            self.status_var.set(f"Run failed: {error}")
            return
        print(f"[dots_gui] Experiment started: {run_process.record.stem}", flush=True)
        self.is_experiment_running = True
        if self.visual_test_window is not None:
            self.visual_test_window.close()
        self.root.withdraw()
        RunWindow(self.root, run_process, self.current_plan, self._on_run_finished, self.has_timeline)

    def _on_run_finished(self, record):
        """Copy the files of a run that has ended, then ask for what is only known now.

        Args:
            record (run_files.RunRecord): Ended run.
        """
        print(f"[dots_gui] Experiment ended: {record.stem} ({record.status})", flush=True)
        self.is_experiment_running = False
        if record.status == run_files.STATUS_NOT_STARTED:
            self.root.deiconify()
            messagebox.showerror("Run failed", record.error)
            self.status_var.set(f"Run failed: {record.error}")
            return
        PostRunDialog(
            self.root,
            record,
            comments=self.current_plan.metadata.get("general_comments"),
            anatomy_params={**DEFAULT_ANATOMY_PARAMS, **self.remembered_settings.get(ANATOMY_KEY, {})},
            copy_error=run_files.try_to_publish(record),
            on_saved=self._remember_anatomy,
        )
        self.root.destroy()

    def _remember_anatomy(self, anatomy_values):
        """Keep the anatomy values for the next run.

        Args:
            anatomy_values (dict): Values that were saved with a run.
        """
        self.remembered_settings = {**self.remembered_settings, ANATOMY_KEY: anatomy_values}
        try:
            save_gui_settings(self.remembered_settings)
        except OSError as error:  # only a convenience; the values are saved with the run
            print(f"Warning: the anatomy values could not be remembered: {error}")


def offer_to_copy_left_runs(local_root=run_files.LOCAL_RUNS_DIR):
    """Offer to copy runs that are still only on this PC, for example after a crash.

    Args:
        local_root (Path): Folder with all local runs.
    """
    left_runs = []
    for record in run_files.find_unpublished_runs(local_root):
        is_ended = not run_files.may_be_running(record, dt.datetime.now()) or messagebox.askyesno(
            "Is this experiment still running?",
            f"{record.stem}\n\nThis run never reported its end. It was planned to last until at most "
            f"{record.latest_end.replace('T', ' ')}.\n\nHas it ended?",
        )
        if is_ended:
            left_runs.append(record)
    if not left_runs:
        return
    run_names = "\n".join(record.stem for record in left_runs)
    question = f"These runs are not, or not fully, on the NAS:\n\n{run_names}\n\nCopy them now?"
    if not messagebox.askyesno("Runs to copy", question):
        return
    for record in left_runs:
        try:
            run_files.recover_run(record)
        except OSError as error:
            message = f"{record.stem}\n\n{error}\n\nThe files stay in {record.local_dir}"
            messagebox.showwarning("Run not copied", message)


def parse_args(argv=None):
    """Read the command line, which is the same for all launchers.

    Args:
        argv (list[str]): Arguments, or None for those of this program.

    Returns:
        argparse.Namespace: ``no_timeline``.
    """
    parser = argparse.ArgumentParser(description="Plan and run a dots experiment.")
    parser.add_argument(
        "--no-timeline", action="store_true", help="run the experiment without showing live where it is"
    )
    args = parser.parse_args(argv)
    return args


def launch_dots_gui(initial_mode):
    """Open the main window and wait until it is closed.

    Args:
        initial_mode (str): Protocol to start with.
    """
    args = parse_args()
    root = tk.Tk()
    app = DotsGuiApp(root, initial_mode=initial_mode, has_timeline=not args.no_timeline)
    del app
    root.after_idle(offer_to_copy_left_runs)
    root.mainloop()


if __name__ == "__main__":
    launch_dots_gui(initial_mode=DEFAULT_INITIAL_MODE)
