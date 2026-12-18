"""Default parameters of the three dots protocols, and the settings of the rig.

The order of the metadata, functional and stimulus parameters is the order of the rows in the metadata CSV.
"""

from pathlib import Path

VISUAL_STIMULATION_DIR = Path(__file__).resolve().parent
DATA_PATH = Path(r"Z:\FAC\FBM\CIG\jlarsch\default\D2c\07_Data")
MOCK_OUTPUT_ROOT = VISUAL_STIMULATION_DIR.parent / "tmp" / "mock_runs"

PIXELS_MONITOR = [1280, 800]
MONITOR_NAME = "DLC_Projector"
MONITOR_WIDTH_CM = 15.2
MONITOR_DISTANCE_CM = 1
PROJECTOR_SCREEN = 1
WINDOW_COLOR = "red"
ARDUINO_PORT = "COM3"
ACQ_TRIGGER_PIN = 11
AUX_TRIGGER_PIN = 13
TRIGGER_PULSE_SEC = 0.05

RIG_RUNTIME = {
    "window_color": WINDOW_COLOR,
    "monitor_name": MONITOR_NAME,
    "monitor_width_cm": MONITOR_WIDTH_CM,
    "monitor_distance_cm": MONITOR_DISTANCE_CM,
    "pixels_monitor": PIXELS_MONITOR,
    "screen": PROJECTOR_SCREEN,
    "fullscr": True,
    "arduino_port": ARDUINO_PORT,
    "acq_trigger_pin": ACQ_TRIGGER_PIN,
    "aux_trigger_pin": AUX_TRIGGER_PIN,
    "trigger_pulse_sec": TRIGGER_PULSE_SEC,
    "mock_mode": False,
    "mock_output_root": str(MOCK_OUTPUT_ROOT),
}

LOOP_BLOCKS_DEFAULTS = {
    "metadata": {
        "experiment_name": "groupsize_thalamus_exp02",
        "experimenter": "Matilde",
        "experiment_date": None,
        "fish_ID": "L395_f01",
        "session": 1,
        "fish_birth": "2025-06-23",
        "fish_age_dpf": None,
        "genotype": "huc:H2B-GCamp6s",
        "size": "medium",
        "time_embedding": None,
        "fish_orientation": "bottom-left",
        "respond_to_omr": False,
        "respond_to_vibrations": False,
        "respond_to_bouts": False,
        "embedding_comments": None,
        "projector_LED_current": 40,
        "general_comments": None,
    },
    "stimuli_params": {
        "pre_stim_resting_sec": 813.666667,
        "pre_stim_pause_sec": 12.5,
        "post_stim_pause_sec": 12.5,
        "inter_block_pause_sec": 20,
        "n_trials_per_block": 16,
        "n_rep_stim": 4,
        "max_n_dots": 6,
    },
    "functional_params": {
        "mode": "resonant",
        "n_frames": 3,
        "n_slices": 5,
        "n_volumes": 1610,
        "step_size": 10,
        "framerate": 2,
        "AOM_mW": 32,
        "ETL_start": -20,
        "pump_speed": 0,
        "volume_flyback": 0,
        "frame_flyback": 0,
        "motion_correction": False,
    },
    "runtime": {
        "data_path": str(DATA_PATH),
        "data_root_suffix": "Microscopy",
        "stimulus_order": "random",
        "block_behavior": "block_rollover",
        "dot_radius_mode": "per_frame",
        "use_loom_markers": False,
        **RIG_RUNTIME,
    },
}

LOOP_STIMULI_DEFAULTS = {
    "metadata": {
        **LOOP_BLOCKS_DEFAULTS["metadata"],
        "experiment_name": "social_buffering",
        "experimenter": "Lukas",
        "fish_ID": "L587_f03",
        "fish_birth": "2026-01-20",
        "fish_age_dpf": 14,
        "respond_to_omr": True,
        "respond_to_vibrations": True,
        "projector_LED_current": 30,
    },
    "stimuli_params": {
        "pre_stim_resting_sec": 0,
        "pre_stim_pause_sec": 0,
        "post_stim_pause_sec": 0,
        "inter_block_pause_sec": 1,
        "n_trials_per_block": 18,
        "n_rep_stim": 1,
        "max_n_dots": 5,
    },
    "functional_params": {
        **LOOP_BLOCKS_DEFAULTS["functional_params"],
        "n_volumes": 580,
        "AOM_mW": 24,
    },
    "runtime": {
        "data_path": str(DATA_PATH),
        "data_root_suffix": "",
        "stimulus_order": "sequential",
        "block_behavior": "per_stimulus_acquisition",
        "dot_radius_mode": "fixed",
        "dot_radius_cm": 0.2,
        "use_loom_markers": True,
        **RIG_RUNTIME,
    },
}

CONTINUOUS_SESSION_DEFAULTS = {
    "metadata": {
        "experiment_name": "groupsize_thalamus_exp02",
        "experimenter": "Matilde",
        "experiment_date": None,
        "fish_ID": "L395_f01",
        "session": 1,
        "fish_birth": "2025-06-23",
        "fish_age_dpf": None,
        "genotype": "huc:H2B-GCamp6s",
        "size": "medium",
        "time_embedding": None,
        "fish_orientation": "bottom-left",
        "respond_to_omr": False,
        "respond_to_vibrations": False,
        "respond_to_bouts": False,
        "embedding_comments": None,
        "projector_power": 40,  # called projector_LED_current in the other protocols
        "general_comments": None,
    },
    "stimuli_params": {
        "pre_stim_resting_sec": 813.666667,
        "pre_stim_pause_sec": 12.5,
        "post_stim_pause_sec": 12.5,
        "inter_block_pause_sec": 20,
        "n_trials_per_block": 16,
        "n_rep_stim": 4,
        "dot_radius_cm": 0.2,
        "max_n_dots": 6,
    },
    "functional_params": {**LOOP_BLOCKS_DEFAULTS["functional_params"], "mode": "linear"},
    "runtime": {**LOOP_BLOCKS_DEFAULTS["runtime"], "dot_radius_mode": "config"},
}
