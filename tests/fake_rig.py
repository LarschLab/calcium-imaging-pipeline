"""Simulated rig for tests: PsychoPy window, clock, dialogs and Arduino on one simulated clock.

Nothing here opens a window or a serial port. Every pin change and every drawn frame is recorded
in order, so a test can compare what two versions of the runner show and trigger.
"""

import hashlib
import types
from functools import partial

FRAME_SEC = 1 / 60  # the projector schedule assumes 60 frames per second
TIME_DECIMALS = 6


class SimulatedRig:
    """Simulated clock that records pin changes and drawn frames in order."""

    def __init__(self):
        """Start at time zero with nothing recorded."""
        self.time_sec = 0.0
        self.actions = []
        self.pending_draws = []
        self.frame_hash = None
        self.frame_count = 0
        self.window = None
        self.waits_while_timing_frames = 0

    def add_draw(self, draw):
        """Remember one drawn item until the next screen flip.

        Args:
            draw (tuple): What was drawn, with everything that changes how it looks.
        """
        self.pending_draws.append(draw)

    def flip(self):
        """Show one frame: advance the clock and add the drawn items to the frame hash."""
        if self.frame_hash is None:
            self.frame_hash = hashlib.sha256()
        self.frame_hash.update(repr(self.pending_draws).encode())
        self.pending_draws = []
        self.frame_count += 1
        self.time_sec += FRAME_SEC

    def wait(self, duration_sec):
        """Advance the clock without showing frames.

        Args:
            duration_sec (float): Time to wait in seconds.
        """
        self.time_sec += duration_sec
        if self.window is not None and self.window.recordFrameIntervals:
            self.waits_while_timing_frames += 1

    def add_action(self, *action):
        """Record an action after closing the current stretch of frames.

        Args:
            *action: JSON-compatible description of the action.
        """
        self.close_frames()
        self.actions.append(list(action))

    def close_frames(self):
        """Store the frames shown since the last action as a count and a hash."""
        if self.frame_count:
            self.actions.append(["frames", self.frame_count, self.frame_hash.hexdigest()])
        self.frame_hash = None
        self.frame_count = 0


class FakeClock:
    """PsychoPy clock that starts at the simulated time of its creation."""

    def __init__(self, rig):
        """Start the clock.

        Args:
            rig (SimulatedRig): Rig that owns the simulated time.
        """
        self.rig = rig
        self.start_sec = rig.time_sec

    def getTime(self):
        """Return the seconds since the clock was created.

        Returns:
            float: Elapsed simulated time in seconds.
        """
        elapsed_sec = self.rig.time_sec - self.start_sec
        return elapsed_sec


class FakeMonitor:
    """PsychoPy monitor that keeps its settings."""

    def __init__(self, name, width):
        """Keep the monitor name and width.

        Args:
            name (str): Monitor name.
            width (float): Screen width in cm.
        """
        self.settings = {"name": name, "width": width}

    def setSizePix(self, size):
        """Keep the screen size.

        Args:
            size (list): Width and height in pixels.
        """
        self.settings["size"] = list(size)

    def setDistance(self, distance_cm):
        """Keep the viewing distance.

        Args:
            distance_cm (float): Distance in cm.
        """
        self.settings["distance"] = distance_cm


class FakeWindow:
    """PsychoPy window whose flips advance the simulated clock."""

    def __init__(self, rig, monitor, **settings):
        """Open the window and record how it looks.

        Args:
            rig (SimulatedRig): Rig that records the frames.
            monitor (FakeMonitor): Monitor the window is shown on.
            **settings: Window settings such as colour, units and screen.
        """
        self.rig = rig
        self.nDroppedFrames = 0
        self.recordFrameIntervals = False
        self.frameIntervals = []
        rig.window = self
        rig.add_action("window", dict(sorted(settings.items())), monitor.settings)

    def flip(self):
        """Show one frame."""
        self.rig.flip()

    def close(self):
        """Record that the window closed."""
        self.rig.add_action("window closed")


class FakeCircle:
    """PsychoPy circle that reports everything that changes how it looks when drawn."""

    def __init__(self, rig, win, radius, fillColor, units, pos=(0, 0)):
        """Create the circle.

        Args:
            rig (SimulatedRig): Rig that records the drawing.
            win (FakeWindow): Window the circle belongs to.
            radius (float): Radius in ``units``.
            fillColor (str): Fill colour.
            units (str): Unit of position and radius.
            pos (tuple): Centre position in ``units``.
        """
        self.rig = rig
        self.radius = radius
        self.fillColor = fillColor
        self.units = units
        self.pos = pos

    def draw(self):
        """Add the circle to the next frame."""
        position = [round(float(value), TIME_DECIMALS) for value in self.pos]
        radius = round(float(self.radius), TIME_DECIMALS)
        self.rig.add_draw(("circle", position, radius, self.fillColor, self.units))


class FakeDialog:
    """PsychoPy dialog that is accepted without changes."""

    def __init__(self, values, title, sortKeys=True, fixed=None):
        """Accept the dialog.

        Args:
            values (dict): Values shown in the dialog.
            title (str): Dialog title.
            sortKeys (bool): Whether PsychoPy would sort the fields.
            fixed (list): Fields that cannot be edited.
        """
        self.OK = True


class FakePin:
    """Arduino pin that records every write."""

    def __init__(self, rig, name):
        """Keep the pin name.

        Args:
            rig (SimulatedRig): Rig that records the writes.
            name (str): Pin as requested from the Arduino, e.g. ``d:11:o``.
        """
        self.rig = rig
        self.name = name

    def write(self, value):
        """Set the pin level.

        Args:
            value (int): New pin level.
        """
        self.rig.add_action("pin", self.name, value, round(self.rig.time_sec, TIME_DECIMALS))


class FakeArduino:
    """Arduino that hands out recording pins."""

    def __init__(self, rig, port):
        """Open the fake board.

        Args:
            rig (SimulatedRig): Rig that records the pins.
            port (str): Serial port name.
        """
        self.rig = rig

    def get_pin(self, name):
        """Return one pin.

        Args:
            name (str): Pin name, e.g. ``d:11:o``.

        Returns:
            FakePin: Recording pin.
        """
        pin = FakePin(self.rig, name)
        return pin

    def exit(self):
        """Record that the board was released."""
        self.rig.add_action("board released")


def convert_cm_to_pix(length_cm, monitor):
    """Stand in for PsychoPy's unit conversion, which the runner only calls as a check.

    Args:
        length_cm (float): Length in cm.
        monitor (FakeMonitor): Monitor used for the conversion.

    Returns:
        float: The same number.
    """
    return length_cm


def build_fake_modules(rig):
    """Build the PsychoPy and pyfirmata modules used by the runner, connected to a rig.

    Args:
        rig (SimulatedRig): Rig that records what happens.

    Returns:
        dict: Module name to fake module, for ``sys.modules``.
    """
    core = types.SimpleNamespace(Clock=partial(FakeClock, rig), wait=rig.wait)
    monitors = types.SimpleNamespace(Monitor=FakeMonitor)
    tools = types.SimpleNamespace(monitorunittools=types.SimpleNamespace(cm2pix=convert_cm_to_pix))
    visual = types.SimpleNamespace(Window=partial(FakeWindow, rig), Circle=partial(FakeCircle, rig))
    gui = types.SimpleNamespace(DlgFromDict=FakeDialog)
    psychopy = types.SimpleNamespace(core=core, monitors=monitors, tools=tools, visual=visual, gui=gui)
    fake_modules = {
        "psychopy": psychopy,
        "psychopy.core": core,
        "psychopy.monitors": monitors,
        "psychopy.tools": tools,
        "psychopy.visual": visual,
        "psychopy.gui": gui,
        "pyfirmata": types.SimpleNamespace(Arduino=partial(FakeArduino, rig)),
    }
    return fake_modules
