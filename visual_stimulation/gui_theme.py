"""Dark look shared by all windows of the dots GUI."""

from tkinter import ttk

DARK_CONSOLE_THEME = {
    "root_bg": "#0b1120",
    "panel_bg": "#111827",
    "panel_alt_bg": "#0f172a",
    "field_bg": "#182235",
    "field_fg": "#e5edf7",
    "muted_fg": "#94a3b8",
    "text_fg": "#e5edf7",
    "border": "#263244",
    "grid": "#263244",
    "primary": "#22d3ee",
    "primary_hover": "#67e8f9",
    "accent": "#f59e0b",
    "danger": "#f97316",
    "canvas_bg": "#0f172a",
    "hover_outline": "#f8fafc",
    "trigger": "#e5edf7",
    "baseline_block": "#38bdf8",
    "stimulus_block": "#f8fafc",
}
TEXT_ON_PRIMARY = "#04111f"
TOOLTIP_BG_COLOR = "#020617"
TOOLTIP_FG_COLOR = DARK_CONSOLE_THEME["text_fg"]
DARK_TTK_STYLE_NAMES = (
    "TFrame",
    "Panel.TFrame",
    "TLabelframe",
    "TLabelframe.Label",
    "TLabel",
    "Muted.TLabel",
    "Warning.TLabel",
    "Total.TLabel",
    "Root.TFrame",
    "TEntry",
    "TCombobox",
    "TCheckbutton",
    "TRadiobutton",
    "TButton",
    "Accent.TButton",
    "Vertical.TScrollbar",
)


def apply_dark_theme(root):
    """Give every window and widget of the application the dark look.

    Args:
        root (tkinter.Tk): Main window.
    """
    root.configure(background=DARK_CONSOLE_THEME["root_bg"])
    root.option_add("*Background", DARK_CONSOLE_THEME["panel_bg"])
    root.option_add("*Foreground", DARK_CONSOLE_THEME["text_fg"])
    root.option_add("*selectBackground", DARK_CONSOLE_THEME["primary"])
    root.option_add("*selectForeground", TEXT_ON_PRIMARY)
    root.option_add("*Entry.Background", DARK_CONSOLE_THEME["field_bg"])
    root.option_add("*Entry.Foreground", DARK_CONSOLE_THEME["field_fg"])
    root.option_add("*Listbox.Background", DARK_CONSOLE_THEME["field_bg"])
    root.option_add("*Listbox.Foreground", DARK_CONSOLE_THEME["field_fg"])
    root.option_add("*Listbox.selectBackground", DARK_CONSOLE_THEME["primary"])
    root.option_add("*Listbox.selectForeground", TEXT_ON_PRIMARY)
    root.option_add("*TCombobox*Listbox.background", DARK_CONSOLE_THEME["field_bg"])
    root.option_add("*TCombobox*Listbox.foreground", DARK_CONSOLE_THEME["field_fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", DARK_CONSOLE_THEME["primary"])
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT_ON_PRIMARY)
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    _style_panels(style)
    _style_inputs(style)
    _style_tick_boxes(style)
    _style_buttons(style)
    _style_scrollbar(style)


def _style_panels(style):
    """Style frames and labels.

    Args:
        style (ttk.Style): Style database to change.
    """
    style.configure(".", font=("TkDefaultFont", 10))
    style.configure("TFrame", background=DARK_CONSOLE_THEME["panel_bg"])
    style.configure(
        "Panel.TFrame",
        background=DARK_CONSOLE_THEME["panel_bg"],
        bordercolor=DARK_CONSOLE_THEME["border"],
        relief="flat",
    )
    style.configure(
        "TLabelframe",
        background=DARK_CONSOLE_THEME["panel_bg"],
        foreground=DARK_CONSOLE_THEME["primary"],
        bordercolor=DARK_CONSOLE_THEME["border"],
        relief="solid",
    )
    style.configure(
        "TLabelframe.Label",
        background=DARK_CONSOLE_THEME["panel_bg"],
        foreground=DARK_CONSOLE_THEME["primary"],
        font=("TkDefaultFont", 10, "bold"),
    )
    style.configure("TLabel", background=DARK_CONSOLE_THEME["panel_bg"], foreground=DARK_CONSOLE_THEME["text_fg"])
    style.configure(
        "Muted.TLabel",
        background=DARK_CONSOLE_THEME["panel_bg"],
        foreground=DARK_CONSOLE_THEME["muted_fg"],
    )
    style.configure(
        "Warning.TLabel", background=DARK_CONSOLE_THEME["panel_bg"], foreground=DARK_CONSOLE_THEME["accent"]
    )
    style.configure(
        "Total.TLabel",
        background=DARK_CONSOLE_THEME["panel_bg"],
        foreground=DARK_CONSOLE_THEME["primary"],
        font=("TkDefaultFont", 22, "bold"),
    )
    style.configure("Root.TFrame", background=DARK_CONSOLE_THEME["root_bg"])


def _style_inputs(style):
    """Style entries and drop-down lists.

    Args:
        style (ttk.Style): Style database to change.
    """
    style.configure(
        "TEntry",
        fieldbackground=DARK_CONSOLE_THEME["field_bg"],
        foreground=DARK_CONSOLE_THEME["field_fg"],
        insertcolor=DARK_CONSOLE_THEME["field_fg"],
        bordercolor=DARK_CONSOLE_THEME["border"],
        lightcolor=DARK_CONSOLE_THEME["border"],
        darkcolor=DARK_CONSOLE_THEME["border"],
        selectbackground=DARK_CONSOLE_THEME["primary"],
        selectforeground=TEXT_ON_PRIMARY,
        padding=4,
    )
    style.configure(
        "TCombobox",
        fieldbackground=DARK_CONSOLE_THEME["field_bg"],
        foreground=DARK_CONSOLE_THEME["field_fg"],
        background=DARK_CONSOLE_THEME["field_bg"],
        arrowcolor=DARK_CONSOLE_THEME["primary"],
        bordercolor=DARK_CONSOLE_THEME["border"],
        lightcolor=DARK_CONSOLE_THEME["border"],
        darkcolor=DARK_CONSOLE_THEME["border"],
        selectbackground=DARK_CONSOLE_THEME["primary"],
        selectforeground=TEXT_ON_PRIMARY,
        padding=4,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", DARK_CONSOLE_THEME["field_bg"])],
        foreground=[("readonly", DARK_CONSOLE_THEME["field_fg"])],
    )


def _style_tick_boxes(style):
    """Style tick boxes and radio buttons.

    Args:
        style (ttk.Style): Style database to change.
    """
    for widget_style in ("TCheckbutton", "TRadiobutton"):
        style.configure(
            widget_style,
            background=DARK_CONSOLE_THEME["panel_bg"],
            foreground=DARK_CONSOLE_THEME["text_fg"],
            indicatorcolor=DARK_CONSOLE_THEME["field_bg"],
        )
        style.map(
            widget_style,
            foreground=[("active", DARK_CONSOLE_THEME["primary_hover"])],
            background=[("active", DARK_CONSOLE_THEME["panel_bg"])],
        )


def _style_buttons(style):
    """Style buttons.

    Args:
        style (ttk.Style): Style database to change.
    """
    style.configure(
        "TButton",
        background=DARK_CONSOLE_THEME["field_bg"],
        foreground=DARK_CONSOLE_THEME["text_fg"],
        bordercolor=DARK_CONSOLE_THEME["border"],
        lightcolor=DARK_CONSOLE_THEME["border"],
        darkcolor=DARK_CONSOLE_THEME["border"],
        focusthickness=1,
        focuscolor=DARK_CONSOLE_THEME["primary"],
        padding=(10, 5),
    )
    style.map(
        "TButton",
        background=[("active", DARK_CONSOLE_THEME["border"]), ("disabled", DARK_CONSOLE_THEME["panel_alt_bg"])],
        foreground=[("active", DARK_CONSOLE_THEME["primary_hover"]), ("disabled", DARK_CONSOLE_THEME["muted_fg"])],
    )
    style.configure(
        "Accent.TButton",
        background=DARK_CONSOLE_THEME["primary"],
        foreground=TEXT_ON_PRIMARY,
        bordercolor=DARK_CONSOLE_THEME["primary"],
        lightcolor=DARK_CONSOLE_THEME["primary"],
        darkcolor=DARK_CONSOLE_THEME["primary"],
        font=("TkDefaultFont", 10, "bold"),
    )
    style.map(
        "Accent.TButton",
        background=[("active", DARK_CONSOLE_THEME["primary_hover"]), ("disabled", DARK_CONSOLE_THEME["panel_alt_bg"])],
        foreground=[("active", TEXT_ON_PRIMARY), ("disabled", DARK_CONSOLE_THEME["muted_fg"])],
    )


def _style_scrollbar(style):
    """Style the scroll bar. It fades when there is nothing to scroll.

    Args:
        style (ttk.Style): Style database to change.
    """
    style.configure(
        "Vertical.TScrollbar",
        background=DARK_CONSOLE_THEME["field_bg"],
        troughcolor=DARK_CONSOLE_THEME["panel_alt_bg"],
        bordercolor=DARK_CONSOLE_THEME["border"],
        arrowcolor=DARK_CONSOLE_THEME["primary"],
        lightcolor=DARK_CONSOLE_THEME["border"],
        darkcolor=DARK_CONSOLE_THEME["border"],
    )
    style.map(
        "Vertical.TScrollbar",
        background=[("disabled", DARK_CONSOLE_THEME["panel_alt_bg"])],
        arrowcolor=[("disabled", DARK_CONSOLE_THEME["border"])],
    )
