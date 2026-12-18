"""Fields of the dots GUI: where each one is shown, what it is called and what it means.

The keys are the parameter names in the metadata CSV. They are the same for all protocols, but not
every protocol has every field.
"""

SECTION_FISH = "fish"
SECTION_ORIENTATION = "orientation"
SECTION_RESPONSES = "responses"
SECTION_MICROSCOPE = "microscope"
SECTION_MORE = "more"

# Order of work at the rig. Fields that are not listed here are shown under "More settings"
FIELD_SECTIONS = {
    SECTION_FISH: (
        ("metadata", "fish_ID"),
        ("metadata", "session"),
        ("metadata", "fish_birth"),
        ("metadata", "fish_age_dpf"),
        ("metadata", "genotype"),
        ("metadata", "size"),
        ("metadata", "experiment_name"),
        ("metadata", "experimenter"),
        ("metadata", "time_embedding"),
        ("metadata", "embedding_comments"),
        ("metadata", "general_comments"),
    ),
    SECTION_ORIENTATION: (("metadata", "fish_orientation"),),
    SECTION_RESPONSES: (
        ("metadata", "respond_to_bouts"),
        ("metadata", "respond_to_omr"),
        ("metadata", "respond_to_vibrations"),
    ),
    SECTION_MICROSCOPE: (
        ("functional_params", "n_frames"),
        ("stimuli_params", "pre_stim_pause_sec"),
        ("functional_params", "n_slices"),
        ("stimuli_params", "post_stim_pause_sec"),
        ("functional_params", "step_size"),
        ("stimuli_params", "inter_block_pause_sec"),
        ("functional_params", "AOM_mW"),
        ("stimuli_params", "n_rep_stim"),
    ),
}
# Label and input pairs next to each other in every section
SECTION_COLUMNS = {
    SECTION_FISH: 2,
    SECTION_ORIENTATION: 1,
    SECTION_RESPONSES: 1,
    SECTION_MICROSCOPE: 2,
    SECTION_MORE: 4,
}
FIELD_GROUP_NAMES = ("metadata", "functional_params", "stimuli_params")
FISH_ORIENTATIONS = ("bottom-left", "top-right")

# Computed from other fields. The age is shown but cannot be edited; the other two are shown as text
DERIVED_METADATA_FIELDS = {"fish_age_dpf"}
DERIVED_FUNCTIONAL_FIELDS = {"n_volumes", "framerate"}


FIELD_HELP_TEXT = {
    "metadata": {
        "experiment_name": "Experiment label used in metadata and output naming.",
        "experimenter": "Name or initials of the person running the session.",
        "experiment_date": "Run timestamp; leave empty to auto-fill at preview/run time.",
        "fish_ID": "Animal identifier written to run metadata.",
        "session": "Integer imaging session number for this fish; session 2+ adds an r-session suffix to output files.",
        "fish_birth": "Birth date used to compute fish age (YYYY-MM-DD).",
        "fish_age_dpf": "Age in days post fertilization; auto-computed from fish_birth.",
        "genotype": "Genotype string stored with run metadata.",
        "size": "Free-text size descriptor for the fish.",
        "time_embedding": "Optional embedding timestamp or code.",
        "fish_orientation": "Orientation of the fish in the field of view.",
        "respond_to_omr": "Behavior note indicating OMR response.",
        "respond_to_vibrations": "Behavior note indicating vibration response.",
        "respond_to_bouts": "Behavior note indicating spontaneous bout response.",
        "embedding_comments": "Optional notes about embedding quality or issues.",
        "projector_LED_current": "Projector LED current setting used during acquisition.",
        "projector_power": "Projector power setting used during acquisition.",
        "general_comments": "Additional free-text notes for this run.",
    },
    "functional_params": {
        "mode": "Microscope acquisition mode for this run.",
        "n_frames": "Frames per volume acquisition cycle.",
        "n_slices": "Slices per volume acquisition cycle.",
        "n_volumes": "Derived total acquisition volumes for the planned run.",
        "step_size": "Z-step size between slices.",
        "framerate": "Derived acquisition volume rate in Hz.",
        "AOM_mW": "Laser power (mW) used for AOM.",
        "ETL_start": "Initial ETL offset or focal setting.",
        "pump_speed": "Perfusion pump speed setting.",
        "volume_flyback": "Flyback setting applied between volumes.",
        "frame_flyback": "Flyback setting applied between frames.",
        "motion_correction": "Whether online motion correction is enabled.",
    },
    "stimuli_params": {
        "pre_stim_resting_sec": "Initial resting period before the first stimulus.",
        "pre_stim_pause_sec": "Pause before each stimulus trial.",
        "post_stim_pause_sec": "Pause after each stimulus trial.",
        "inter_block_pause_sec": "Pause inserted between blocks.",
        "n_trials_per_block": "Number of trials included in each block.",
        "n_rep_stim": "How many repetitions per stimulus entry.",
        "max_n_dots": "Maximum number of dots allowed in selected stimuli.",
        "dot_radius_cm": "Dot radius in centimeters when fixed radius mode is used.",
    },
}

FIELD_DISPLAY_LABELS = {
    "metadata": {
        "experiment_name": "Experiment name",
        "experimenter": "Experimenter",
        "experiment_date": "Experiment date",
        "fish_ID": "Fish ID",
        "session": "Session",
        "fish_birth": "Fish birth date",
        "fish_age_dpf": "Fish age (dpf)",
        "genotype": "Genotype",
        "size": "Fish size",
        "time_embedding": "Embedding time",
        "fish_orientation": "Fish orientation",
        "respond_to_omr": "Responds to OMR",
        "respond_to_vibrations": "Responds to vibrations",
        "respond_to_bouts": "Responds to bouts",
        "embedding_comments": "Embedding comments",
        "projector_LED_current": "Projector LED current",
        "projector_power": "Projector power",
        "general_comments": "General comments",
    },
    "functional_params": {
        "mode": "Acquisition mode",
        "n_frames": "Frames / plane",
        "n_slices": "Number of planes",
        "n_volumes": "Volume count",
        "step_size": "Step size (um)",
        "framerate": "Volume rate (Hz)",
        "AOM_mW": "AOM power (mW)",
        "ETL_start": "ETL start",
        "pump_speed": "Pump speed",
        "volume_flyback": "Volume flyback",
        "frame_flyback": "Frame flyback",
        "motion_correction": "Motion correction",
    },
    "stimuli_params": {
        "pre_stim_resting_sec": "Pre-stim rest (s)",
        "pre_stim_pause_sec": "Pre-stim pause (s)",
        "post_stim_pause_sec": "Post-stim pause (s)",
        "inter_block_pause_sec": "Inter-block pause (s)",
        "n_trials_per_block": "Stimuli / block",
        "n_rep_stim": "Stimuli repetitions",
        "max_n_dots": "Max number of dots",
        "dot_radius_cm": "Dot radius (cm)",
    },
}


def sort_fields_into_sections(defaults):
    """Decide in which section every field of a protocol is shown.

    Args:
        defaults (dict): Field group to default values, from `dots_protocol.get_mode_defaults`.

    Returns:
        dict: Section to a list of (group, field). Every editable field is in exactly one section.
    """
    remaining_fields = [
        (group, field)
        for group in FIELD_GROUP_NAMES
        for field in defaults[group]
        if not (group == "functional_params" and field in DERIVED_FUNCTIONAL_FIELDS)
    ]
    fields_by_section = {}
    for section, listed_fields in FIELD_SECTIONS.items():
        fields_by_section[section] = [field for field in listed_fields if field in remaining_fields]
        remaining_fields = [field for field in remaining_fields if field not in listed_fields]
    fields_by_section[SECTION_MORE] = remaining_fields
    return fields_by_section
