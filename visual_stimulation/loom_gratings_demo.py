"""Present manually selected gratings and looms with a second-screen preview.

Run in an environment with PsychoPy installed. TRY_MODE opens one small window
on this computer. Set TRY_MODE = False to use an extended desktop with
the projector as screen 1 and the computer as screen 0. Click a stimulus
window to give it keyboard focus: A/D or 1/2 = gratings, L = looms, Space = blank,
Escape = quit. Each selection starts immediately and replaces the current one.
Edit SETTINGS below before starting. No Arduino, acquisition, or file saving.
"""

import math

from psychopy import core, event, monitors, visual


# ===== EDIT THESE SETTINGS =====
TRY_MODE = True  # True: one small computer window; False: projector + preview
TRY_SCREEN = 0
TRY_PIXELS = (480, 300)  # Same aspect ratio as the projector

SETTINGS = {
    "grating_directions_deg": (45, 225),  # Keys 1 and 2, relative to the fish
    "flip_coordinates": True,  # Original bottom-left fish orientation: add 180 degrees
    "grating_static_sec": 5.0,  # Still pattern before movement; 0 skips it
    "grating_motion_sec": 20.0,
    "stripe_cm": 0.5,  # One stripe; a full cycle is two stripes
    "grating_speed_cm_s": 1.0,
    "looms_per_trial": 3,
    "loom_expand_sec": 3.0,  # Same expansion duration as the original
    "loom_hold_sec": 1.0,
    "loom_gap_sec": 1.0,  # Blank background between looms
    "loom_start_radius_cm": 0.1,
    "loom_end_radius_cm": 16.0,
}

# Display settings: change the screen numbers if Windows assigns them differently.
PROJECTOR_SCREEN = 1
PREVIEW_SCREEN = 0
PROJECTOR_FULL_SCREEN = True
SHOW_PREVIEW = True
PROJECTOR_PIXELS = (1280, 800)
PREVIEW_PIXELS = (480, 300)  # Small window on the computer; same aspect ratio as the projector
MONITOR_WIDTH_CM = 15.2
MONITOR_DISTANCE_CM = 1.0
MONITOR_NAME = "DLC_Projector_demo"
BACKGROUND_RGB = (1, -1, -1)
BLACK_RGB = (-1, -1, -1)
LOOM_POS_CM = (0, 0)
LOOM_CIRCLE_EDGES = 128
FLIP_DIRECTION_DEG = 180
GRATING_TEXTURE = "sin"
BLANK_KEY = "space"
QUIT_KEY = "escape"
LOOM_KEY = "l"
GRATING_KEYS = ("1", "2")
# PsychoPy/pyglet versions report number-pad keys using different names.
KEY_SELECTIONS = {
    "1": "1", "a": "1", "num_1": "1", "num1": "1", "[1]": "1",
    "2": "2", "d": "2", "num_2": "2", "num2": "2", "[2]": "2",
    LOOM_KEY: LOOM_KEY, BLANK_KEY: BLANK_KEY, QUIT_KEY: QUIT_KEY,
}
GRATING_LETTER_KEYS = ("a", "d")


def validate_settings(settings):
    """Reject invalid stimulus settings before opening any windows.

    Args:
        settings (dict): Editable stimulus settings.

    Returns:
        None
    """
    if len(settings["grating_directions_deg"]) != len(GRATING_KEYS):
        raise ValueError("Set exactly two grating directions, for keys 1 and 2.")
    positive_names = ("stripe_cm", "loom_expand_sec", "loom_end_radius_cm")
    nonnegative_names = (
        "grating_static_sec", "grating_motion_sec", "grating_speed_cm_s",
        "loom_hold_sec", "loom_gap_sec", "loom_start_radius_cm",
    )
    for name in positive_names + nonnegative_names:
        value = settings[name]
        if not math.isfinite(value) or value < 0 or (name in positive_names and value == 0):
            raise ValueError(f"Invalid {name}: {value}. Check the demo settings.")
    for direction in settings["grating_directions_deg"]:
        if not math.isfinite(direction):
            raise ValueError("Grating directions must be finite numbers.")
    n_looms = settings["looms_per_trial"]
    if not isinstance(n_looms, int) or isinstance(n_looms, bool) or n_looms < 1:
        raise ValueError("looms_per_trial must be a positive integer.")
    if settings["loom_start_radius_cm"] >= settings["loom_end_radius_cm"]:
        raise ValueError("The loom end radius must be larger than its start radius.")
    if settings["grating_static_sec"] + settings["grating_motion_sec"] <= 0:
        raise ValueError("The grating's combined still and moving duration must be positive.")


def create_display(screen, pixels, full_screen, wait_blanking, title):
    """Create a calibrated display and its reusable stimulus objects.

    Args:
        screen (int): Desktop screen index.
        pixels (tuple): Window width and height in pixels.
        full_screen (bool): Whether to cover the entire screen.
        wait_blanking (bool): Whether flips wait for vertical refresh.
        title (str): Window title.

    Returns:
        dict: Window, grating, and loom disc for this display.
    """
    monitor = monitors.Monitor(MONITOR_NAME, width=MONITOR_WIDTH_CM)
    monitor.setSizePix(pixels)
    monitor.setDistance(MONITOR_DISTANCE_CM)
    window = visual.Window(
        size=pixels, screen=screen, fullscr=full_screen, monitor=monitor,
        color=BACKGROUND_RGB, colorSpace="rgb", units="cm",
        waitBlanking=wait_blanking, winType="pyglet", name=title,
    )
    try:
        screen_height_cm = MONITOR_WIDTH_CM * PROJECTOR_PIXELS[1] / PROJECTOR_PIXELS[0]
        grating_size_cm = math.hypot(MONITOR_WIDTH_CM, screen_height_cm)
        # Preserve the original sine texture and default grating contrast/colors.
        grating = visual.GratingStim(window, tex=GRATING_TEXTURE, units="cm", size=grating_size_cm)
        disc = visual.Circle(
            window, units="cm", pos=LOOM_POS_CM, edges=LOOM_CIRCLE_EDGES,
            colorSpace="rgb", fillColor=BLACK_RGB, lineColor=BLACK_RGB,
        )
    except BaseException:
        window.close()
        raise
    display = {"window": window, "grating": grating, "disc": disc}
    return display


def get_stimulus_frame(selection, elapsed_sec, settings):
    """Calculate the stimulus shared by the projector and preview for this frame.

    Args:
        selection (str): Grating key, loom key, or blank key.
        elapsed_sec (float): Seconds since the latest selection.
        settings (dict): Editable stimulus settings.

    Returns:
        dict: Stimulus type plus phase/orientation or radius; blank after completion.
    """
    if selection in GRATING_KEYS:
        total_sec = settings["grating_static_sec"] + settings["grating_motion_sec"]
        if elapsed_sec >= total_sec:
            return {"type": "blank"}
        direction_index = GRATING_KEYS.index(selection)
        direction = settings["grating_directions_deg"][direction_index]
        direction_offset = FLIP_DIRECTION_DEG if settings["flip_coordinates"] else 0
        cycles_per_cm = 1 / (2 * settings["stripe_cm"])
        motion_sec = max(0.0, elapsed_sec - settings["grating_static_sec"])
        phase = -(motion_sec * settings["grating_speed_cm_s"] * cycles_per_cm) % 1
        frame = {"type": "grating", "orientation": (direction + direction_offset) % 360,
                 "phase": phase, "cycles_per_cm": cycles_per_cm}
        return frame
    if selection != LOOM_KEY:
        return {"type": "blank"}
    episode_sec = settings["loom_expand_sec"] + settings["loom_hold_sec"]
    cycle_sec = episode_sec + settings["loom_gap_sec"]
    total_sec = settings["looms_per_trial"] * cycle_sec - settings["loom_gap_sec"]
    if elapsed_sec >= total_sec:
        return {"type": "blank"}
    episode_elapsed = elapsed_sec % cycle_sec
    if episode_elapsed >= episode_sec:
        return {"type": "blank"}
    expansion_fraction = min(episode_elapsed / settings["loom_expand_sec"], 1.0)
    radius_cm = settings["loom_start_radius_cm"] + expansion_fraction * (
        settings["loom_end_radius_cm"] - settings["loom_start_radius_cm"]
    )
    frame = {"type": "loom", "radius_cm": radius_cm}
    return frame


def draw_frame(display, frame):
    """Draw a shared frame without flipping the display yet.

    Args:
        display (dict): Window and stimulus objects.
        frame (dict): Current state from get_stimulus_frame.

    Returns:
        None
    """
    if frame["type"] == "grating":
        grating = display["grating"]
        grating.sf = frame["cycles_per_cm"]
        grating.ori = frame["orientation"]
        grating.phase = frame["phase"]
        grating.draw()
    elif frame["type"] == "loom":
        display["disc"].radius = frame["radius_cm"]
        display["disc"].draw()


def print_controls(settings):
    """Print the current settings and keyboard controls to the console.

    Args:
        settings (dict): Editable stimulus settings.

    Returns:
        None
    """
    print("Click the stimulus window to enable keyboard controls.")
    for key, letter, direction in zip(
        GRATING_KEYS, GRATING_LETTER_KEYS, settings["grating_directions_deg"],
    ):
        print(f"{letter.upper()} or {key}: grating {direction:g} degrees relative to fish")
    print(f"Gratings: {settings['grating_static_sec']:g} s still, "
          f"then {settings['grating_motion_sec']:g} s moving")
    print(f"L: {settings['looms_per_trial']} looms | Space: blank | Escape: quit")
    print("Ready. Select a stimulus; selections replace the current presentation.")


def run_demo(displays, settings):
    """Run manual selections until Escape, returning to blank after each stimulus.

    Args:
        displays (list of dict): Main stimulus window, followed by optional preview.
        settings (dict): Editable stimulus settings.

    Returns:
        None
    """
    selection = BLANK_KEY
    clock = core.Clock()
    event.clearEvents()
    print_controls(settings)
    while True:
        keys = []
        # Read all keys so an unexpected keyboard-layout name remains visible.
        for pressed_key in event.getKeys():
            mapped_key = KEY_SELECTIONS.get(pressed_key.lower())
            if mapped_key is None:
                print(f"Unassigned key: {pressed_key!r}. Use A / D for gratings.")
                continue
            keys.append(mapped_key)
        if QUIT_KEY in keys:
            return
        if keys:
            selection = keys[-1]
            clock.reset()
            print(f"Selected: {selection}")
        frame = get_stimulus_frame(selection, clock.getTime(), settings)
        for display in displays:
            draw_frame(display, frame)
        # Only the main window waits for refresh; a second wait can halve the rate.
        for display in reversed(displays):
            display["window"].flip()


def main():
    """Open the displays and close them cleanly on exit or an error.

    Returns:
        None
    """
    validate_settings(SETTINGS)
    displays = []
    try:
        if TRY_MODE:
            print("Try mode: one small window on this computer.")
            displays.append(create_display(
                TRY_SCREEN, TRY_PIXELS, False, True, "Stimulus try mode: A / D / L / Space / Esc",
            ))
        else:
            displays.append(create_display(
                PROJECTOR_SCREEN, PROJECTOR_PIXELS, PROJECTOR_FULL_SCREEN, True, "Stimulus projector",
            ))
            if SHOW_PREVIEW:
                displays.append(create_display(
                    PREVIEW_SCREEN, PREVIEW_PIXELS, False, False, "Stimulus preview: A / D / L / Space / Esc",
                ))
        run_demo(displays, SETTINGS)
    except KeyboardInterrupt:
        print("Demo stopped.")
    finally:
        for display in reversed(displays):
            display["window"].close()


if __name__ == "__main__":
    main()
