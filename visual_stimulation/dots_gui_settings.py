"""Settings of the dots GUI that are remembered between experiments, in a JSON file in the home folder."""

import json
from pathlib import Path

from dots_gui_fields import DERIVED_FUNCTIONAL_FIELDS

GUI_SETTINGS_PATH = Path.home() / ".calcium_imaging_pipeline" / "dots_gui_settings.json"
STIMULI_PARAMS_BY_MODE_KEY = "stimuli_params_by_mode"
FUNCTIONAL_PARAMS_BY_MODE_KEY = "functional_params_by_mode"
ANATOMY_KEY = "anatomy_params"
AUTO_BLOCK_FIELD_NAME = "n_trials_per_block"
AUTO_REST_FIELD_NAME = "pre_stim_resting_sec"
REMEMBERED_METADATA_FIELDS = (
    "experiment_name",
    "experimenter",
    "fish_ID",
    "session",
    "fish_birth",
    "fish_orientation",
    "genotype",
)
# These follow from the stimuli and the other settings, so an old value would be wrong
NEVER_REMEMBERED_FIELDS = {AUTO_BLOCK_FIELD_NAME, AUTO_REST_FIELD_NAME, *DERIVED_FUNCTIONAL_FIELDS}


def load_gui_settings(settings_path=GUI_SETTINGS_PATH):
    """Read the remembered settings.

    Args:
        settings_path (Path): JSON file.

    Returns:
        dict: Settings, empty if there are none or the file cannot be read.
    """
    try:
        with settings_path.open("r", encoding="utf-8") as settings_file:
            settings = json.load(settings_file)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return settings if isinstance(settings, dict) else {}


def save_gui_settings(settings, settings_path=GUI_SETTINGS_PATH):
    """Write the remembered settings.

    Args:
        settings (dict): Settings.
        settings_path (Path): JSON file.
    """
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    with settings_path.open("w", encoding="utf-8") as settings_file:
        json.dump(settings, settings_file, indent=2, sort_keys=True)


def get_dict(settings, key):
    """Read a group of settings. The file can be edited by hand, so the group may be something else.

    Args:
        settings (dict): Settings.
        key (str): Name of the group.

    Returns:
        dict: Copy of the group, empty if it is missing or not a dict.
    """
    group = settings.get(key)
    return dict(group) if isinstance(group, dict) else {}


def build_remembered_gui_settings(
    metadata, stimuli_dir, mode=None, stimuli_params=None, existing_settings=None, functional_params=None
):
    """Collect what is remembered for the next experiment.

    Args:
        metadata (dict): Fish and experiment.
        stimuli_dir (str): Folder with the stimuli.
        mode (str): Protocol the parameters belong to, or None.
        stimuli_params (dict): Pauses, repetitions and blocks, or None to keep the remembered ones.
        existing_settings (dict): Settings remembered before, also of other protocols, or None.
        functional_params (dict): Microscope settings, or None to keep the remembered ones.

    Returns:
        dict: New settings.
    """
    settings = dict(existing_settings) if isinstance(existing_settings, dict) else {}
    settings["metadata"] = {field: metadata[field] for field in REMEMBERED_METADATA_FIELDS if field in metadata}
    settings["stimuli_dir"] = stimuli_dir
    params_by_key = {
        STIMULI_PARAMS_BY_MODE_KEY: stimuli_params,
        FUNCTIONAL_PARAMS_BY_MODE_KEY: functional_params,
    }
    for key, params in params_by_key.items():
        if mode is None or params is None:
            continue
        remembered_params = {field: value for field, value in params.items() if field not in NEVER_REMEMBERED_FIELDS}
        settings[key] = {**get_dict(settings, key), mode: remembered_params}
    return settings
