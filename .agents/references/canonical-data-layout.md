# Canonical Data Layout

Purpose

Document the authoritative experiment tree and which stage writes each artifact family.

Use this file when

- A task asks where an output should be written.
- A script uses a path that looks inconsistent.
- You need to decide which stage owns a filename, folder, or artifact contract.

Authoritative owner

- `utils.init_experiment_tree` is the canonical source for the experiment tree.

## Canonical tree
- Root: `<base_dir>/<fish_name>`
- Raw confocal rounds: `01_raw/confocal/round1`, `01_raw/confocal/roundn`
- Raw metadata: `01_raw/2p/metadata`; stopped and crashed dots runs: `01_raw/2p/metadata/incomplete_runs`
- Raw functional TIFFs: `01_raw/2p/functional`
- Raw anatomy TIFFs: `01_raw/2p/anatomy`
- Preprocessed confocal rounds: `02_reg/00_preprocessing/r1`, `02_reg/00_preprocessing/rn`
- Preprocessed 2P anatomy: `02_reg/00_preprocessing/2p_anatomy`
- Preprocessed individual planes: `02_reg/00_preprocessing/2p_functional/01_individualPlanes`
- Motion-corrected TIFFs: `02_reg/00_preprocessing/2p_functional/02_motionCorrected`
- Registration stages: `02_reg/01_r1-2p` to `02_reg/08_2pa-ref`, each with its transform and log folders (see `utils.py` for the exact list)
- Functional analysis outputs: `03_analysis/functional/suite2P`
- Plots: `04_plots`

## Writer-stage ownership
- The dots GUI (`visual_stimulation/dots_runner.py` and `run_files.py`) owns the CSV logs, planned schedule and blocks, and run metadata in `01_raw/2p/metadata`. It saves on the rig PC first and then copies there. Session 2+ adds `_r<session>` to the file names in the same fish folder.
- The dots data root is `<data_path>/<experimenter>/Microscopy/<fish ID>` (Loop Stimuli: without `Microscopy`); `data_path` is set in `visual_stimulation/dots_defaults.py`.
- `preprocessing/preprocessing_tiff.py` owns plane TIFFs and the preprocessing metadata JSON in `02_reg/00_preprocessing/2p_functional/01_individualPlanes`.
- `preprocessing/motion_segmentation_suite2p.py` owns joined motion-corrected TIFFs in `02_motionCorrected` and plane-specific Suite2P outputs under `03_analysis/functional/suite2P/plane*`.
- `preprocessing/dFoF_extraction.py` owns `*_dFoF.npy`, filtered ROI index arrays, and dF/F metadata JSONs in each plane folder.
- `analysis/` only reads these outputs: `plane_merge.py` merges the planes in memory and never saves the merged matrix; `stimulus_analysis.py` reads the newest `*block_log.csv` in `01_raw/2p/metadata` (not in `incomplete_runs`). Figures are saved through `analysis/plotting.py`.

## Rules
- Preserve this tree unless the task is an explicit migration.
- Downstream readers should not redefine writer-stage folders or filenames.
- If a script writes somewhere else for historical reasons, record that in `current-state.md`; do not silently promote it to canonical behavior.
- When path semantics change, update this file and the relevant stage map in the same pass.
