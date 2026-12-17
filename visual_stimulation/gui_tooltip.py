"""Small text boxes that explain what is under the mouse."""

import tkinter as tk

from gui_theme import TOOLTIP_BG_COLOR, TOOLTIP_FG_COLOR

TOOLTIP_DELAY_MS = 500
TOOLTIP_WRAP_PX = 420
TOOLTIP_OFFSET_X_PX = 16
TOOLTIP_OFFSET_Y_PX = 18
TOOLTIP_PADDING_X_PX = 8
TOOLTIP_PADDING_Y_PX = 6


def place_on_screen(pointer, size, screen_size):
    """Place a box next to the mouse without leaving the screen.

    Args:
        pointer (tuple[int, int]): Horizontal and vertical position of the mouse in pixels.
        size (tuple[int, int]): Width and height of the box.
        screen_size (tuple[int, int]): Width and height of the screen.

    Returns:
        tuple[int, int]: Left and top of the box. It is above the mouse if there is no room below.
    """
    left = max(0, min(pointer[0] + TOOLTIP_OFFSET_X_PX, screen_size[0] - size[0]))
    top = pointer[1] + TOOLTIP_OFFSET_Y_PX
    if top + size[1] > screen_size[1]:
        top = max(0, pointer[1] - TOOLTIP_OFFSET_Y_PX - size[1])
    return left, top


class Tooltip:
    """Text box without a frame, next to a position on the screen."""

    def __init__(self, widget):
        """Prepare a hidden tooltip.

        Args:
            widget (tkinter.Misc): Widget the tooltip belongs to.
        """
        self.widget = widget
        self.window = None
        self.label = None

    def show(self, text, root_x, root_y):
        """Show the text, or move the open tooltip and change its text.

        Args:
            text (str): Text to show.
            root_x (int): Horizontal screen position in pixels.
            root_y (int): Vertical screen position in pixels.
        """
        if self.window is None:
            self.window = tk.Toplevel(self.widget)
            self.window.wm_overrideredirect(True)
            self.label = tk.Label(
                self.window,
                justify="left",
                background=TOOLTIP_BG_COLOR,
                foreground=TOOLTIP_FG_COLOR,
                relief="solid",
                borderwidth=1,
                padx=TOOLTIP_PADDING_X_PX,
                pady=TOOLTIP_PADDING_Y_PX,
                wraplength=TOOLTIP_WRAP_PX,
            )
            self.label.pack()
        self.label.configure(text=text)
        self.window.update_idletasks()  # the size depends on the text
        left, top = place_on_screen(
            (root_x, root_y),
            (self.window.winfo_reqwidth(), self.window.winfo_reqheight()),
            (self.window.winfo_screenwidth(), self.window.winfo_screenheight()),
        )
        self.window.wm_geometry(f"+{left}+{top}")

    def hide(self):
        """Close the tooltip if it is open."""
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.window = None
        self.label = None


class DelayedTooltip:
    """Explain a widget after the mouse has rested on it for a moment."""

    def __init__(self, widget, text, delay_ms=TOOLTIP_DELAY_MS):
        """Connect the tooltip to a widget.

        Args:
            widget (tkinter.Misc): Widget to explain.
            text (str): Explanation.
            delay_ms (int): How long the mouse has to rest.
        """
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.tooltip = Tooltip(widget)
        self._after_id = None
        widget.bind("<Enter>", self._schedule_show, add="+")
        for event_name in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event_name, self._hide, add="+")

    def _schedule_show(self, _):
        """Show the tooltip after the delay.

        Args:
            _ (tkinter.Event): Not used.
        """
        self._cancel_pending()
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _show(self):
        """Show the tooltip below the widget."""
        self._after_id = None
        if self.widget.winfo_exists():
            below_widget = self.widget.winfo_rooty() + self.widget.winfo_height() - TOOLTIP_OFFSET_Y_PX // 2
            self.tooltip.show(self.text, self.widget.winfo_rootx(), below_widget)

    def _cancel_pending(self):
        """Forget a tooltip that is not shown yet."""
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None

    def _hide(self, _):
        """Close the tooltip, or do not show it at all.

        Args:
            _ (tkinter.Event): Not used.
        """
        self._cancel_pending()
        self.tooltip.hide()
