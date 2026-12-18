# Symbol Index

Purpose

Provide the compact callable surface that other scripts should rely on before adding new helpers.

## Shared utilities
- `utils.init_experiment_tree(base_dir, fish_name)`: create the canonical experiment tree and return key paths. Layout authority for the repo.

## Preprocessing surface
- `preprocessing/preprocessing_tiff.py`
  - `load_tiff_file(filepath, n_planes, n_frames_per_plane)`: read multi-page TIFFs into memory with partial-read fallback.
  - `extract_block_number(tif_file)`: block number from a raw TIFF name.
  - `remove_vflyback_frames(frames, frames_per_volume, vflyback_frames=1)`: drop volume flyback frames.
  - `correct_negative_values_mp_safe(frames, num_chunks=5)`: shift negative pixel values into `uint16`.
  - `concatenate_blocks(...)`: load and concatenate selected raw blocks.
  - `process_fish(...)`: preprocess one fish and write stage-2 outputs.
  - `parallel_preprocess(...)`: orchestration entrypoint for multiple fish.
- `preprocessing/motion_segmentation_suite2p.py`
  - `join_reg_tiffs_to_one(reg_folder, out_tiff)`: join Suite2P `reg_tif` chunks into one BigTIFF.
  - `move_processed_files(plane_idx, analysis_s2p_folder, mcorrected_folder, fish_id)`: place Suite2P outputs in canonical folders.
  - `run_suite2p(plane_file, global_ops, save_path0, fps, fast_disk=None)`: run Suite2P on one plane TIFF.
  - `find_plane_file(pre_dir, plane_idx)`: locate the source TIFF for one plane.
  - `process_fish(...)`: stage-3 owner for one fish.
  - `batch_process(data_root, ops_path, fps, ...)`: orchestration entrypoint for multiple fish.
- `preprocessing/dFoF_extraction.py`
  - `load_fluorescence_data(path)`: load transposed fluorescence traces from Suite2P output.
  - `filter_dim_rois(fluorescence_trace, threshold_std=2)`: drop dim ROIs.
  - `compute_percentile_baseline(...)`: compute smoothed percentile baselines with instability filtering.
  - `compute_dff(fluorescence_trace, F0_baseline)`: compute dF/F.
  - `process_suite2p_fluorescence(...)`: stage-4 owner for one plane folder.

## Analysis surface
- `analysis/plane_merge.py`: `merge_planes(experiment_dir, fish_id, plane_indices="all")` returns the merged dF/F and a table linking each column to its plane and ROI.
- `analysis/stimulus_analysis.py`: `load_experiment_stimuli(...)` builds the stimulus timeline from the block log; `build_trial_aligned_traces(...)`, `compute_response_metrics(...)` and `correlation_sort_order(...)` compute responses.
- `analysis/plotting.py`: `draw_*` functions draw onto a given axis; `save_figure_safely(...)` never overwrites a figure.

## Dots GUI surface
- `visual_stimulation/dots_protocol.py`: `build_run_plan(...)` and `compute_block_volumes(plan)`; the plan is the only input of a run.
- `visual_stimulation/dots_runner.py`: `prepare_run(plan)` reserves the run name, `present_run(plan, record, ...)` presents and saves it.
- `visual_stimulation/run_files.py`: run names, local folder, `publish_run(record)` copies to the NAS.
- Full list: `visual-stimulation-script-index.md`.

## Migration wrapper surface
- `old2new_migration_no_docstrings.py`
  - `get_new_name(df, experiment_root, old_name)`: resolve the new fish name from the Excel mapping.
  - `migrate_files(experiment_root, base_dir, xlsx_path, fish_list=None)`: copy legacy folders into the canonical tree.

## Script-entrypoint note
- The dots launchers (`dots_loop_blocks.py`, `dots_loop_stimuli.py`, `dots_continous_session.py`) only open the GUI; behavior lives in the modules above. The other visual stimulation scripts are still runnable top-level owners rather than a reusable API.
