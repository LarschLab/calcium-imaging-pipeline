from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from dots_protocol import (
    MODE_CHOICES,
    MODE_CONTINUOUS_SESSION,
    MODE_LABELS,
    MODE_LOOP_BLOCKS,
    MODE_LOOP_STIMULI,
    DotsRunPlan,
    MOCK_OUTPUT_ROOT,
    SAMPLE_STIMULI_DIR,
    SHORTEST_TESTED_GAP_SEC,
    StimulusSpec,
    VOLUME_BUFFER_SPARE_SEC,
    build_run_plan,
    compute_block_volumes,
    format_duration,
    get_mode_defaults,
    load_stimuli_catalog,
    prepare_run_config,
    summarize_plan,
)
import dots_runner
import run_files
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
from dots_dialogs import DEFAULT_ANATOMY_PARAMS, PostRunDialog, PreRunChecklistDialog
from gui_theme import DARK_CONSOLE_THEME, apply_dark_theme
from gui_tooltip import DelayedTooltip
from line_fish_alignment import show_fish_alignment
from review_timeline import ReviewTimeline
from run_process import RunProcess, run_worker, run_worker_without_progress
from run_window import RunWindow
from visual_test_window import VisualTestWindow


AUTO_PREVIEW_DEBOUNCE_MS = 400
DEFAULT_WINDOW_GEOMETRY = "1400x900"
MIN_WINDOW_WIDTH = 1100
OUTER_PADDING_PX = 12
SECTION_PADDING_PX = 8
FIELD_GAP_PX = 8
WINDOW_SAFETY_MARGIN_PX = 80
PREVIEW_PENDING_RUN_BLOCK_REASON = "Wait for auto-preview to refresh current settings before running."
DEFAULT_INITIAL_MODE = MODE_LOOP_BLOCKS
GUI_SETTINGS_PATH = Path.home() / ".calcium_imaging_pipeline" / "dots_gui_settings.json"
GUI_SETTINGS_STIMULI_PARAMS_BY_MODE_KEY = "stimuli_params_by_mode"
GUI_SETTINGS_FUNCTIONAL_PARAMS_BY_MODE_KEY = "functional_params_by_mode"
GUI_SETTINGS_ANATOMY_KEY = "anatomy_params"
AUTO_BLOCK_FIELD_NAME = "n_trials_per_block"
AUTO_REST_FIELD_NAME = "pre_stim_resting_sec"
REMEMBERED_STIMULI_PARAM_EXCLUDED_FIELDS = {AUTO_BLOCK_FIELD_NAME, AUTO_REST_FIELD_NAME}
REMEMBERED_FUNCTIONAL_PARAM_EXCLUDED_FIELDS = DERIVED_FUNCTIONAL_FIELDS
REMEMBERED_METADATA_FIELDS = (
    "experiment_name",
    "experimenter",
    "fish_ID",
    "session",
    "fish_birth",
    "fish_orientation",
    "genotype",
)


def count_unique_presented_stimuli(stimuli_catalog: list[StimulusSpec]) -> int:
    return len({stimulus.runtime_key for stimulus in stimuli_catalog})


def derive_standard_trials_per_block(stimuli_catalog: list[StimulusSpec]) -> int:
    return count_unique_presented_stimuli(stimuli_catalog) * 2


def format_field_label(group_key: str, field_name: str) -> str:
    return FIELD_DISPLAY_LABELS.get(group_key, {}).get(field_name, field_name.replace("_", " "))


def format_block_volume_count(plan):
    """Describe how many volumes to enter in ScanImage.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        str: For example ``1824 (computed) + 10 (buffer) = 1834 volumes``.
    """
    block_volumes = compute_block_volumes(plan)
    if block_volumes is not None:
        return f"{block_volumes.computed} (computed) + {block_volumes.buffer} (buffer) = {block_volumes.total} volumes"
    if not plan.planned_blocks:
        return "none"
    return f"{plan.planned_blocks[0].acquisition_frame_count} volumes"


def explain_block_volumes(plan):
    """Explain where the volume count comes from and how much time is left before the next block.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        str: Text for the main window, empty for Loop Stimuli.
    """
    block_volumes = compute_block_volumes(plan)
    if block_volumes is None:
        return ""
    block_sec = max(block.duration_sec for block in plan.planned_blocks)
    volume_rate_hz = float(plan.functional_params["framerate"])
    explanation = (
        f"Computed: {block_sec:.1f} s block x {volume_rate_hz:.3g} volumes/s.\n"
        f"Buffer: {block_volumes.lag_sec:.0f} s projector lag + {VOLUME_BUFFER_SPARE_SEC:.0f} s spare.\n"
        f"Recording ends {block_volumes.gap_sec:.0f} s before the next block."
    )
    return explanation


def warn_short_gap(block_volumes):
    """Warn if ScanImage has less time between two blocks than was ever tested.

    Args:
        block_volumes (BlockVolumes): Volumes of the plan.

    Returns:
        str: Warning, or empty if there is enough time.
    """
    if block_volumes.gap_sec >= SHORTEST_TESTED_GAP_SEC:
        return ""
    warning = (
        f"Less than {SHORTEST_TESTED_GAP_SEC:.0f} s between recordings is untested.\n"
        "ScanImage may miss the next block. Make the inter-block pause longer."
    )
    return warning


def build_pre_run_checklist_items(plan):
    """List what the operator confirms before the experiment starts.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        list[str]: One text per item.
    """
    orientation = plan.metadata.get("fish_orientation", "bottom-left")
    checklist_items = [
        f"Fish is oriented to the {orientation} alignment marker.",
        f"In ScanImage, enter {format_block_volume_count(plan)}.",
        "External trigger is armed.",
        "Acquisition is started with Loop, not Grab.",
        "Light-path levers are set.",
        "Fish, stimulus folder and schedule are correct.",
    ]
    return checklist_items


def load_gui_settings(settings_path: Path = GUI_SETTINGS_PATH) -> dict[str, Any]:
    try:
        with settings_path.open("r", encoding="utf-8") as settings_file:
            settings = json.load(settings_file)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return settings if isinstance(settings, dict) else {}


def save_gui_settings(settings: dict[str, Any], settings_path: Path = GUI_SETTINGS_PATH) -> None:
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    with settings_path.open("w", encoding="utf-8") as settings_file:
        json.dump(settings, settings_file, indent=2, sort_keys=True)


def build_remembered_gui_settings(
    metadata: dict[str, Any],
    stimuli_dir: str,
    mode: str | None = None,
    stimuli_params: dict[str, Any] | None = None,
    existing_settings: dict[str, Any] | None = None,
    functional_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = dict(existing_settings) if isinstance(existing_settings, dict) else {}
    remembered_metadata = {
        field_name: metadata[field_name]
        for field_name in REMEMBERED_METADATA_FIELDS
        if field_name in metadata
    }
    settings["metadata"] = remembered_metadata
    settings["stimuli_dir"] = stimuli_dir
    if mode is not None and stimuli_params is not None:
        remembered_by_mode = settings.get(GUI_SETTINGS_STIMULI_PARAMS_BY_MODE_KEY, {})
        if not isinstance(remembered_by_mode, dict):
            remembered_by_mode = {}
        else:
            remembered_by_mode = dict(remembered_by_mode)
        remembered_by_mode[mode] = {
            field_name: field_value
            for field_name, field_value in stimuli_params.items()
            if field_name not in REMEMBERED_STIMULI_PARAM_EXCLUDED_FIELDS
        }
        settings[GUI_SETTINGS_STIMULI_PARAMS_BY_MODE_KEY] = remembered_by_mode
    if mode is not None and functional_params is not None:
        remembered_functional_by_mode = settings.get(GUI_SETTINGS_FUNCTIONAL_PARAMS_BY_MODE_KEY, {})
        if not isinstance(remembered_functional_by_mode, dict):
            remembered_functional_by_mode = {}
        else:
            remembered_functional_by_mode = dict(remembered_functional_by_mode)
        remembered_functional_by_mode[mode] = {
            field_name: field_value
            for field_name, field_value in functional_params.items()
            if field_name not in REMEMBERED_FUNCTIONAL_PARAM_EXCLUDED_FIELDS
        }
        settings[GUI_SETTINGS_FUNCTIONAL_PARAMS_BY_MODE_KEY] = remembered_functional_by_mode
    return settings


def build_base_preview_summary(plan: DotsRunPlan) -> str:
    first_trials = ", ".join(trial.stimulus_name for trial in plan.trials[:6]) or "none"
    framerate = float(plan.functional_params.get("framerate", 0))
    n_volumes = plan.functional_params.get("n_volumes", plan.planned_total_acquisition_frames)
    return (
        f"Mode: {MODE_LABELS[plan.mode]}\n"
        f"Stimuli: {len(plan.stimuli_catalog)} files\n"
        f"Trials: {plan.total_trials}\n"
        f"Total duration: {format_duration(plan.total_duration_sec)} ({plan.total_duration_sec:.2f} sec)\n"
        f"Derived framerate: {framerate:.6g} Hz\n"
        f"Derived n_volumes: {n_volumes}\n"
        f"Mock run: {'yes' if plan.runtime.get('mock_mode') else 'no'}\n"
        f"First trials: {first_trials}"
    )


def build_compact_preview_summary(plan: DotsRunPlan) -> str:
    n_volumes = plan.functional_params.get("n_volumes", plan.planned_total_acquisition_frames)
    block_count = plan.planned_block_count
    parts = [
        MODE_LABELS[plan.mode],
        f"{len(plan.stimuli_catalog)} stimuli",
        f"{plan.total_trials} trials",
        f"{format_duration(plan.total_duration_sec)} total",
    ]
    if plan.mode == MODE_LOOP_STIMULI:  # for block protocols the number per block is shown separately
        parts.append(f"{n_volumes} volumes")
    if block_count:
        parts.append(f"{block_count} blocks")
    parts.append(f"Mock: {'yes' if plan.runtime.get('mock_mode') else 'no'}")
    return " | ".join(parts)


def enrich_preview_summary_with_block_planning(plan: DotsRunPlan, base_summary: str) -> tuple[str, str | None]:
    if plan.mode not in {MODE_LOOP_BLOCKS, MODE_CONTINUOUS_SESSION}:
        return base_summary, None
    summary = summarize_plan(plan)
    block_frame_counts = plan.planned_block_frame_counts
    run_block_reason = None
    if len(set(block_frame_counts)) > 1:
        run_block_reason = (
            "Planned acquisition blocks have unequal volume counts; adjust stimuli/block or stimuli so "
            "baseline and stimulus blocks match."
        )
    elif compute_block_volumes(plan).gap_sec <= 0:
        run_block_reason = (
            "ScanImage would still be recording when the next block starts. Make the inter-block pause longer."
        )
    inter_block_pause_sec = float(plan.stimuli_params.get("inter_block_pause_sec", 0))
    inter_block_pause_count = sum(1 for segment in plan.timeline if segment.kind == "interblock_pause")
    inter_block_pause_total_sec = inter_block_pause_count * inter_block_pause_sec
    if inter_block_pause_count > 0:
        inter_block_pause_line = (
            f"Inter-block pause contribution: "
            f"{inter_block_pause_count} x {inter_block_pause_sec:.2f} sec "
            f"({inter_block_pause_total_sec:.2f} sec total)"
        )
    elif inter_block_pause_sec > 0:
        inter_block_pause_line = (
            "Inter-block pause: not applied (single block; reduce n_trials_per_block to create multiple blocks)"
        )
    else:
        inter_block_pause_line = "Inter-block pause: none configured"
    block_lines = ", ".join(
        f"B{block.block_num} {block.block_kind.replace('_', ' ')}: "
        f"{format_duration(block.duration_sec)} ({block.duration_sec:.2f} sec, {block.acquisition_frame_count} frames)"
        for block in plan.planned_blocks
    )
    summary_text = (
        f"{base_summary}\n"
        f"Planned blocks: {summary['planned_block_count']}\n"
        f"Block acquisition durations and frames: {block_lines}\n"
        f"{inter_block_pause_line}\n"
        f"Total planned acquisition frames: {summary['planned_total_acquisition_frames']}"
    )
    return summary_text, run_block_reason


class DotsGuiApp:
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
        self.summary_var = tk.StringVar(value="Load a stimulus folder and review parameters. Preview refreshes automatically.")
        self.status_var = tk.StringVar(value="Waiting for input.")
        self.volumes_title_var = tk.StringVar()
        self.volumes_parts_var = tk.StringVar()
        self.volumes_total_var = tk.StringVar()
        self.volumes_warning_var = tk.StringVar()
        self.volumes_footer_var = tk.StringVar()
        self.volumes_explanation_var = tk.StringVar()

        self.field_vars: dict[str, dict[str, Any]] = {}
        self.runtime_defaults: dict[str, Any] = {}
        self.current_plan: DotsRunPlan | None = None
        self._preview_after_id: str | None = None
        self.preview_is_current = False
        self.run_block_reason = PREVIEW_PENDING_RUN_BLOCK_REASON
        self.dirty = True
        self.remembered_settings = load_gui_settings()
        self.stimulus_shuffle_seed = self._new_stimulus_shuffle_seed()
        self.auto_n_trials_per_block = True
        self._updating_dynamic_n_trials_per_block = False
        self.visual_test_window = None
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
        self.stimuli_dir_var.trace_add("write", lambda *_: self._mark_dirty(randomize_stimulus_order=True))
        self.mock_output_root_var.trace_add("write", lambda *_: self._mark_dirty())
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
            self._bind_non_scrollable_input_mousewheel(widget)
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
        orient_button = ttk.Button(
            orientation_section, text="Orient fish", command=self._show_fish_alignment_from_current_inputs
        )
        orient_button.grid(row=0, column=1, padx=(FIELD_GAP_PX, 0))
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
        self.forms_canvas.bind("<Enter>", lambda _: self._bind_forms_mousewheel())
        self.forms_canvas.bind("<Leave>", lambda _: self._unbind_forms_mousewheel())

        content = ttk.Frame(self.forms_canvas)
        content.columnconfigure(0, weight=3)
        content.columnconfigure(1, weight=2)
        content.bind("<Configure>", lambda _: self._sync_forms_scrollregion())
        self.forms_canvas_window = self.forms_canvas.create_window((0, 0), window=content, anchor="nw")
        self.forms_container = content

        self.section_frames[SECTION_MICROSCOPE] = ttk.Frame(content)
        self.section_frames[SECTION_MICROSCOPE].grid(row=0, column=0, sticky="new")
        self._build_volume_panel(content).grid(row=0, column=1, sticky="new", padx=(2 * OUTER_PADDING_PX, 0))
        self.more_settings_button = ttk.Button(content, command=self._toggle_more_settings)
        self.more_settings_button.grid(row=1, column=0, sticky="w", pady=FIELD_GAP_PX)
        self.section_frames[SECTION_MORE] = ttk.Frame(content)
        self.section_frames[SECTION_MORE].grid(row=2, column=0, columnspan=2, sticky="ew")
        self._toggle_more_settings()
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

    def _toggle_more_settings(self):
        """Show or hide the settings that rarely change."""
        more_frame = self.section_frames[SECTION_MORE]
        if more_frame.winfo_manager():
            more_frame.grid_remove()
            self.more_settings_button.configure(text="Show more settings")
        else:
            more_frame.grid()
            self.more_settings_button.configure(text="Hide more settings")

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

    def _configure_window_geometry(self) -> None:
        default_width, default_height = (int(value) for value in DEFAULT_WINDOW_GEOMETRY.split("x", 1))
        available_width = max(self.root.winfo_screenwidth() - WINDOW_SAFETY_MARGIN_PX, 640)
        available_height = max(self.root.winfo_screenheight() - WINDOW_SAFETY_MARGIN_PX, 480)
        startup_width = min(default_width, available_width)
        startup_height = min(default_height, available_height)
        min_width = min(MIN_WINDOW_WIDTH, available_width)
        min_height = 1
        self.root.geometry(f"{startup_width}x{startup_height}")
        self.root.minsize(min_width, min_height)

    def _load_mode(self, mode: str) -> None:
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
        self._mark_dirty("Protocol changed. Preview will refresh automatically.")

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
                if section in (SECTION_MICROSCOPE, SECTION_MORE):
                    bind_mousewheel = self._bind_form_input_mousewheel
                else:
                    bind_mousewheel = self._bind_non_scrollable_input_mousewheel
                bind_mousewheel(frame.grid_slaves(row=row, column=2 * column + 1)[0])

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
        variable.trace_add("write", lambda *_: self._on_field_change(group, field))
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
            widget = ttk.Combobox(frame, textvariable=variable, state="readonly", values=FISH_ORIENTATIONS, width=12)
        elif isinstance(variable, tk.BooleanVar):
            widget = ttk.Checkbutton(frame, variable=variable)
        else:
            is_derived = group == "metadata" and field in DERIVED_METADATA_FIELDS
            widget = ttk.Entry(frame, textvariable=variable, state="readonly" if is_derived else "normal", width=12)
        widget.grid(row=row, column=column + 1, sticky="ew", padx=(0, FIELD_GAP_PX), pady=2)

    def _on_field_change(self, group_key: str, field_name: str) -> None:
        if self._updating_dynamic_n_trials_per_block:
            return
        randomize_stimulus_order = group_key == "stimuli_params"
        if group_key == "stimuli_params" and field_name == AUTO_BLOCK_FIELD_NAME:
            self.auto_n_trials_per_block = False
        self._mark_dirty(randomize_stimulus_order=randomize_stimulus_order)

    def _install_label_tooltip(self, label, group_key, field_name):
        """Explain a field when the mouse rests on its label.

        Args:
            label (ttk.Label): Label of the field.
            group_key (str): Field group.
            field_name (str): Parameter name.
        """
        help_text = FIELD_HELP_TEXT[group_key][field_name]
        DelayedTooltip(label, help_text)

    def _sync_forms_scrollregion(self):
        """Ask for enough height for the whole content, and scroll over it if there is less."""
        self.forms_canvas.configure(
            scrollregion=self.forms_canvas.bbox("all"), height=self.forms_container.winfo_reqheight()
        )

    def _on_forms_canvas_resize(self, event):
        """Make the content as wide as the section.

        Args:
            event (tkinter.Event): New size.
        """
        self.forms_canvas.itemconfigure(self.forms_canvas_window, width=event.width)

    def _bind_forms_mousewheel(self) -> None:
        self.forms_canvas.bind_all("<MouseWheel>", self._on_forms_mousewheel)
        self.forms_canvas.bind_all("<Button-4>", self._on_forms_mousewheel)
        self.forms_canvas.bind_all("<Button-5>", self._on_forms_mousewheel)

    def _unbind_forms_mousewheel(self) -> None:
        self.forms_canvas.unbind_all("<MouseWheel>")
        self.forms_canvas.unbind_all("<Button-4>")
        self.forms_canvas.unbind_all("<Button-5>")

    def _mousewheel_scroll_units(self, event: Any) -> int | None:
        if getattr(event, "num", None) == 4:
            return -1
        elif getattr(event, "num", None) == 5:
            return 1
        else:
            event_delta = int(getattr(event, "delta", 0))
            if event_delta == 0:
                return None
            if abs(event_delta) >= 120:
                return int(-event_delta / 120)
            return -1 if event_delta > 0 else 1

    def _on_forms_mousewheel(self, event: Any) -> str:
        delta = self._mousewheel_scroll_units(event)
        is_scrollable = self.forms_canvas.yview() != (0.0, 1.0)
        if delta is not None and is_scrollable:
            self.forms_canvas.yview_scroll(delta, "units")
        return "break"

    def _on_form_input_mousewheel(self, event: Any) -> str:
        return self._on_forms_mousewheel(event)

    def _on_non_scrollable_input_mousewheel(self, _: Any) -> str:
        return "break"

    def _bind_form_input_mousewheel(self, widget: ttk.Widget) -> None:
        widget.bind("<MouseWheel>", self._on_form_input_mousewheel, add="+")
        widget.bind("<Button-4>", self._on_form_input_mousewheel, add="+")
        widget.bind("<Button-5>", self._on_form_input_mousewheel, add="+")

    def _bind_non_scrollable_input_mousewheel(self, widget: ttk.Widget) -> None:
        widget.bind("<MouseWheel>", self._on_non_scrollable_input_mousewheel, add="+")
        widget.bind("<Button-4>", self._on_non_scrollable_input_mousewheel, add="+")
        widget.bind("<Button-5>", self._on_non_scrollable_input_mousewheel, add="+")

    def _browse_stimuli_dir(self) -> None:
        selected = filedialog.askdirectory(title="Select the folder containing the stimulus CSV/MP4 files")
        if selected:
            self.stimuli_dir_var.set(selected)
            self._mark_dirty("Stimulus folder changed. Refreshing preview.")

    def _use_sample_stimuli(self) -> None:
        self.stimuli_dir_var.set(str(SAMPLE_STIMULI_DIR))
        self._mark_dirty("Sample stimulus folder selected. Refreshing preview.")

    def _browse_mock_output_root(self) -> None:
        selected = filedialog.askdirectory(title="Select the root folder for mock-run outputs")
        if selected:
            self.mock_output_root_var.set(selected)
            self._mark_dirty("Mock output root changed. Refreshing preview.")

    def _on_mock_mode_toggle(self) -> None:
        self._update_mock_output_visibility()
        mode_label = "enabled" if self.mock_mode_var.get() else "disabled"
        self._mark_dirty(f"Mock run {mode_label}. Refreshing preview.")

    def _selected_fish_orientation(self) -> str:
        orientation_var = self.field_vars.get("metadata", {}).get("fish_orientation")
        if orientation_var is None:
            return "bottom-left"
        return str(orientation_var.get() or "bottom-left")

    def _show_fish_alignment_from_current_inputs(self) -> None:
        if self._is_visual_test_running():
            messagebox.showwarning("Projector in use", "Stop the visual test first.")
            return
        runtime = self.current_plan.runtime if self.current_plan else self.runtime_defaults
        try:
            show_fish_alignment(self._selected_fish_orientation(), runtime)
        except Exception as exc:
            messagebox.showerror("Fish orientation failed", str(exc))
            self.status_var.set(f"Fish orientation failed: {exc}")
            return
        self.status_var.set("Fish orientation display closed.")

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
            bool: False during an experiment.
        """
        return not self.is_experiment_running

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

    def _apply_remembered_settings(self) -> None:
        metadata_settings = self.remembered_settings.get("metadata", {})
        if isinstance(metadata_settings, dict):
            metadata_vars = self.field_vars.get("metadata", {})
            for field_name in REMEMBERED_METADATA_FIELDS:
                if field_name in metadata_settings and field_name in metadata_vars:
                    remembered_value = metadata_settings[field_name]
                    metadata_vars[field_name].set("" if remembered_value is None else str(remembered_value))
        stimuli_dir = self.remembered_settings.get("stimuli_dir")
        if isinstance(stimuli_dir, str) and stimuli_dir:
            self.stimuli_dir_var.set(stimuli_dir)
        stimuli_params_by_mode = self.remembered_settings.get(GUI_SETTINGS_STIMULI_PARAMS_BY_MODE_KEY, {})
        if not isinstance(stimuli_params_by_mode, dict):
            return
        stimuli_params_settings = stimuli_params_by_mode.get(self.mode_var.get(), {})
        if isinstance(stimuli_params_settings, dict):
            stimuli_vars = self.field_vars.get("stimuli_params", {})
            for field_name, remembered_value in stimuli_params_settings.items():
                if field_name in stimuli_vars and field_name not in REMEMBERED_STIMULI_PARAM_EXCLUDED_FIELDS:
                    stimuli_vars[field_name].set("" if remembered_value is None else str(remembered_value))
        functional_params_by_mode = self.remembered_settings.get(GUI_SETTINGS_FUNCTIONAL_PARAMS_BY_MODE_KEY, {})
        if not isinstance(functional_params_by_mode, dict):
            return
        functional_params_settings = functional_params_by_mode.get(self.mode_var.get(), {})
        if isinstance(functional_params_settings, dict):
            functional_vars = self.field_vars.get("functional_params", {})
            for field_name, remembered_value in functional_params_settings.items():
                if field_name in functional_vars and field_name not in REMEMBERED_FUNCTIONAL_PARAM_EXCLUDED_FIELDS:
                    functional_vars[field_name].set("" if remembered_value is None else str(remembered_value))

    def _update_mock_output_visibility(self) -> None:
        if self.mock_mode_var.get():
            self.mock_output_label.grid()
            self.mock_output_row.grid()
        else:
            self.mock_output_label.grid_remove()
            self.mock_output_row.grid_remove()

    @staticmethod
    def _new_stimulus_shuffle_seed() -> int:
        return random.randrange(2**32)

    def _refresh_stimulus_shuffle_seed(self) -> None:
        self.stimulus_shuffle_seed = self._new_stimulus_shuffle_seed()

    def _mark_dirty(self, status: str | None = None, randomize_stimulus_order: bool = False) -> None:
        if randomize_stimulus_order:
            self._refresh_stimulus_shuffle_seed()
        self.dirty = True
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

    def _set_run_block_reason(self, reason: str | None) -> None:
        self.run_block_reason = reason
        can_run = self.preview_is_current and self.current_plan is not None and reason is None
        self.run_button.configure(state="normal" if can_run else "disabled")

    def _schedule_auto_preview(self) -> None:
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
        self._preview_after_id = self.root.after(AUTO_PREVIEW_DEBOUNCE_MS, self._auto_preview)

    def _auto_preview(self) -> None:
        self._preview_after_id = None
        if not self.stimuli_dir_var.get().strip():
            return
        self.preview_plan(show_dialog=False)

    def _collect_group_values(self, group_name: str) -> dict[str, Any]:
        defaults = get_mode_defaults(self.mode_var.get())[group_name]
        result: dict[str, Any] = {}
        for field_name, variable in self.field_vars[group_name].items():
            if group_name == "metadata" and field_name in DERIVED_METADATA_FIELDS:
                continue
            raw_value = variable.get()
            default_value = defaults[field_name]
            result[field_name] = self._coerce_value(raw_value, default_value)
        return result

    def _apply_dynamic_n_trials_per_block(self, stimuli_catalog: list[StimulusSpec]) -> None:
        if self.mode_var.get() == MODE_LOOP_STIMULI or not self.auto_n_trials_per_block:
            return
        standard_trial_count = derive_standard_trials_per_block(stimuli_catalog)
        if standard_trial_count <= 0:
            return
        n_trials_var = self.field_vars.get("stimuli_params", {}).get(AUTO_BLOCK_FIELD_NAME)
        if n_trials_var is None:
            return
        self._updating_dynamic_n_trials_per_block = True
        try:
            n_trials_var.set(str(standard_trial_count))
        finally:
            self._updating_dynamic_n_trials_per_block = False

    def _apply_derived_rest_to_field(self) -> None:
        if not self.current_plan or self.current_plan.mode == MODE_LOOP_STIMULI:
            return
        rest_var = self.field_vars.get("stimuli_params", {}).get(AUTO_REST_FIELD_NAME)
        if rest_var is None:
            return
        derived_rest = self.current_plan.stimuli_params.get(AUTO_REST_FIELD_NAME)
        if derived_rest is None:
            return
        self._updating_dynamic_n_trials_per_block = True
        try:
            rest_var.set(f"{float(derived_rest):.6g}")
        finally:
            self._updating_dynamic_n_trials_per_block = False

    def _apply_derived_metadata_to_fields(self) -> None:
        if not self.current_plan:
            return
        age_var = self.field_vars.get("metadata", {}).get("fish_age_dpf")
        if age_var is None:
            return
        age_value = self.current_plan.metadata.get("fish_age_dpf")
        self._updating_dynamic_n_trials_per_block = True
        try:
            age_var.set("" if age_value is None else str(age_value))
        finally:
            self._updating_dynamic_n_trials_per_block = False

    def _coerce_value(self, raw_value: Any, default_value: Any) -> Any:
        if isinstance(default_value, bool):
            return bool(raw_value)
        if raw_value == "" and default_value is None:
            return None
        if isinstance(default_value, int) and not isinstance(default_value, bool):
            return int(raw_value)
        if isinstance(default_value, float):
            return float(raw_value)
        return raw_value

    def preview_plan(self, show_dialog: bool = True) -> None:
        try:
            if not self.stimuli_dir_var.get():
                raise ValueError("Select a stimulus folder before previewing.")
            metadata = self._collect_group_values("metadata")
            functional_params = self._collect_group_values("functional_params")
            stimuli_catalog = load_stimuli_catalog(self.stimuli_dir_var.get(), self.mode_var.get())
            self._apply_dynamic_n_trials_per_block(stimuli_catalog)
            stimuli_params = self._collect_group_values("stimuli_params")
            runtime_defaults = dict(self.runtime_defaults)
            runtime_defaults["mock_mode"] = bool(self.mock_mode_var.get())
            runtime_defaults["mock_output_root"] = self.mock_output_root_var.get() or str(MOCK_OUTPUT_ROOT)
            runtime_defaults["stimulus_shuffle_seed"] = self.stimulus_shuffle_seed
            metadata, functional_params, stimuli_params, runtime = prepare_run_config(
                self.mode_var.get(),
                metadata,
                functional_params,
                stimuli_params,
                runtime_defaults,
                self.stimuli_dir_var.get(),
            )
            self.current_plan = build_run_plan(
                self.mode_var.get(),
                metadata,
                functional_params,
                stimuli_params,
                runtime,
                stimuli_catalog,
            )
            self._apply_derived_metadata_to_fields()
            self._apply_derived_rest_to_field()
        except Exception as exc:
            if show_dialog:
                messagebox.showerror("Preview failed", str(exc))
            self.status_var.set(f"Preview failed: {exc}")
            self.preview_is_current = False
            self.dirty = True
            self._set_run_block_reason(f"Preview must succeed before running: {exc}")
            return

        summary_text = build_base_preview_summary(self.current_plan)
        summary_text, run_block_reason = enrich_preview_summary_with_block_planning(self.current_plan, summary_text)
        self.summary_var.set(build_compact_preview_summary(self.current_plan))
        self._show_volumes(self.current_plan)
        if run_block_reason:
            self.status_var.set(f"Preview is current, but run is blocked: {run_block_reason}")
        else:
            self.status_var.set("Preview is current. Run will use this exact schedule.")
        self.preview_is_current = True
        self.dirty = False
        self._set_run_block_reason(run_block_reason)
        self._remember_current_settings()
        self.review_timeline.show_plan(self.current_plan)

    def _remember_current_settings(self) -> None:
        if not self.current_plan:
            return
        settings = build_remembered_gui_settings(
            self.current_plan.metadata,
            self.current_plan.runtime.get("stimuli_dir", self.stimuli_dir_var.get()),
            self.current_plan.mode,
            self.current_plan.stimuli_params,
            self.remembered_settings,
            self.current_plan.functional_params,
        )
        try:
            save_gui_settings(settings)
            self.remembered_settings = settings
        except OSError as exc:
            self.status_var.set(f"Preview is current, but GUI settings were not saved: {exc}")

    def run_plan(self) -> None:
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
        checklist = PreRunChecklistDialog(self.root, build_pre_run_checklist_items(self.current_plan))
        if not checklist.accepted:
            print("[dots_gui] Pre-run checklist cancelled", flush=True)
            return
        print("[dots_gui] Pre-run checklist accepted", flush=True)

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
            anatomy_params={**DEFAULT_ANATOMY_PARAMS, **self.remembered_settings.get(GUI_SETTINGS_ANATOMY_KEY, {})},
            copy_error=run_files.try_to_publish(record),
            on_saved=self._remember_anatomy,
        )
        self.root.destroy()

    def _remember_anatomy(self, anatomy_values):
        """Keep the anatomy values for the next run.

        Args:
            anatomy_values (dict): Values that were saved with a run.
        """
        self.remembered_settings = {**self.remembered_settings, GUI_SETTINGS_ANATOMY_KEY: anatomy_values}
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
    question = f"These runs are not, or not fully, on the data drive:\n\n{run_names}\n\nCopy them now?"
    if not messagebox.askyesno("Runs to copy", question):
        return
    for record in left_runs:
        try:
            run_files.recover_run(record)
        except OSError as error:
            messagebox.showwarning("Run not copied", f"{record.stem}\n\n{error}\n\nThe files stay in {record.local_dir}")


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
    return parser.parse_args(argv)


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
