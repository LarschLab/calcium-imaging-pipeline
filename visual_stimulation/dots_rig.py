"""Projector and trigger pins of the dots experiment, and a mock version of both.

`Projector` shows stimuli with PsychoPy. `HardwareRig` adds the trigger pins on an Arduino. `MockRig` has
the same methods but only advances a clock. The order of events is decided in `dots_runner.py`.
"""

from dots_defaults import TRIGGER_PULSE_SEC
from dots_protocol import FPS, STIMULUS_MEDIA_CSV, STIMULUS_MEDIA_VIDEO

LOOM_START_RADIUS_CM = 0.1  # stimulus files mark the start of a loom with this dot radius
DEFAULT_DOT_RADIUS_CM = 0.2
DOT_COLOR = "black"
RADIUS_MODE_PER_FRAME = "per_frame"


class StopRequested(Exception):
    """The operator asked to stop the experiment."""


def never_stop():
    """Stand in for a stop button when there is none.

    Returns:
        bool: Always False.
    """
    return False


class Projector:
    """PsychoPy window on the projector that shows blank frames and stimuli."""

    def __init__(self, runtime, n_dots, fish_orientation, should_stop=never_stop):
        """Open the window.

        Args:
            runtime (dict): Rig settings with the monitor and window values.
            n_dots (int): Highest number of dots in a stimulus.
            fish_orientation (str): ``bottom-left`` or ``top-right``.
            should_stop (callable): Checked before every frame; must return at once.
        """
        from psychopy import core, visual  # only on the rig: tests run without PsychoPy

        self.visual = visual
        self.should_stop = should_stop
        self.is_rotated = fish_orientation.lower() == "bottom-left"
        self.win = open_window(runtime)
        try:
            self.dots = [
                visual.Circle(win=self.win, radius=DEFAULT_DOT_RADIUS_CM, fillColor=DOT_COLOR, pos=[0, 0], units="cm")
                for _ in range(n_dots)
            ]
        except Exception:
            self.win.close()
            raise
        self.clock = core.Clock()

    def get_time(self):
        """Return the time since the rig was opened.

        Returns:
            float: Time in seconds.
        """
        time_sec = self.clock.getTime()
        return time_sec

    def _show_frame(self):
        """Show the drawn frame, unless the operator asked to stop.

        Raises:
            StopRequested: If the operator asked to stop.
        """
        if self.should_stop():
            raise StopRequested
        self.win.flip()

    def show_blank(self, duration_sec, task=None):
        """Show the empty background.

        Args:
            duration_sec (float): Time to show it in seconds.
            task (callable): Optional work to do right after the first blank frame. Its time is
                taken off the remaining frames, so the total stays the same.
        """
        frame_count = int(round(FPS * float(duration_sec), 1))
        if task is not None and frame_count > 0:
            self._show_frame()
            task_start_sec = self.get_time()
            task()
            missed_frames = int((self.get_time() - task_start_sec) * FPS)
            frame_count -= 1 + missed_frames
        for _ in range(frame_count):
            self._show_frame()

    def show_stimulus(self, stimulus, radius_mode, fixed_radius_cm, on_loom_start=None):
        """Show one stimulus from its first to its last frame.

        Args:
            stimulus (StimulusSpec): Dots from a CSV, or a video.
            radius_mode (str): ``per_frame`` to use the radii in the file, else ``fixed_radius_cm``.
            fixed_radius_cm (float): Dot radius when the file's radii are not used.
            on_loom_start (callable): Called with the frame number at a loom start, or None.

        Raises:
            ValueError: If the stimulus is neither a CSV nor a video.
        """
        if stimulus.media_type == STIMULUS_MEDIA_VIDEO:
            self._show_video(stimulus.path)
        elif stimulus.media_type == STIMULUS_MEDIA_CSV and stimulus.data_frame is not None:
            self._show_dots(stimulus, radius_mode, fixed_radius_cm, on_loom_start)
        else:
            raise ValueError(f"Unsupported stimulus media type for {stimulus.path}: {stimulus.media_type}")

    def _show_video(self, video_path):
        """Play a video once.

        Args:
            video_path (Path): MP4 file.
        """
        movie = self.visual.MovieStim(self.win, filename=str(video_path), units="pix", loop=False)
        while not movie.isFinished:
            movie.draw()
            self._show_frame()

    def _show_dots(self, stimulus, radius_mode, fixed_radius_cm, on_loom_start):
        """Draw the dots of a CSV stimulus, one row per frame.

        Args:
            stimulus (StimulusSpec): Stimulus with its table of positions.
            radius_mode (str): ``per_frame`` to use the radii in the file.
            fixed_radius_cm (float): Dot radius when the file's radii are not used.
            on_loom_start (callable): Called with the frame number at a loom start, or None.
        """
        table = stimulus.data_frame
        for frame in range(len(table)):
            for dot_index, dot in enumerate(self.dots[: stimulus.n_dots]):
                x_cm = table[f"dot{dot_index}_x"][frame]
                y_cm = table[f"dot{dot_index}_y"][frame]
                radius_column = f"dot{dot_index}_radius"
                radius_cm = table[radius_column][frame] if radius_column in table.columns else fixed_radius_cm
                if on_loom_start is not None and radius_cm == LOOM_START_RADIUS_CM:
                    on_loom_start(frame)
                dot.radius = radius_cm if radius_mode == RADIUS_MODE_PER_FRAME else fixed_radius_cm
                # A fish facing the other way sees the stimulus turned by 180 degrees
                dot.pos = (-x_cm, -y_cm) if self.is_rotated else (x_cm, y_cm)
                dot.draw()
            self._show_frame()

    def close(self):
        """Close the window."""
        self.win.close()


class HardwareRig(Projector):
    """Projector and trigger pins on the Arduino."""

    def __init__(self, plan, should_stop=never_stop):
        """Open the Arduino, then the window, so a missing Arduino never opens a window.

        Args:
            plan (DotsRunPlan): Plan with the rig settings in ``runtime``.
            should_stop (callable): Checked before every frame; must return at once.

        Raises:
            RuntimeError: If the Arduino cannot be opened.
        """
        from psychopy import core  # only on the rig

        self.wait = core.wait
        self.trigger_pulse_sec = float(plan.runtime.get("trigger_pulse_sec", TRIGGER_PULSE_SEC))
        self.board, self.pin_acq, self.pin_aux = open_trigger_pins(plan.runtime)
        try:
            n_dots = int(plan.stimuli_params["max_n_dots"])
            super().__init__(plan.runtime, n_dots, str(plan.metadata.get("fish_orientation", "")), should_stop)
        except Exception:
            release_board(self.board)
            raise

    def pulse_acquisition(self):
        """Send one trigger pulse to ScanImage."""
        self._pulse(self.pin_acq)

    def pulse_aux(self):
        """Send one pulse on the stimulus marker pin."""
        self._pulse(self.pin_aux)

    def _pulse(self, pin):
        """Pulse a pin. No frames are shown meanwhile, so this gap does not count as a late frame.

        Args:
            pin (pyfirmata.Pin): Pin to pulse.
        """
        self.win.recordFrameIntervals = False
        pulse_pin(pin, self.trigger_pulse_sec, self.wait)
        self.win.recordFrameIntervals = True

    def set_aux(self, level):
        """Set the stimulus marker pin.

        Args:
            level (int): 1 while a stimulus is shown, else 0.
        """
        self.pin_aux.write(level)

    def set_pins_low(self):
        """Set both trigger pins low, for a run that ended early."""
        self.pin_acq.write(0)
        self.pin_aux.write(0)

    def get_dropped_frames(self):
        """Return how many frames came late since the first trigger.

        Returns:
            int: Frames that took more than 1.2 times the measured frame time (PsychoPy's limit).
        """
        return self.win.nDroppedFrames

    def get_frame_intervals(self):
        """Return the time between frames since the first trigger.

        Returns:
            list[float]: Intervals in seconds, without the gaps during trigger pulses.
        """
        return self.win.frameIntervals

    def close(self):
        """Close the window and release the Arduino."""
        super().close()
        release_board(self.board)


class MockRig:
    """Stand-in for the rig that only advances a clock, so a run takes no time."""

    def __init__(self, should_stop=never_stop):
        """Start the clock at zero.

        Args:
            should_stop (callable): Checked before every pause and stimulus.
        """
        self.time_sec = 0.0
        self.should_stop = should_stop

    def _check_stop(self):
        """Stop if the operator asked to.

        Raises:
            StopRequested: If the operator asked to stop.
        """
        if self.should_stop():
            raise StopRequested

    def get_time(self):
        """Return the simulated time.

        Returns:
            float: Time in seconds.
        """
        return self.time_sec

    def pulse_acquisition(self):
        """Do nothing: a mock run sends no trigger."""

    def pulse_aux(self):
        """Do nothing: a mock run sends no pulse."""

    def set_aux(self, level):
        """Do nothing: a mock run has no pins.

        Args:
            level (int): Pin level.
        """

    def set_pins_low(self):
        """Do nothing: a mock run has no pins."""

    def show_blank(self, duration_sec, task=None):
        """Advance the clock.

        Args:
            duration_sec (float): Time to advance in seconds.
            task (callable): Optional work to do at the start.
        """
        self._check_stop()
        if task is not None:
            task()
        self.time_sec += float(duration_sec)

    def show_stimulus(self, stimulus, radius_mode, fixed_radius_cm, on_loom_start=None):
        """Advance the clock by one stimulus and report only its first loom start.

        Args:
            stimulus (StimulusSpec): Stimulus with its planned duration.
            radius_mode (str): Not used.
            fixed_radius_cm (float): Not used.
            on_loom_start (callable): Called with the frame number at the loom start, or None.
        """
        self._check_stop()
        start_sec = self.time_sec
        loom_frame = find_loom_start(stimulus) if on_loom_start is not None else None
        if loom_frame is not None:
            self.time_sec = start_sec + loom_frame / FPS
            on_loom_start(loom_frame)
        self.time_sec = start_sec + stimulus.duration_sec

    def get_dropped_frames(self):
        """Return nothing: a mock run shows no frames.

        Returns:
            None: Always.
        """

    def get_frame_intervals(self):
        """Return nothing: a mock run shows no frames.

        Returns:
            list: Always empty.
        """
        return []

    def close(self):
        """Do nothing: a mock run opened nothing."""


def find_loom_start(stimulus):
    """Find the first frame that marks the start of a loom.

    Args:
        stimulus (StimulusSpec): Stimulus to search.

    Returns:
        int | None: Frame number, or None for a video or a stimulus without loom.
    """
    if stimulus.data_frame is None:
        return None
    radius_columns = [f"dot{dot_index}_radius" for dot_index in range(stimulus.n_dots)]
    radii = stimulus.data_frame.reindex(columns=radius_columns)
    is_loom_start = (radii == LOOM_START_RADIUS_CM).any(axis=1)
    first_frame = int(is_loom_start.to_numpy().argmax()) if is_loom_start.any() else None
    return first_frame


def open_window(runtime):
    """Open the full-screen PsychoPy window on the projector.

    Args:
        runtime (dict): Rig settings with the monitor and window values.

    Returns:
        psychopy.visual.Window: Open window.
    """
    from psychopy import monitors, tools, visual  # only on the rig

    monitor = monitors.Monitor(runtime["monitor_name"], width=float(runtime["monitor_width_cm"]))
    monitor.setSizePix(runtime["pixels_monitor"])
    monitor.setDistance(float(runtime["monitor_distance_cm"]))
    tools.monitorunittools.cm2pix(1, monitor)  # fails here, before the first trigger, if the monitor is not set up
    win = visual.Window(
        size=runtime["pixels_monitor"],
        color=runtime["window_color"],
        units="pix",
        monitor=monitor,
        screen=int(runtime["screen"]),
        fullscr=bool(runtime["fullscr"]),
    )
    return win


def open_trigger_pins(runtime):
    """Open the Arduino and set both trigger pins low.

    Args:
        runtime (dict): Rig settings with ``arduino_port``, ``acq_trigger_pin`` and ``aux_trigger_pin``.

    Returns:
        tuple: Arduino board, acquisition pin and stimulus marker pin.

    Raises:
        RuntimeError: If the port or a pin cannot be used.
    """
    from pyfirmata import Arduino  # only on the rig

    port = str(runtime["arduino_port"])
    board = None
    try:
        board = Arduino(port)
        pin_acq = board.get_pin(f'd:{int(runtime["acq_trigger_pin"])}:o')
        pin_aux = board.get_pin(f'd:{int(runtime["aux_trigger_pin"])}:o')
        pin_acq.write(0)
        pin_aux.write(0)
    except Exception as error:
        if board is not None:
            release_board(board)
        raise RuntimeError(
            f"Could not open Arduino trigger port {port}. The experiment was not started; "
            "check that the device is connected, not already open in another program, "
            "and that this user has permission to access the port."
        ) from error
    return board, pin_acq, pin_aux


def release_board(board):
    """Release the Arduino. A failure here must not hide how the run ended.

    Args:
        board (pyfirmata.Arduino): Board to release.
    """
    try:
        board.exit()
    except Exception as error:
        print(f"Warning: the Arduino was not released: {error}")


def pulse_pin(pin, duration_sec, wait):
    """Set a pin high for a short time.

    Args:
        pin (pyfirmata.Pin): Pin to pulse.
        duration_sec (float): Pulse duration in seconds.
        wait (callable): Function that waits a number of seconds.
    """
    pin.write(1)
    wait(float(duration_sec))
    pin.write(0)
