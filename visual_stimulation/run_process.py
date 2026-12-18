"""Run an experiment in its own process, and follow or stop it from the GUI.

The stimulus process never waits for the GUI. Threads are not used, because a thread shares
Python's interpreter lock with the stimulus loop. Progress messages may be lost; the result of a run
is always read from its files on this PC (see `run_files.py`).
"""

import multiprocessing
import queue

import dots_runner
import run_files

# Messages the GUI has not read yet. Further ones are dropped, so a frozen GUI cannot fill the memory
MAX_WAITING_MESSAGES = 100


class ProgressSender:
    """Send progress to the GUI without ever waiting for it."""

    def __init__(self, messages):
        """Keep the queue.

        Args:
            messages (multiprocessing.Queue): Queue read by the GUI.
        """
        self.messages = messages
        # Otherwise the process would wait at its end until the GUI has read everything
        self.messages.cancel_join_thread()

    def send(self, progress):
        """Send one message, or drop it if the GUI does not keep up.

        Args:
            progress (dict): Current state from `dots_runner.EventLog`.
        """
        try:
            self.messages.put_nowait(progress)
        except (queue.Full, OSError, ValueError):  # full, or the GUI is gone
            pass


class StopFlag:
    """Shared flag that the stimulus process can read before every frame.

    It is plain shared memory without a lock: with a lock, a GUI that dies while holding it would
    stop the experiment.
    """

    def __init__(self, context):
        """Create the flag.

        Args:
            context (multiprocessing.context.BaseContext): Context that starts the process.
        """
        self.value = context.RawValue("b", 0)

    def set(self):
        """Ask the stimulus process to stop."""
        self.value.value = 1

    def is_set(self):
        """Check whether a stop was requested.

        Returns:
            bool: True after ``set``.
        """
        is_stop_requested = bool(self.value.value)
        return is_stop_requested


def is_stop_requested_or_gui_gone(stop_flag):
    """Check whether a process that ends with the GUI should stop.

    ``daemon`` processes end with a GUI that closes normally, but not with one that crashes or is
    killed. Without this check such a process would keep the projector, and a restarted GUI would
    open a second window on it.

    Args:
        stop_flag (StopFlag): Set by the GUI to stop the process.

    Returns:
        bool: True after a stop request, or once the GUI's process has ended.
    """
    gui_process = multiprocessing.parent_process()  # None only outside a child process, as in tests
    is_gui_gone = gui_process is not None and not gui_process.is_alive()
    should_stop = stop_flag.is_set() or is_gui_gone
    return should_stop


def run_worker(plan, record, messages, stop_flag):
    """Present and save one experiment. This is what the stimulus process runs.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Queue for progress messages.
        stop_flag (StopFlag): Set by the GUI to stop the run.
    """
    sender = ProgressSender(messages)
    dots_runner.present_run(plan, record, should_stop=stop_flag.is_set, on_progress=sender.send)


def run_worker_without_progress(plan, record, messages, stop_flag):
    """Present and save one experiment without reporting to the GUI, to compare the timing.

    Args:
        plan (DotsRunPlan): What to show and when.
        record (run_files.RunRecord): Reserved run.
        messages (multiprocessing.Queue): Not used.
        stop_flag (StopFlag): Set by the GUI to stop the run.
    """
    messages.cancel_join_thread()
    dots_runner.present_run(plan, record, should_stop=stop_flag.is_set)


class StimulusProcess:
    """Process that uses the projector, seen from the GUI."""

    def __init__(self, worker, worker_args, ends_with_gui):
        """Prepare the process. Windows always starts processes with ``spawn``, so tests do too.

        Args:
            worker (callable): Function to run in the process. It gets ``worker_args``, then the queue
                for messages to the GUI and the stop flag.
            worker_args (tuple): First arguments of the worker.
            ends_with_gui (bool): Whether the process is ended when the GUI ends.
        """
        context = multiprocessing.get_context("spawn")
        self.latest_progress = None
        self.messages = context.Queue(maxsize=MAX_WAITING_MESSAGES)
        self.stop_flag = StopFlag(context)
        self.process = context.Process(
            target=worker, args=(*worker_args, self.messages, self.stop_flag), daemon=ends_with_gui
        )

    def start(self):
        """Start the process."""
        self.process.start()

    def is_running(self):
        """Check whether the process still runs.

        Returns:
            bool: True until the process has ended.
        """
        return self.process.is_alive()

    def request_stop(self):
        """Ask the process to stop at the next frame."""
        self.stop_flag.set()

    def read_progress(self):
        """Read all waiting messages.

        Returns:
            dict | None: Latest known state, or None before the first message.
        """
        while True:
            try:
                self.latest_progress = self.messages.get_nowait()
            except queue.Empty:
                break
        return self.latest_progress


class RunProcess(StimulusProcess):
    """One experiment in its own process."""

    def __init__(self, plan, record, worker=run_worker):
        """Prepare the process. The experiment goes on if the GUI ends.

        Args:
            plan (DotsRunPlan): What to show and when. The trial order is passed on as it is.
            record (run_files.RunRecord): Reserved run.
            worker (callable): Function to run in the process, with the arguments of ``run_worker``.
        """
        super().__init__(worker, (plan, record), ends_with_gui=False)
        self.record = record

    def finish(self):
        """Collect the result after the process has ended.

        Returns:
            run_files.RunRecord: Record as saved by the process. A run whose process died is
                marked as crashed here, also if this PC cannot save that, so the operator is always told.
        """
        self.process.join()
        record = run_files.load_record(self.record.local_dir)
        if record.status == run_files.STATUS_RUNNING:
            record.error = f"The stimulus process ended unexpectedly (exit code {self.process.exitcode})."
            try:
                run_files.close_dead_run(record)
            except OSError as error:
                record.warnings.append(f"The end of the run could not be saved on this PC: {error}")
        return record
