"""Draw a marker on the projector for orienting the fish.

The GUI shows the marker in its own process (`create_alignment_process`), so the GUI stays responsive
and can close the marker, also when the projector window does not get the keyboard. Running this file
asks for the position of the dot and then shows the marker until a key is pressed.
"""

import math

import run_process

from dots_defaults import (
    MONITOR_DISTANCE_CM,
    MONITOR_NAME,
    MONITOR_WIDTH_CM,
    PIXELS_MONITOR,
    PROJECTOR_SCREEN,
    WINDOW_COLOR,
)

LINE_LENGTH_CM = 0.6
PERPENDICULAR_LENGTH_CM = 0.2
DOT_DISTANCE_CM = 0.1
DOT_SIZE_CM = 0.1
ANGLE_DEG = -45
DOT_POSITION_CHOICES = ("bottom-left", "top-right")
MARKER_COLOR = "black"
MARKER_LINE_WIDTH_PX = 3


def compute_alignment_geometry(dot_position, pixel_cm_ratio):
    """Compute where the marker is drawn.

    Args:
        dot_position (str): Corner with the dot, one of ``DOT_POSITION_CHOICES``.
        pixel_cm_ratio (float): Pixels per cm on the projector.

    Returns:
        dict: ``line_start``, ``line_end``, ``perpendicular_start``, ``perpendicular_end`` and ``dot_pos`` as
        (x, y) in pixels from the centre, and ``dot_size`` in pixels.

    Raises:
        ValueError: If the corner does not exist.
    """
    if dot_position not in DOT_POSITION_CHOICES:
        raise ValueError(f"Unsupported dot position: {dot_position}")

    line_length_pix = LINE_LENGTH_CM * pixel_cm_ratio
    dx = line_length_pix * math.sin(math.radians(ANGLE_DEG))
    dy = line_length_pix * math.cos(math.radians(ANGLE_DEG))

    perpendicular_length_pix = PERPENDICULAR_LENGTH_CM * pixel_cm_ratio
    dx_perp = perpendicular_length_pix * math.cos(math.radians(ANGLE_DEG - 90))
    dy_perp = perpendicular_length_pix * math.sin(math.radians(ANGLE_DEG - 90))

    distance_point = DOT_DISTANCE_CM * pixel_cm_ratio
    dot_size = DOT_SIZE_CM * pixel_cm_ratio
    if dot_position == "top-right":
        dot_pos = [dx - distance_point, dy + distance_point]
    else:
        dot_pos = [-dx + distance_point, -dy - distance_point]

    geometry = {
        "line_start": (dx, dy),
        "line_end": (-dx, -dy),
        "perpendicular_start": (dx_perp, dy_perp),
        "perpendicular_end": (-dx_perp, -dy_perp),
        "dot_pos": dot_pos,
        "dot_size": dot_size,
    }
    return geometry


def _open_projector_window(runtime):
    """Open a window on the projector.

    Args:
        runtime (dict): Rig settings. Missing ones get their default.

    Returns:
        tuple[psychopy.visual.Window, float]: Window, and pixels per cm.
    """
    from psychopy import monitors, tools, visual  # slow to load, and not installed where the tests run

    pixels_monitor = runtime.get("pixels_monitor", PIXELS_MONITOR)
    monitor = monitors.Monitor(
        runtime.get("monitor_name", MONITOR_NAME),
        width=float(runtime.get("monitor_width_cm", MONITOR_WIDTH_CM)),
    )
    monitor.setSizePix(pixels_monitor)
    monitor.setDistance(float(runtime.get("monitor_distance_cm", MONITOR_DISTANCE_CM)))
    pixel_cm_ratio = tools.monitorunittools.cm2pix(1, monitor)
    window = visual.Window(
        size=pixels_monitor,
        units="pix",
        fullscr=bool(runtime.get("fullscr", True)),
        color=runtime.get("window_color", WINDOW_COLOR),
        monitor=monitor,
        screen=int(runtime.get("screen", PROJECTOR_SCREEN)),
    )
    return window, pixel_cm_ratio


def _create_marker(window, geometry):
    """Create the two lines and the dot, drawn again on every frame.

    Args:
        window (psychopy.visual.Window): Projector window.
        geometry (dict): Result of ``compute_alignment_geometry``.
    """
    from psychopy import visual  # slow to load, and not installed where the tests run

    for line in ("line", "perpendicular"):
        visual.Line(
            window,
            start=geometry[f"{line}_start"],
            end=geometry[f"{line}_end"],
            lineColor=MARKER_COLOR,
            lineWidth=MARKER_LINE_WIDTH_PX,
            autoDraw=True,
        )
    visual.Circle(
        win=window, size=geometry["dot_size"], fillColor=MARKER_COLOR, pos=geometry["dot_pos"], autoDraw=True
    )


def _never_stop():
    """Stand in for a stop request that never comes.

    Returns:
        bool: Always False.
    """
    return False


def show_fish_alignment(dot_position, runtime=None, should_stop=_never_stop):
    """Show the marker until a key is pressed or a stop is requested.

    Args:
        dot_position (str): Corner with the dot.
        runtime (dict): Rig settings, or None for the defaults.
        should_stop (callable): Returns True when the GUI asks to close the marker. Checked every frame.
    """
    from psychopy import event  # slow to load, and not installed where the tests run

    window, pixel_cm_ratio = _open_projector_window(runtime or {})
    try:
        _create_marker(window, compute_alignment_geometry(dot_position, pixel_cm_ratio))
        event.clearEvents()
        # One frame per loop, so a key or a stop is seen within about 17 ms
        while not (event.getKeys() or should_stop()):
            window.flip()
    finally:
        window.close()


def present_fish_alignment(dot_position, runtime, messages, stop_flag):
    """Show the marker. This is what the marker's process runs.

    Args:
        dot_position (str): Corner with the dot.
        runtime (dict): Rig settings.
        messages (multiprocessing.Queue): Gets one message if the marker cannot be shown.
        stop_flag (run_process.StopFlag): Set by the GUI to close the marker.
    """
    messages.cancel_join_thread()  # otherwise the process waits at its end until the GUI has read
    try:
        show_fish_alignment(dot_position, runtime, should_stop=stop_flag.is_set)
    except Exception as error:  # reported in the GUI, which cannot see this process
        messages.put({"error": f"{type(error).__name__}: {error}"})


def create_alignment_process(dot_position, runtime, worker=present_fish_alignment):
    """Prepare the process that shows the marker. It ends with the GUI.

    Args:
        dot_position (str): Corner with the dot.
        runtime (dict): Rig settings.
        worker (callable): Function to run, with the arguments of ``present_fish_alignment``.

    Returns:
        run_process.StimulusProcess: Process that is not started yet.
    """
    return run_process.StimulusProcess(worker, (dot_position, runtime), ends_with_gui=True)


def prompt_dot_position():
    """Ask for the position of the dot. Cancelling ends the program.

    Returns:
        str: Chosen corner.
    """
    from psychopy import core, gui  # slow to load, and not installed where the tests run

    dialog = gui.Dlg(title="Dot Position Selector")
    dialog.addField("Dot position:", choices=list(DOT_POSITION_CHOICES))
    if not dialog.show():
        core.quit()
    return dialog.data[0]


def main():
    """Ask for the position of the dot and show the marker."""
    show_fish_alignment(prompt_dot_position())


if __name__ == "__main__":
    main()
