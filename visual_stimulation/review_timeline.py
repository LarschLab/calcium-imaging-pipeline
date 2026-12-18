"""Timeline of the planned schedule in the main window: zoom with the wheel, pan with Ctrl+drag."""

import colorsys
import tkinter as tk
from tkinter import ttk

from dots_protocol import FPS, STIMULUS_MEDIA_VIDEO, format_duration
from gui_theme import DARK_CONSOLE_THEME
from gui_tooltip import Tooltip
from timeline_view import build_legend

TIMELINE_HEIGHT_PX = 104
TIMELINE_MARGIN_PX = 16
TIME_LABEL_Y_PX = 10
TRIGGER_TOP_PX = 22
LANE_TOP_PX = 30
LANE_BOTTOM_PX = 60
BLOCK_LINE_Y_PX = 72
BLOCK_LABEL_Y_PX = 88
BLOCK_LINE_WIDTH_PX = 4
MIN_SEGMENT_WIDTH_PX = 2
MIN_WIDTH_FOR_NAME_PX = 60
PIXELS_PER_CHARACTER = 7  # widest case of the small font, so a name never runs into the next stimulus
MIN_VISIBLE_SEC = 1.0
ZOOM_IN_FACTOR = 0.8
ZOOM_OUT_FACTOR = 1.25
STIMULUS_SATURATION = 0.65
STIMULUS_BRIGHTNESS = 0.95
SMALL_FONT = ("TkDefaultFont", 9)
TEXT_ON_SEGMENT = "#04111f"
SEGMENT_COLORS = {
    "rest": "#1d4ed8",
    "prestim_pause": "#334155",
    "poststim_pause": "#334155",
    "interblock_pause": "#7c3aed",
}
LEGEND_ENTRIES = (
    ("Rest", SEGMENT_COLORS["rest"]),
    ("Pause", SEGMENT_COLORS["prestim_pause"]),
    ("Inter-block pause", SEGMENT_COLORS["interblock_pause"]),
    ("Trigger", DARK_CONSOLE_THEME["trigger"]),
)
LEGEND_HINT = "Other colours: one per stimulus. Hover for details, scroll to zoom, Ctrl+drag to move."


def collect_timeline_stimulus_identities(timeline):
    """List the stimuli that are shown in a timeline.

    Args:
        timeline (list[TimelineSegment]): Planned segments.

    Returns:
        list[str]: Sorted stimulus names.
    """
    names = {segment.stimulus_name for segment in timeline if segment.kind == "stimulus" and segment.stimulus_name}
    return sorted(names)


def generate_stimulus_colors(stimulus_names):
    """Give every stimulus its own colour.

    Args:
        stimulus_names (list[str]): Names of the stimuli.

    Returns:
        dict[str, str]: Name to hexadecimal colour, with evenly spaced hues.
    """
    colors = {}
    for index, name in enumerate(stimulus_names):
        channels = colorsys.hsv_to_rgb(index / len(stimulus_names), STIMULUS_SATURATION, STIMULUS_BRIGHTNESS)
        red, green, blue = (int(channel * 255) for channel in channels)
        colors[name] = f"#{red:02x}{green:02x}{blue:02x}"
    return colors


def clamp_timeline_view(start_sec, end_sec, total_duration_sec):
    """Keep the visible part inside the schedule.

    Args:
        start_sec (float): Wanted start of the visible part.
        end_sec (float): Wanted end of the visible part.
        total_duration_sec (float): Duration of the schedule.

    Returns:
        tuple[float, float]: Start and end that fit.
    """
    total_duration_sec = max(float(total_duration_sec), MIN_VISIBLE_SEC)
    visible_sec = max(float(end_sec) - float(start_sec), MIN_VISIBLE_SEC)
    visible_sec = min(visible_sec, total_duration_sec)
    start_sec = max(0.0, min(float(start_sec), total_duration_sec - visible_sec))
    end_sec = start_sec + visible_sec
    return start_sec, end_sec


def zoom_timeline_view(start_sec, end_sec, total_duration_sec, anchor_sec, zoom_factor):
    """Zoom the visible part around a fixed time.

    Args:
        start_sec (float): Start of the visible part.
        end_sec (float): End of the visible part.
        total_duration_sec (float): Duration of the schedule.
        anchor_sec (float): Time that stays at the same place.
        zoom_factor (float): New visible duration relative to the old one.

    Returns:
        tuple[float, float]: New start and end.
    """
    if zoom_factor <= 0:
        raise ValueError("zoom_factor must be positive")
    total_duration_sec = max(float(total_duration_sec), MIN_VISIBLE_SEC)
    current_sec = max(float(end_sec) - float(start_sec), MIN_VISIBLE_SEC)
    next_sec = max(MIN_VISIBLE_SEC, min(total_duration_sec, current_sec * zoom_factor))
    anchor_sec = max(0.0, min(float(anchor_sec), total_duration_sec))
    anchor_fraction = max(0.0, min((anchor_sec - float(start_sec)) / current_sec, 1.0))
    next_start_sec = anchor_sec - anchor_fraction * next_sec
    next_view = clamp_timeline_view(next_start_sec, next_start_sec + next_sec, total_duration_sec)
    return next_view


def pan_timeline_view(start_sec, end_sec, total_duration_sec, delta_sec):
    """Move the visible part.

    Args:
        start_sec (float): Start of the visible part.
        end_sec (float): End of the visible part.
        total_duration_sec (float): Duration of the schedule.
        delta_sec (float): How far to move, negative for earlier.

    Returns:
        tuple[float, float]: New start and end.
    """
    next_view = clamp_timeline_view(float(start_sec) + delta_sec, float(end_sec) + delta_sec, total_duration_sec)
    return next_view


def visible_timeline_block_spans(planned_blocks, visible_start_sec, visible_end_sec):
    """Cut the blocks to the visible part.

    Args:
        planned_blocks (list[PlannedBlock]): Blocks of the plan.
        visible_start_sec (float): Start of the visible part.
        visible_end_sec (float): End of the visible part.

    Returns:
        list[tuple[PlannedBlock, float, float]]: Visible blocks with their visible start and end.
    """
    visible_spans = []
    for block in planned_blocks:
        clipped_start = max(block.start_sec, visible_start_sec)
        clipped_end = min(block.end_sec, visible_end_sec)
        if clipped_end > clipped_start:
            visible_spans.append((block, clipped_start, clipped_end))
    return visible_spans


def find_trial(plan, trial_index):
    """Find the trial a segment belongs to.

    Args:
        plan (DotsRunPlan): Plan of the run.
        trial_index (int): Number of the trial, or None.

    Returns:
        PlannedTrial: Trial, or None if the segment has none.
    """
    for trial in plan.trials:
        if trial.trial_index == trial_index:
            return trial
    return None


def build_timeline_segment_description(plan, segment):
    """Describe a segment for the tooltip.

    Args:
        plan (DotsRunPlan): Plan of the run.
        segment (TimelineSegment): Segment under the mouse.

    Returns:
        str: Several lines of text.
    """
    trial = find_trial(plan, segment.trial_index)
    is_stimulus = segment.kind == "stimulus" and trial is not None
    n_frames = trial.frame_count if is_stimulus else round(segment.duration_sec * FPS)
    kind_text = segment.kind.replace("_", " ")
    lines = [
        segment.stimulus_name or segment.label or kind_text,
        f"Type: {kind_text}",
        f"Start: {format_duration(segment.start_sec)} ({segment.start_sec:.2f} sec)",
        f"End: {format_duration(segment.end_sec)} ({segment.end_sec:.2f} sec)",
        f"Duration: {n_frames} frames / {segment.duration_sec:.2f} sec",
    ]
    if segment.block_num is not None:
        lines.append(f"Block: B{segment.block_num}")
    if segment.trial_index is not None:
        lines.append(f"Trial: {segment.trial_index + 1}")
    if segment.stimulus_key:
        lines.append(f"Stimulus key: {segment.stimulus_key}")
    if is_stimulus:
        is_video = trial.media_type == STIMULUS_MEDIA_VIDEO
        lines.append("Media: MP4 video" if is_video else f"Dots: {trial.n_dots}")
        lines.append(f"Path: {trial.stimulus_path}")
    elif segment.kind != "stimulus" and segment.stimulus_name:
        lines.append(f"Stimulus: {segment.stimulus_name}")
    return "\n".join(lines)


def get_wheel_direction(event):
    """Read the direction of the mouse wheel on every operating system.

    Args:
        event (tkinter.Event): Wheel event; Linux sends button 4 and 5 instead of a delta.

    Returns:
        int: 1 for up, -1 for down, 0 for no movement.
    """
    button = getattr(event, "num", None)
    if button in (4, 5):
        return 1 if button == 4 else -1
    delta = int(getattr(event, "delta", 0))
    direction = (delta > 0) - (delta < 0)
    return direction


class ReviewTimeline(ttk.Frame):
    """Planned schedule on one line, with the blocks below it and a legend."""

    def __init__(self, parent):
        """Create an empty timeline.

        Args:
            parent (tkinter.Misc): Widget to place it in.
        """
        super().__init__(parent)
        self.plan = None
        self.stimulus_colors = {}
        self.view_start_sec = 0.0
        self.view_end_sec = MIN_VISIBLE_SEC
        self.segment_by_item = {}
        self.hovered_item = None
        self.pan_last_x = None
        self.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(
            self, height=TIMELINE_HEIGHT_PX, background=DARK_CONSOLE_THEME["canvas_bg"], highlightthickness=0
        )
        self.canvas.grid(row=0, column=0, sticky="ew")
        self.tooltip = Tooltip(self.canvas)
        self._build_legend().grid(row=1, column=0, sticky="w")
        self._bind_events()

    def _build_legend(self):
        """Create the explanation of the colours.

        Returns:
            ttk.Frame: Legend to place.
        """
        legend = build_legend(self, LEGEND_ENTRIES)
        ttk.Label(legend, text=LEGEND_HINT, style="Muted.TLabel").grid(row=0, column=2 * len(LEGEND_ENTRIES))
        return legend

    def _bind_events(self):
        """Connect zooming, panning and hovering."""
        bindings = {
            "<Configure>": self._on_resize,
            "<MouseWheel>": self._on_wheel,
            "<Button-4>": self._on_wheel,
            "<Button-5>": self._on_wheel,
            "<ButtonPress-2>": self._on_pan_start,
            "<Control-ButtonPress-1>": self._on_pan_start,
            "<B2-Motion>": self._on_pan_drag,
            "<Control-B1-Motion>": self._on_pan_drag,
            "<ButtonRelease-2>": self._on_pan_end,
            "<Control-ButtonRelease-1>": self._on_pan_end,
            "<Motion>": self._on_motion,
            "<Leave>": self._on_leave,
        }
        for event_name, handler in bindings.items():
            self.canvas.bind(event_name, handler)

    def show_plan(self, plan):
        """Show a schedule from its start to its end.

        Args:
            plan (DotsRunPlan): Plan of the run, or None to empty the timeline.
        """
        self.plan = plan
        self.tooltip.hide()
        if plan is not None:
            self.stimulus_colors = generate_stimulus_colors(collect_timeline_stimulus_identities(plan.timeline))
            self.view_start_sec, self.view_end_sec = clamp_timeline_view(
                0, plan.total_duration_sec, plan.total_duration_sec
            )
        self.draw()

    def draw(self):
        """Draw the visible part of the schedule."""
        self.canvas.delete("all")
        self.segment_by_item = {}
        self.hovered_item = None
        if self.plan is None:
            self._draw_text(TIMELINE_MARGIN_PX, LANE_TOP_PX, "No preview yet.", "w")
            return
        self._draw_time_labels()
        for segment in self.plan.timeline:
            if segment.end_sec < self.view_start_sec or segment.start_sec > self.view_end_sec:
                continue
            if segment.kind == "trigger":
                self._draw_trigger(segment)
            elif segment.duration_sec > 0:
                self._draw_segment(segment)
        self._draw_blocks()

    def _draw_text(self, x, y, text, anchor="center", color=DARK_CONSOLE_THEME["muted_fg"]):
        """Write a small text.

        Args:
            x (float): Horizontal position in pixels.
            y (float): Vertical position in pixels.
            text (str): Text.
            anchor (str): Which part of the text is at the position.
            color (str): Text colour.
        """
        self.canvas.create_text(x, y, anchor=anchor, text=text, fill=color, font=SMALL_FONT)

    def _draw_time_labels(self):
        """Write which part of the schedule is visible."""
        right_x = self._sec_to_x(self.view_end_sec)
        visible_text = f"Visible: {format_duration(self.view_end_sec - self.view_start_sec)}"
        self._draw_text(TIMELINE_MARGIN_PX, TIME_LABEL_Y_PX, format_duration(self.view_start_sec), "w")
        self._draw_text((TIMELINE_MARGIN_PX + right_x) / 2, TIME_LABEL_Y_PX, visible_text)
        self._draw_text(right_x, TIME_LABEL_Y_PX, format_duration(self.view_end_sec), "e")

    def _draw_trigger(self, segment):
        """Mark a trigger above the line.

        Args:
            segment (TimelineSegment): Trigger.
        """
        x = self._sec_to_x(segment.start_sec)
        self.canvas.create_line(x, TRIGGER_TOP_PX, x, LANE_TOP_PX, fill=DARK_CONSOLE_THEME["trigger"])

    def _draw_segment(self, segment):
        """Draw a stimulus or pause.

        Args:
            segment (TimelineSegment): Segment that is at least partly visible.
        """
        left_x = self._sec_to_x(max(segment.start_sec, self.view_start_sec))
        right_x = self._sec_to_x(min(segment.end_sec, self.view_end_sec))
        right_x = max(right_x, left_x + MIN_SEGMENT_WIDTH_PX)
        is_stimulus = segment.kind == "stimulus"
        color = self.stimulus_colors[segment.stimulus_name] if is_stimulus else SEGMENT_COLORS[segment.kind]
        item = self.canvas.create_rectangle(left_x, LANE_TOP_PX, right_x, LANE_BOTTOM_PX, fill=color, outline="")
        self.segment_by_item[item] = segment
        if is_stimulus and right_x - left_x > MIN_WIDTH_FOR_NAME_PX:
            n_characters = int((right_x - left_x) / PIXELS_PER_CHARACTER)
            name = segment.stimulus_name[:n_characters]
            middle_y = (LANE_TOP_PX + LANE_BOTTOM_PX) / 2
            self._draw_text((left_x + right_x) / 2, middle_y, name, color=TEXT_ON_SEGMENT)

    def _draw_blocks(self):
        """Draw the blocks, which ScanImage records one by one, below the line."""
        for block, start_sec, end_sec in visible_timeline_block_spans(
            self.plan.planned_blocks, self.view_start_sec, self.view_end_sec
        ):
            is_baseline = block.block_kind == "baseline_rest"
            color = DARK_CONSOLE_THEME["baseline_block" if is_baseline else "stimulus_block"]
            left_x = self._sec_to_x(start_sec)
            right_x = max(self._sec_to_x(end_sec), left_x + MIN_SEGMENT_WIDTH_PX)
            self.canvas.create_line(
                left_x, BLOCK_LINE_Y_PX, right_x, BLOCK_LINE_Y_PX, fill=color, width=BLOCK_LINE_WIDTH_PX
            )
            label = f"B{block.block_num} baseline" if is_baseline else f"B{block.block_num}"
            self._draw_text((left_x + right_x) / 2, BLOCK_LABEL_Y_PX, label, color=DARK_CONSOLE_THEME["text_fg"])

    def _get_lane_width(self):
        """Compute the width of the schedule.

        Returns:
            int: Width in pixels.
        """
        lane_width_px = max(self.canvas.winfo_width() - 2 * TIMELINE_MARGIN_PX, 1)
        return lane_width_px

    def _sec_to_x(self, time_sec):
        """Convert a time to a position.

        Args:
            time_sec (float): Time in the schedule.

        Returns:
            float: Horizontal position in pixels.
        """
        fraction = (time_sec - self.view_start_sec) / (self.view_end_sec - self.view_start_sec)
        position_px = TIMELINE_MARGIN_PX + fraction * self._get_lane_width()
        return position_px

    def _on_resize(self, _):
        """Draw again in the new size.

        Args:
            _ (tkinter.Event): Not used.
        """
        self.draw()

    def _on_wheel(self, event):
        """Zoom around the mouse.

        Args:
            event (tkinter.Event): Wheel event.

        Returns:
            str: "break", so nothing else scrolls.
        """
        direction = get_wheel_direction(event)
        if self.plan is None or direction == 0:
            return "break"
        fraction = (event.x - TIMELINE_MARGIN_PX) / self._get_lane_width()
        visible_sec = self.view_end_sec - self.view_start_sec
        anchor_sec = self.view_start_sec + max(0.0, min(fraction, 1.0)) * visible_sec
        self.view_start_sec, self.view_end_sec = zoom_timeline_view(
            self.view_start_sec,
            self.view_end_sec,
            self.plan.total_duration_sec,
            anchor_sec,
            ZOOM_IN_FACTOR if direction > 0 else ZOOM_OUT_FACTOR,
        )
        self.draw()
        self._update_hover(event)
        return "break"

    def _on_pan_start(self, event):
        """Remember where dragging starts.

        Args:
            event (tkinter.Event): Mouse event.
        """
        self.pan_last_x = event.x

    def _on_pan_drag(self, event):
        """Move the visible part with the mouse.

        Args:
            event (tkinter.Event): Mouse event.
        """
        if self.plan is None or self.pan_last_x is None:
            return
        visible_sec = self.view_end_sec - self.view_start_sec
        delta_sec = (self.pan_last_x - event.x) / self._get_lane_width() * visible_sec
        self.view_start_sec, self.view_end_sec = pan_timeline_view(
            self.view_start_sec, self.view_end_sec, self.plan.total_duration_sec, delta_sec
        )
        self.pan_last_x = event.x
        self.draw()
        self._update_hover(event)

    def _on_pan_end(self, _):
        """Stop dragging.

        Args:
            _ (tkinter.Event): Not used.
        """
        self.pan_last_x = None

    def _on_motion(self, event):
        """Explain what is under the mouse.

        Args:
            event (tkinter.Event): Mouse event.
        """
        self._update_hover(event)

    def _on_leave(self, _):
        """Remove the outline and the tooltip.

        Args:
            _ (tkinter.Event): Not used.
        """
        self.pan_last_x = None
        self._set_hovered_item(None)
        self.tooltip.hide()

    def _set_hovered_item(self, item):
        """Outline one segment.

        Args:
            item (int): Canvas item of the segment, or None.
        """
        if self.hovered_item is not None:
            self.canvas.itemconfigure(self.hovered_item, outline="")
        if item is not None:
            self.canvas.itemconfigure(item, outline=DARK_CONSOLE_THEME["hover_outline"], width=2)
        self.hovered_item = item

    def _find_item_at(self, x, y):
        """Find the segment at a position.

        Args:
            x (int): Horizontal position in pixels.
            y (int): Vertical position in pixels.

        Returns:
            int: Canvas item, or None if there is no segment.
        """
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):  # topmost first
            if item in self.segment_by_item:
                return item
        return None

    def _update_hover(self, event):
        """Outline and explain the segment under the mouse.

        Args:
            event (tkinter.Event): Mouse event.
        """
        item = self._find_item_at(event.x, event.y)
        self._set_hovered_item(item)
        if item is None:
            self.tooltip.hide()
            return
        description = build_timeline_segment_description(self.plan, self.segment_by_item[item])
        root_x = self.canvas.winfo_rootx() + event.x
        root_y = self.canvas.winfo_rooty() + event.y
        self.tooltip.show(description, root_x, root_y)
