"""Name, save and copy the files of one stimulus run.

A run is first saved on the rig PC, so a lost network connection cannot lose it, and copied to the
fish's metadata folder when it has ended. Files of another run are never overwritten, and local
files are never deleted.
"""

from __future__ import annotations  # the rig runs an older Python, which cannot read `int | None`

import datetime
import hashlib
import json
import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd

LOCAL_RUNS_DIR = Path.home() / ".calcium_imaging_pipeline" / "runs"
INCOMPLETE_RUNS_FOLDER = "incomplete_runs"  # created by `utils.init_experiment_tree`
RECORD_FILE_NAME = "run.json"
METADATA_ARTIFACT = "metadata"
# Metadata goes last: once it is there, the whole run has been copied
RUN_ARTIFACTS = (
    "experiment_log",
    "block_log",
    "trial_sequence",
    "planned_blocks",
    "planned_schedule",
    METADATA_ARTIFACT,
)

STATUS_RUNNING = "running"
STATUS_COMPLETE = "complete"
STATUS_STOPPED = "stopped"
STATUS_CRASHED = "crashed"
STATUS_NOT_STARTED = "not started"  # failed before the first trigger, so there is nothing to keep

START_TIME_FORMAT = "%Y-%m-%d-%H%M"
START_TIME_WITH_SECONDS_FORMAT = "%Y-%m-%d-%H%M%S"
# A run that has not ended this long after its planned end is taken to be dead
RUN_END_MARGIN_SEC = 300


@dataclass
class RunRecord:
    """Where the files of one run are, and how far the run and its copy got.

    Attributes:
        stem: Start of every file name of the run, e.g. ``2026-12-17-1430_fL500_f01_r2``.
        local_dir: Folder of the run on the rig PC.
        meta_dir: Metadata folder of the fish on the data drive.
        latest_end: Time after which the run cannot be running any more, in ISO format.
        status: One of the ``STATUS_`` values.
        published_dir: Folder the run was copied to, or None.
        published_metadata_hash: SHA-256 of the metadata file as last copied, or None.
        n_dropped_frames: Frames that came late, or None for a mock run.
        warnings: Problems during the run that the operator should know about.
        error: What ended the run early, or None.
    """

    stem: str
    local_dir: Path
    meta_dir: Path
    latest_end: str
    status: str = STATUS_RUNNING
    published_dir: Path | None = None
    published_metadata_hash: str | None = None
    n_dropped_frames: int | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def build_run_stem(start_time, metadata, time_format=START_TIME_FORMAT):
    """Build the start of every file name of a run.

    Args:
        start_time (datetime.datetime): Start of the run.
        metadata (dict): Run metadata with ``fish_ID`` and ``session``.
        time_format (str): Format of the start time.

    Returns:
        str: File name stem. Sessions after the first end in ``_r<session>``.
    """
    stem = f"{start_time.strftime(time_format)}_f{metadata['fish_ID']}"
    session = int(metadata.get("session", 1))
    if session > 1:
        stem = f"{stem}_r{session}"
    return stem


def get_artifact_path(folder, stem, artifact):
    """Return the path of one CSV of a run.

    Args:
        folder (Path): Folder of the run.
        stem (str): File name stem of the run.
        artifact (str): One of ``RUN_ARTIFACTS``.

    Returns:
        Path: Path of the CSV.
    """
    artifact_path = folder / f"{stem}_{artifact}.csv"
    return artifact_path


def reserve_run(local_root, meta_dir, metadata, start_time, planned_duration_sec):
    """Give a run a name that no other run has, and create its local folder.

    Args:
        local_root (Path): Folder with all local runs.
        meta_dir (Path): Metadata folder of the fish on the data drive.
        metadata (dict): Run metadata with ``fish_ID`` and ``session``.
        start_time (datetime.datetime): Start of the run.
        planned_duration_sec (float): Planned duration of the run.

    Returns:
        RunRecord: Saved record of the new run.

    Raises:
        FileExistsError: If the name is taken even with seconds in it.
    """
    latest_end = start_time + datetime.timedelta(seconds=planned_duration_sec + RUN_END_MARGIN_SEC)
    for time_format in (START_TIME_FORMAT, START_TIME_WITH_SECONDS_FORMAT):
        stem = build_run_stem(start_time, metadata, time_format)
        if _is_stem_used(stem, meta_dir):
            continue
        local_dir = local_root / stem
        try:
            local_dir.mkdir(parents=True)
        except FileExistsError:
            continue
        record = RunRecord(stem, local_dir, meta_dir, latest_end.isoformat(timespec="seconds"))
        save_record(record)
        return record
    raise FileExistsError(f"A run named {stem} already exists. The experiment was not started; try again.")


def _is_stem_used(stem, meta_dir):
    """Check whether the data drive already has files of a run with this name.

    Args:
        stem (str): File name stem of the run.
        meta_dir (Path): Metadata folder of the fish on the data drive.

    Returns:
        bool: True if any file of such a run exists.
    """
    folders = (meta_dir, meta_dir / INCOMPLETE_RUNS_FOLDER)
    is_used = any(
        get_artifact_path(folder, stem, artifact).exists() for folder in folders for artifact in RUN_ARTIFACTS
    )
    return is_used


def replace_file(path, write_content):
    """Write a file in a single step, so a crash leaves either the old or the new version.

    Args:
        path (Path): File to create or replace.
        write_content (callable): Function that writes the content to an open text file.
    """
    part_path = path.with_name(f"{path.name}.part")
    with part_path.open("w", encoding="utf-8", newline="") as part_file:
        write_content(part_file)
        part_file.flush()
        os.fsync(part_file.fileno())
    os.replace(part_path, path)


def save_table(table, path):
    """Save a table as CSV in a single step.

    Args:
        table (pandas.DataFrame): Table to save, without its index.
        path (Path): CSV to create or replace.
    """

    def write_csv(csv_file):
        """Write the table to an open file.

        Args:
            csv_file (io.TextIOBase): Open text file.
        """
        table.to_csv(csv_file, index=False)

    replace_file(path, write_csv)


def save_record(record):
    """Save the record of a run in its local folder.

    Args:
        record (RunRecord): Record to save.
    """

    def write_json(json_file):
        """Write the record to an open file.

        Args:
            json_file (io.TextIOBase): Open text file.
        """
        json.dump(asdict(record), json_file, indent=2, default=str)

    replace_file(record.local_dir / RECORD_FILE_NAME, write_json)


def load_record(local_dir):
    """Load the record of a run from its local folder.

    Args:
        local_dir (Path): Local folder of the run.

    Returns:
        RunRecord: Record of the run.
    """
    values = json.loads((local_dir / RECORD_FILE_NAME).read_text(encoding="utf-8"))
    values["local_dir"] = local_dir
    values["meta_dir"] = Path(values["meta_dir"])
    values["published_dir"] = Path(values["published_dir"]) if values["published_dir"] else None
    record = RunRecord(**values)
    return record


def update_local_metadata(record, new_values, removed_names=()):
    """Change, add or remove parameters in the local metadata CSV of a run.

    Args:
        record (RunRecord): Run to update.
        new_values (dict): Parameter name to value. New parameters are added at the end.
        removed_names (Sequence[str]): Parameters to remove. Names that are not in the file are ignored.
    """
    metadata_path = get_artifact_path(record.local_dir, record.stem, METADATA_ARTIFACT)
    # Read as text, so untouched values are written back exactly as they were
    table = pd.read_csv(metadata_path, dtype=str, keep_default_na=False)
    rows = list(table.itertuples(index=False, name=None))
    updated_rows = [(name, new_values.get(name, value)) for name, value in rows if name not in removed_names]
    known_names = {name for name, _ in rows}
    updated_rows += [(name, value) for name, value in new_values.items() if name not in known_names]
    save_table(pd.DataFrame(updated_rows, columns=table.columns), metadata_path)


def finish_run(record, status):
    """Mark a run as ended in its record and its metadata.

    Args:
        record (RunRecord): Run that ended; its status is changed.
        status (str): ``STATUS_COMPLETE``, ``STATUS_STOPPED`` or ``STATUS_CRASHED``.
    """
    record.status = status
    new_values = {"run_status": status}
    if record.n_dropped_frames is not None:
        new_values["n_dropped_frames"] = record.n_dropped_frames
    update_local_metadata(record, new_values)
    save_record(record)


def has_started(record):
    """Check whether a run got as far as saving its plan, which happens before the first trigger.

    Args:
        record (RunRecord): Run to check.

    Returns:
        bool: True if there is something to keep.
    """
    is_started = get_artifact_path(record.local_dir, record.stem, METADATA_ARTIFACT).exists()
    return is_started


def close_dead_run(record):
    """Mark a run whose process died as ended.

    Args:
        record (RunRecord): Run still marked as running; its status is changed.
    """
    if has_started(record):
        finish_run(record, STATUS_CRASHED)
    else:
        record.status = STATUS_NOT_STARTED
        save_record(record)


def publish_run(record):
    """Copy a run to the data drive, or bring its copied metadata up to date.

    Can be repeated after a failure: files that arrived are kept.

    Args:
        record (RunRecord): Ended run; its published folder is set.

    Raises:
        FileExistsError: If a different file with the same name exists.
        OSError: If the data drive cannot be reached.
    """
    if record.published_dir is None:
        finish_run(record, record.status)  # again, in case this PC could not save how the run ended
        is_complete = record.status == STATUS_COMPLETE
        target_dir = record.meta_dir if is_complete else record.meta_dir / INCOMPLETE_RUNS_FOLDER
        _copy_new_files(record, target_dir)
        record.published_dir = target_dir
    else:
        _replace_published_metadata(record)
    metadata_path = get_artifact_path(record.local_dir, record.stem, METADATA_ARTIFACT)
    record.published_metadata_hash = hash_file(metadata_path)
    save_record(record)


def try_to_publish(record):
    """Copy a run to the data drive, or bring it up to date there.

    Args:
        record (RunRecord): Ended run.

    Returns:
        str | None: Why it failed, for the operator, or None if all files are there.
    """
    try:
        publish_run(record)
    except OSError as error:
        print(f"Warning: {record.stem} was not copied to the data drive: {error}")
        return str(error)
    return None


def _copy_new_files(record, target_dir):
    """Copy the CSVs of a run to a folder without overwriting anything.

    Args:
        record (RunRecord): Run to copy.
        target_dir (Path): Existing folder on the data drive.

    Raises:
        FileExistsError: If a different file with the same name exists. Nothing is copied then.
    """
    missing_files = []
    for artifact in RUN_ARTIFACTS:
        source = get_artifact_path(record.local_dir, record.stem, artifact)
        target = get_artifact_path(target_dir, record.stem, artifact)
        if not source.exists():  # a run that was killed early has no event logs yet
            continue
        if not target.exists():
            missing_files.append((source, target))
        elif hash_file(source) != hash_file(target):
            raise FileExistsError(f"{target} already exists with other content. Nothing was copied.")
    for source, target in missing_files:
        # On Windows `os.rename` refuses an existing target, so a file that appears meanwhile is safe
        _copy_in_one_step(source, target, os.rename)


def _replace_published_metadata(record):
    """Replace the copied metadata of a run by the current local version.

    Args:
        record (RunRecord): Run that was copied before.

    Raises:
        FileExistsError: If the file on the data drive is not the one this run wrote.
    """
    source = get_artifact_path(record.local_dir, record.stem, METADATA_ARTIFACT)
    target = get_artifact_path(record.published_dir, record.stem, METADATA_ARTIFACT)
    target_hash = hash_file(target)
    if target_hash == hash_file(source):
        return
    if target_hash != record.published_metadata_hash:
        raise FileExistsError(f"{target} was changed by someone else. It was not replaced.")
    _copy_in_one_step(source, target, os.replace)


def _copy_in_one_step(source, target, move):
    """Copy a file so that the target name never holds half a file.

    Args:
        source (Path): File to copy.
        target (Path): New path.
        move (callable): ``os.rename`` for a new file, ``os.replace`` to replace a checked one.
    """
    part_path = target.with_name(f"{target.name}.part")
    shutil.copyfile(source, part_path)
    move(part_path, target)


def hash_file(path):
    """Compute the SHA-256 of a file.

    Args:
        path (Path): File to read.

    Returns:
        str: Hexadecimal hash.
    """
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    return file_hash


def may_be_running(record, now):
    """Check whether a run could still be running, for example after only the GUI was restarted.

    Args:
        record (RunRecord): Run to check.
        now (datetime.datetime): Current time.

    Returns:
        bool: True if the run never reported its end and is not past its latest end.
    """
    is_possible = record.status == STATUS_RUNNING and now < datetime.datetime.fromisoformat(record.latest_end)
    return is_possible


def find_unpublished_runs(local_root):
    """Find local runs that are not, or not fully, on the data drive.

    Args:
        local_root (Path): Folder with all local runs.

    Returns:
        list[RunRecord]: Runs to copy, oldest first. Check them with ``may_be_running``.
    """
    unpublished_runs = []
    for record_path in sorted(local_root.glob(f"*/{RECORD_FILE_NAME}")):
        try:
            record = load_record(record_path.parent)
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Warning: skipping unreadable run {record_path.parent}: {error}")
            continue
        if not has_started(record):
            continue
        metadata_path = get_artifact_path(record.local_dir, record.stem, METADATA_ARTIFACT)
        is_up_to_date = record.published_dir and record.published_metadata_hash == hash_file(metadata_path)
        if not is_up_to_date:
            unpublished_runs.append(record)
    return unpublished_runs


def recover_run(record):
    """Copy a run that was left behind on the rig PC.

    Args:
        record (RunRecord): Run from ``find_unpublished_runs``.

    Raises:
        OSError: If the run cannot be copied.
    """
    if record.status == STATUS_RUNNING:  # its process died before it could finish the run
        close_dead_run(record)
    publish_run(record)
