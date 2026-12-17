"""Create and expose the standard directory tree for imaging experiments."""

from pathlib import Path


def init_experiment_tree(base_dir, fish_name):
    """Create the standard folder tree for a 2P experiment.

    Args:
        base_dir (Path): Root directory containing experiment folders.
        fish_name (str): Experiment folder name, normally based on ``fish_id``.

    Returns:
        dict: Paths used by acquisition, preprocessing, analysis, and plotting.
    """
    root = base_dir / fish_name

    rel_dirs = [
        # 01_raw
        "01_raw/confocal/rbest",
        "01_raw/confocal/rn",
        "01_raw/2p/anatomy",
        "01_raw/2p/functional",
        "01_raw/2p/metadata",
        "01_raw/2p/metadata/incomplete_runs",

        # 02_reg
        "02_reg/00_preprocessing/2p_anatomy",
        "02_reg/00_preprocessing/2p_functional/01_individualPlanes",
        "02_reg/00_preprocessing/2p_functional/02_motionCorrected",
        "02_reg/00_preprocessing/rbest",
        "02_reg/00_preprocessing/rn",

        # 03_analysis
        "03_analysis/structural/cellpose",
        "03_analysis/functional/suite2P",

        # 04_plots
        "04_plots",
    ]

    for rd in rel_dirs:
        (root / rd).mkdir(parents=True, exist_ok=True)

    return {
        "root": root,
        "raw_2p_metadata": root / "01_raw/2p/metadata",
        "raw_2p_functional": root / "01_raw/2p/functional",
        "raw_2p_anatomy": root / "01_raw/2p/anatomy",
        "analysis_suite2p": root / "03_analysis/functional/suite2P",
        "plots": root / "04_plots",
    }
