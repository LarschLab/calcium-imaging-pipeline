"""Open the visual test without the dots GUI, to check whether the fish responds to moving dots.

Original script by Matilde Perrino, 2025-07-11. The test itself is in `visual_test.py`.
"""

import argparse
import tkinter as tk
from tkinter import ttk

from dots_gui_fields import FISH_ORIENTATIONS
from gui_theme import apply_dark_theme
from visual_test_window import VisualTestWindow

PADDING_PX = 16


def parse_args(argv=None):
    """Read the command line.

    Args:
        argv (list[str]): Arguments, or None for those of this program.

    Returns:
        argparse.Namespace: ``fish_orientation``.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fish-orientation", choices=FISH_ORIENTATIONS, default=FISH_ORIENTATIONS[0])
    return parser.parse_args(argv)


def build_orientation_selector(root, fish_orientation):
    """Create the small window in which the orientation is chosen.

    Args:
        root (tkinter.Tk): Main window.
        fish_orientation (str): Orientation to start with.

    Returns:
        tkinter.StringVar: Selected orientation.
    """
    orientation_var = tk.StringVar(master=root, value=fish_orientation)
    frame = ttk.Frame(root, padding=PADDING_PX)
    frame.grid(row=0, column=0)
    ttk.Label(frame, text="Fish orientation").grid(row=0, column=0, padx=(0, PADDING_PX))
    selector = ttk.Combobox(frame, textvariable=orientation_var, state="readonly", values=FISH_ORIENTATIONS)
    selector.grid(row=0, column=1)
    return orientation_var


def is_projector_free():
    """Say that nothing else uses the projector: without the GUI only the operator can know.

    Returns:
        bool: Always True.
    """
    return True


def main(argv=None):
    """Open the test window and wait until it is closed.

    Args:
        argv (list[str]): Command line arguments, or None for those of this program.
    """
    args = parse_args(argv)
    root = tk.Tk()
    root.title("Visual test bouts")
    apply_dark_theme(root)
    orientation_var = build_orientation_selector(root, args.fish_orientation)
    VisualTestWindow(root, orientation_var.get, is_projector_free, on_close=root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
