# Visual Stimulation Script Index

Purpose

Map common visual-stimulation tasks to the smallest owning script.

User guide with pictures: `docs/dots-gui-guide.md`. Update it, and the screenshots in `docs/images/dots-gui/`, when a window changes.

## Acquisition owners
- `visual_stimulation/dots_gui.py`: main window of the dots experiments, in the order of work at the rig: protocol, fish, orientation, responses, microscope and timing, review, **Run**. Every change makes a new plan; only a current plan can run. After a run it opens the questions and copies the files.
- `visual_stimulation/dots_gui_fields.py`: where each field is shown, its label and its explanation.
- `visual_stimulation/dots_gui_settings.py`: settings remembered between experiments, in `~/.calcium_imaging_pipeline/dots_gui_settings.json`.
- `visual_stimulation/plan_texts.py`: texts about a plan: summary, volumes for ScanImage, warnings, checklist, and why a plan cannot run.
- `visual_stimulation/dots_dialogs.py`: checklist before the run, questions after the run.
- `visual_stimulation/dots_defaults.py`: default parameters of the three protocols, and the settings of the rig.
- `visual_stimulation/dots_protocol.py`: stimulus files, order of trials, blocks (baseline is `B0`), timing, and the volumes per block with buffer.
- `visual_stimulation/dots_runner.py`: order of stimuli and triggers, event logs, metadata rows.
- `visual_stimulation/dots_rig.py`: projector and trigger pins, and a mock of both.
- `visual_stimulation/run_process.py`: starts, follows and stops the process that shows the stimuli.
- `visual_stimulation/run_files.py`: run names, local copy in `~/.calcium_imaging_pipeline/runs`, copy to the NAS.
- `visual_stimulation/run_window.py`, `visual_stimulation/run_progress.py`: window during the experiment, and where the experiment is in its plan.
- `visual_stimulation/visual_test.py`, `visual_stimulation/visual_test_window.py`: visual test before the experiment, and its window.
- `visual_stimulation/review_timeline.py`, `visual_stimulation/timeline_view.py`, `visual_stimulation/gui_tooltip.py`, `visual_stimulation/gui_theme.py`: planned schedule, parts of the live timelines, tooltips and the dark look.
- `visual_stimulation/dots_loop_stimuli.py`: thin wrapper that opens the GUI with sequential per-stimulus acquisition mode preselected.
- `visual_stimulation/dots_loop_blocks.py`: thin wrapper that opens the GUI with block-based mode preselected.
- `visual_stimulation/dots_continous_session.py`: thin wrapper that opens the GUI with continuous-session mode preselected.
- `visual_stimulation/loom_gratings.py`: loom and moving grating protocol with its own date/fish save path and timestamp/metadata CSVs.
- `visual_stimulation/syncronization_experiment.py`: simple synchronized dynamic-dots trigger test.

## Setup and support owners
- `visual_stimulation/grid.py`: projector focus and coarse alignment display.
- `visual_stimulation/line_fish_alignment.py`: marker for orienting the fish. The dots GUI shows it in its own process (`create_alignment_process`) and closes it with **Close marker**; still runnable standalone.
- `visual_stimulation/visual_test_bouts.py`: opens the visual test without the GUI, with its own choice of orientation.
- `visual_stimulation/check_run_timing.py`: timing check on the rig without a fish: four short runs with and without the live timeline, one zip file in `tmp/timing_checks`.
- `visual_stimulation/test_arduino.py`: Arduino acquisition-trigger sanity check that pulses COM3 pin 11 before full dots runs.

## Offline/support analysis owners
- `visual_stimulation/metadata_sync_analysis.py`: parse ScanImage TIFF metadata and compare aux trigger timestamps.
- `visual_stimulation/save_video_stimuli.py`: render a stimulus movie to disk.

## Shared ownership notes
- The `dots_*` family shares planning and execution through `dots_protocol.py` and `dots_runner.py`; wrapper scripts are launch surfaces, not behavior owners.
- `utils.init_experiment_tree` still owns canonical output location semantics even when a visual script hardcodes a path.
- Bundled remote-test stimuli live in `visual_stimulation/sample_stimuli/dots_mock`.
- Mock runs write the canonical experiment tree under the GUI-selected mock output root, defaulting to `tmp/mock_runs`.
