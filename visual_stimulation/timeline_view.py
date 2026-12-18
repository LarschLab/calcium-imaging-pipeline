"""Parts shared by the windows that follow the projector: a large status line and a bar with a marker."""

import math
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

from dots_protocol import format_duration
from gui_theme import DARK_CONSOLE_THEME, TEXT_ON_PRIMARY

BAR_TOP_PX = 8
BAR_HEIGHT_PX = 26
BAR_LABEL_Y_PX = 48
BAR_CANVAS_HEIGHT_PX = 60
MIN_SEGMENT_WIDTH_PX = 1
MARKER_WIDTH_PX = 3
MARKER_OVERHANG_PX = 6
STRIPE_WIDTH_PX = 6
PANEL_PADDING_PX = 12
LEGEND_SWATCH_PX = 12
LEGEND_TEXT_GAP_PX = 4
LEGEND_ENTRY_GAP_PX = 16
LONGEST_COUNTDOWN_IN_SEC = 90  # longer countdowns are shown as minutes and seconds
SMALL_FONT = ("TkDefaultFont", 10)
TITLE_FONT = ("TkDefaultFont", 20, "bold")
COUNTDOWN_FONT = ("TkDefaultFont", 32, "bold")

COLOR_EMPTY = "#263244"
COLOR_BASELINE = "#1d4ed8"
COLOR_STILL = "#8a5a14"
COLOR_ACTIVE = DARK_CONSOLE_THEME["primary"]


@dataclass(frozen=True)
class BarSegment:
    """One coloured part of a bar.

    Attributes:
        start_sec: Start on the time axis of the bar.
        duration_sec: Duration. Very short segments are still drawn.
        color: Fill colour.
        min_width_px: Smallest width, for moments such as single bouts.
    """

    start_sec: float
    duration_sec: float
    color: str
    min_width_px: int = MIN_SEGMENT_WIDTH_PX


def format_countdown(seconds):
    """Format a countdown, so it reaches 1 right before the change.

    Args:
        seconds (float): Time that is left, or None if nothing follows.

    Returns:
        str: For example ``4 s`` or ``12:30``.
    """
    if seconds is None:
        return ""
    whole_seconds = max(0, math.ceil(seconds))
    if whole_seconds > LONGEST_COUNTDOWN_IN_SEC:
        return format_duration(whole_seconds)
    return f"{whole_seconds} s"


def format_time_left(elapsed_sec, total_sec):
    """Format how much of a test or experiment is left.

    Args:
        elapsed_sec (float): Time since the start.
        total_sec (float): Planned duration.

    Returns:
        str: For example ``2:31 left of 2:51``.
    """
    left_sec = max(0, math.ceil(total_sec - elapsed_sec))
    time_left = f"{format_duration(left_sec)} left of {format_duration(math.ceil(total_sec))}"
    return time_left


class StatePanel(tk.Frame):
    """Large text that says what happens now and when it changes, readable from the microscope."""

    def __init__(self, parent):
        """Create an empty panel.

        Args:
            parent (tkinter.Misc): Widget to place it in.
        """
        super().__init__(parent)
        self.columnconfigure(1, weight=1)
        self.stripe = tk.Frame(self, width=STRIPE_WIDTH_PX)
        self.stripe.grid(row=0, column=0, rowspan=2, sticky="ns")
        self.detail_label = tk.Label(self, font=SMALL_FONT, anchor="w")
        self.title_label = tk.Label(self, font=TITLE_FONT, anchor="w")
        self.caption_label = tk.Label(self, font=SMALL_FONT, anchor="e")
        self.countdown_label = tk.Label(self, font=COUNTDOWN_FONT, anchor="e")
        padding = {"padx": PANEL_PADDING_PX}
        self.detail_label.grid(row=0, column=1, sticky="sew", pady=(PANEL_PADDING_PX, 0), **padding)
        self.title_label.grid(row=1, column=1, sticky="new", pady=(0, PANEL_PADDING_PX), **padding)
        self.caption_label.grid(row=0, column=2, sticky="se", pady=(PANEL_PADDING_PX, 0), **padding)
        self.countdown_label.grid(row=1, column=2, sticky="ne", pady=(0, PANEL_PADDING_PX), **padding)
        self.show("", "")

    def show(self, title, detail, caption="", countdown_sec=None, stripe_color=COLOR_EMPTY, is_active=False):
        """Show a state.

        Args:
            title (str): What happens now.
            detail (str): Where in the test or experiment this is.
            caption (str): What the countdown counts to.
            countdown_sec (float): Time that is left, or None for no countdown.
            stripe_color (str): Colour of the stripe on the left.
            is_active (bool): Whether the whole panel lights up.
        """
        background = COLOR_ACTIVE if is_active else DARK_CONSOLE_THEME["panel_alt_bg"]
        text_color = TEXT_ON_PRIMARY if is_active else DARK_CONSOLE_THEME["text_fg"]
        small_color = TEXT_ON_PRIMARY if is_active else DARK_CONSOLE_THEME["muted_fg"]
        self.configure(background=background)
        self.stripe.configure(background=COLOR_ACTIVE if is_active else stripe_color)
        self.title_label.configure(text=title, background=background, foreground=text_color)
        self.detail_label.configure(text=detail, background=background, foreground=small_color)
        self.caption_label.configure(text=caption, background=background, foreground=small_color)
        self.countdown_label.configure(
            text=format_countdown(countdown_sec), background=background, foreground=text_color
        )


class PositionBar(tk.Canvas):
    """Time axis with coloured segments and a marker for the current moment."""

    def __init__(self, parent):
        """Create an empty bar.

        Args:
            parent (tkinter.Misc): Widget to place it in.
        """
        super().__init__(
            parent,
            height=BAR_CANVAS_HEIGHT_PX,
            background=DARK_CONSOLE_THEME["panel_bg"],
            highlightthickness=0,
        )
        self.segments = []
        self.labels = []
        self.total_sec = 1.0
        self.position_sec = 0.0
        self.marker = None
        self.bind("<Configure>", self._on_resize)

    def show(self, segments, labels, total_sec):
        """Replace what the bar shows.

        Args:
            segments (list[BarSegment]): Coloured parts, drawn in this order.
            labels (list[tuple[float, str]]): Time and text of the labels below the bar.
            total_sec (float): Duration of the whole bar.
        """
        self.segments = segments
        self.labels = labels
        self.total_sec = total_sec
        self._draw()

    def set_position(self, position_sec):
        """Move the marker.

        Args:
            position_sec (float): Current time on the axis of the bar.
        """
        self.position_sec = position_sec
        if self.marker is not None:
            self.coords(self.marker, *self._compute_marker_box())

    def _on_resize(self, _):
        """Draw again in the new size.

        Args:
            _ (tkinter.Event): Not used.
        """
        self._draw()

    def _sec_to_x(self, time_sec):
        """Convert a time to a position.

        Args:
            time_sec (float): Time on the axis.

        Returns:
            float: Horizontal position in pixels.
        """
        fraction = max(0.0, min(time_sec / self.total_sec, 1.0))
        position_px = fraction * self.winfo_width()
        return position_px

    def _compute_marker_box(self):
        """Compute where the marker is.

        Returns:
            tuple[float, float, float, float]: Left, top, right and bottom in pixels.
        """
        left_x = min(self._sec_to_x(self.position_sec), self.winfo_width() - MARKER_WIDTH_PX)
        bottom_y = BAR_TOP_PX + BAR_HEIGHT_PX + MARKER_OVERHANG_PX
        return left_x, BAR_TOP_PX - MARKER_OVERHANG_PX, left_x + MARKER_WIDTH_PX, bottom_y

    def _draw(self):
        """Draw segments, labels and marker."""
        self.delete("all")
        for segment in self.segments:
            left_x = self._sec_to_x(segment.start_sec)
            right_x = self._sec_to_x(segment.start_sec + segment.duration_sec)
            right_x = max(right_x, left_x + segment.min_width_px)
            box = (left_x, BAR_TOP_PX, right_x, BAR_TOP_PX + BAR_HEIGHT_PX)
            self.create_rectangle(*box, fill=segment.color, outline="")
        for time_sec, text in self.labels:
            self._draw_label(time_sec, text)
        self.marker = self.create_rectangle(
            *self._compute_marker_box(), fill=DARK_CONSOLE_THEME["text_fg"], outline=""
        )

    def _draw_label(self, time_sec, text):
        """Write a label below the bar, moved inwards if it would be cut off.

        Args:
            time_sec (float): Time the label belongs to.
            text (str): Label.
        """
        item = self.create_text(
            self._sec_to_x(time_sec), BAR_LABEL_Y_PX, text=text, fill=DARK_CONSOLE_THEME["muted_fg"], font=SMALL_FONT
        )
        left_x, _, right_x, _ = self.bbox(item)
        self.move(item, max(0, -left_x) - max(0, right_x - self.winfo_width()), 0)


def build_legend(parent, entries):
    """Create the explanation of the colours.

    Args:
        parent (tkinter.Misc): Widget to place it in.
        entries (Sequence[tuple[str, str]]): Text and colour.

    Returns:
        ttk.Frame: Legend to place.
    """
    legend = ttk.Frame(parent)
    for index, (text, color) in enumerate(entries):
        swatch = tk.Frame(legend, width=LEGEND_SWATCH_PX, height=LEGEND_SWATCH_PX, background=color)
        swatch.grid(row=0, column=2 * index, padx=(0, LEGEND_TEXT_GAP_PX))
        label = ttk.Label(legend, text=text, style="Muted.TLabel")
        label.grid(row=0, column=2 * index + 1, padx=(0, LEGEND_ENTRY_GAP_PX))
    return legend
