# Dots GUI update: specification

Agreed with Danin on 2026-12-17. Status: **approved direction, not built**.

This is the reference for checking the implementation. Each requirement has an ID and a check that can pass or fail. The order of work is in [build-plan.md](build-plan.md). The intended look is in [mockup.html](mockup.html) (open it in a browser). If the mockup and this file disagree, this file wins.

## Goal

Make the dots GUI follow the order of work at the rig, record the end of every block, and never lose or mix up run data. Stimulus and trigger timing must not get worse.

## Facts this is based on

| Fact | Value | Source |
|---|---|---|
| Planned block, standard protocol | 911.7 s, 1824 volumes at 2 volumes/s | planned-block CSVs |
| Recorded block | 914.5 to 915.0 s (about 0.32 % longer than planned) | 23 runs with a complete block, May to December 2026 |
| Trigger to trigger, 20 s pause | 934.7 to 935.1 s | same runs |
| Last stimulus ends | about 902 s into the block | same runs |
| 1840 volumes | All blocks recorded, 6 of 6 sessions | ScanImage headers, L989_f05 and L989_f06 |
| 1900 volumes | Block 1 missed | ScanImage headers, L989_f04 session 2 |
| Grab instead of Loop | Only block 0 recorded | Headers, M013_f01 to f03 and f04's first try |
| Visual test stimulus | 28.4 s; dots move from 10.0 to 18.4 s | `LB+RB_trajectory.csv` |

The cause of the failed first M013_f07 run (reported as 1840 volumes) is unknown: its files were not kept.

## Requirements

### A. Run data

| ID | Requirement | Check |
|---|---|---|
| A1 | The run name is fixed before the first trigger: `<start YYYY-MM-DD-HHMM>_f<fish>[_r<session>]`. Today the time in the name is the end of the run. | Unit test. All files of a run share one stem. |
| A2 | No other run's files are overwritten. The name is reserved by creating its local folder. If it exists there, in `metadata/` or in `metadata/incomplete_runs/`, the new run uses start time with seconds. If that is also taken, the run does not start. | Unit test with existing files in each place. |
| A3 | Plan and settings are saved on the rig PC before the first trigger, in `~/.calcium_imaging_pipeline/runs/<run name>/`. | Test: the files exist when the first trigger fires. |
| A4 | The event log is saved locally after every block (Loop Stimuli: after every stimulus). If the pause there is shorter than 0.5 s, the save waits for the next long enough pause or the end of the run, so it can never delay a trigger. Each save replaces the previous one in a single step, so a crash cannot leave half a file. Nothing is written while a stimulus is shown. Saving happens right after the first blank frame of the pause, and the pause is shortened by the time it took, so the next trigger is not delayed. If a save fails or takes over 50 ms, the experiment continues and the popup reports it. Only a save longer than the pause itself can delay a trigger. | Tests with a slow and a failing disk. Crash in block 2: blocks 0 and 1 are on disk. |
| A5 | A finished run is copied to `01_raw/2p/metadata/`. Any other run is copied to `01_raw/2p/metadata/incomplete_runs/`. Metadata gets `run_status`: `complete`, `stopped` or `crashed`. An error inside the script keeps all events. If the process is killed or the PC fails, events since the last save are lost. | Test for a finished run, a stop, an error and a killed process. |
| A6 | If the copy to the NAS fails, the local files stay, the popup shows where, and **Try again** completes the copy. Files already copied are kept if identical; a different file with the same name stops the copy. Local files are never deleted automatically. | Test with an unavailable target and with a half-finished copy. |
| A7 | Fish ID and session cannot change after the run starts. Logs and metadata are copied to the NAS before the popup opens. Saving the popup updates the local metadata first, then replaces this run's metadata file on the NAS in a single step. If that file is no longer the one this run wrote, nothing is replaced and the popup says so. | Tests: saving the popup never creates a second stem, and never replaces a file changed by someone else. |
| A8 | Existing CSV files, columns and parameter names keep their meaning. New metadata parameters are only added. | Compare with the saved reference outputs. |
| A9 | When the GUI starts and finds a local run that was never copied, it says so and offers to copy it. If that run could still be running, it asks first. | Unit test. |

### B. Popup after the run

| ID | Requirement | Check |
|---|---|---|
| B1 | One window in the GUI's style replaces both PsychoPy dialogs. | Screenshot against the mockup. |
| B2 | It starts with the last saved anatomy values: frames per slice, step size, wavelength, AOM. AOM accepts text such as `40-70`. Frames and step size must be numbers above 0. If all four are empty, there is no anatomy stack and nothing about it is saved. | Unit tests for remembering and validation. |
| B3 | Fish status (alive or died) starts empty and is required to save. Status and comments from an earlier fish are never filled in. Comments typed before this run are shown. | Unit test with two runs in a row. |
| B4 | **Skip** or closing the window keeps the logs, adds no fish status or anatomy values, and does not quit Python abruptly. | Unit test. |
| B5 | Anatomy values are remembered only after the metadata is saved. | Unit test with a failing save. |

### C. Volumes and checklist

| ID | Requirement | Check |
|---|---|---|
| C1 | `computed = ceil(planned block seconds x volume rate)`. Unchanged from today. | Existing tests. |
| C2 | `buffer = ceil((planned block seconds x 0.0032 + 2 s) x volume rate)`. Both numbers are named constants with their source in a comment. | Standard protocol gives 1824 + 10 = 1834. A block twice as long gets a larger buffer. |
| C3 | Main window and checklist show computed + buffer = total. The main window explains both parts. | Screenshot. |
| C4 | Predicted gap = (block + inter-block pause) x 1.0032 - total / volume rate. Run is blocked at 0 s or less and warns below 15 s. | Standard protocol gives 17.6 to 17.7 s. Tests at both limits. |
| C5 | Checklist: orientation, volumes, external trigger armed, **Loop** not Grab, light-path levers, fish and folder and schedule. Nothing about acquisitions per loop. | Unit test on the text. |
| C6 | Computed, buffer and total are saved as `scanimage_volumes_computed`, `scanimage_volumes_buffer` and `scanimage_volumes_total`. `n_volumes` and `acquisition_frame_count` do not change. | Compare with the reference outputs. |
| C7 | C2 to C6 apply to Loop Blocks and Continuous Session. Loop Stimuli sends one trigger per stimulus and keeps its current count. | Unit test per protocol. |

### D. Main window

| ID | Requirement | Check |
|---|---|---|
| D1 | Order: protocol, fish, orient fish, check responses, microscope and timing, review, run. | Screenshot. |
| D2 | The orientation selector is next to **Orient fish** and nowhere else. It still sets the alignment marker, the test bouts and the stimulus flip. | Unit tests for all three. |
| D3 | Orientation is remembered, survives a protocol change, refreshes the preview without reshuffling stimuli, and keeps its name and position in the metadata CSV. | Unit tests. |
| D4 | Rarely changed fields are under **More settings**. No field is lost. | Test: fields before and after are the same set. |
| D5 | Orientation, volume count and **Run** are visible without scrolling at the rig's screen size. | Check on the rig. |

### E. Visual test

| ID | Requirement | Check |
|---|---|---|
| E1 | 6 repetitions, 5 s blank before and after, dot radius 0.2 cm. Settings are in the test window, not in a PsychoPy dialog. The window always opens with these values. | Unit test. |
| E2 | The stimulus is stored in the repo: both dots, 5 s still, 8.4 s moving, 5 s still. It is rows 300 to 1403 (counting from 0) of `LB+RB_trajectory.csv`, unchanged. | Test: 1104 rows, 15 movements, first at 5.0 s, last at 13.4 s. Six repetitions take 170.4 s as planned. |
| E3 | The window shows status, countdown to the next movement, the whole test and the current repetition, as in the mockup. | Screenshot. |
| E4 | Movement times are read from the stimulus file. | Test with a second, made-up file. |
| E5 | The marker re-synchronises at every real repetition start and stays within 0.5 s of the projector. | Check on the rig. |
| E6 | The window stays on top. **Stop test** closes the projector window within 1 s. | Check on the rig. |

### F. During the experiment

| ID | Requirement | Check |
|---|---|---|
| F1 | A window shows block, stimulus number and name, countdown, time left and the whole experiment, as in the mockup. Single bouts are not shown. | Screenshot. |
| F2 | It shows when the current block was triggered and which acquisition ScanImage should be on, so a missed block is noticed within minutes. The GUI cannot see ScanImage itself. | Unit test on the text. |
| F3 | Stimuli and triggers run in their own process, which alone opens the PsychoPy window and the Arduino. The GUI process only draws. The planned trial order is passed on exactly, not shuffled again. Threads are not used, because a thread shares Python's interpreter lock with the stimulus loop. | Test that starts the process the Windows way (`spawn`) from each launcher, with a fake window and Arduino. |
| F4 | The stimulus process never waits for the GUI, also not when it exits. Progress messages may be dropped. Each one holds the full current state, so the display recovers. If the GUI freezes or crashes, the experiment continues and saves locally. | Tests: a reader that never reads, with more messages than the pipe holds; and a GUI process killed mid-run. |
| F5 | **Stop experiment** and closing the window both ask first. After confirming, the presentation stops and both trigger pins are low within 1 s, then logs are kept (A5). Stop is checked in every stimulus, video and pause. Ctrl+C in the terminal still works. A frozen process or lost Arduino connection cannot guarantee low pins. | Unit test for dots, video and pause. Rig check. |
| F6 | Starting the GUI with `--no-timeline` runs the same experiment without the live display. | Unit test. |
| F7 | Late frames are counted with PsychoPy's own counter and default limit, and saved as `n_dropped_frames`. Counting runs from the first trigger to the end of the last block and is paused during trigger pulses, when no frames are drawn on purpose. All frame intervals are kept with the local files. | Unit test. |
| F8 | Only one of fish alignment, visual test and experiment can use the projector at a time. | Unit test. |

### G. Timing: the condition for using this on fish

| ID | Requirement | Check |
|---|---|---|
| G1 | For each protocol, the order of events, trigger pin changes and drawn frames is the same as after step 1 of the build plan. Intended differences are limited to file names (A1), added metadata (A5, C6, F7) and the replaced dialogs. | Reference tests with real stimulus files, unequal pauses before and after the stimulus, and a fake disk that saves instantly. |
| G2 | Frames are not delayed while the timeline is shown: at most 0.1 % are late, and not clearly more than without it. | Rig: `check_run_timing.py`, two runs of 3 minutes with and two without timeline, in mirrored order (about 21,900 frames each way, so at most 21 late). The window is not moved, as in real use. |
| G3 | A full standard run has blocks of 914.5 to 915.0 s and trigger spacing of 934.6 to 935.1 s. | Checked from the event log of the first real experiment. No separate 46-minute run. |
| G4 | ScanImage records every block with the full number of volumes. | Rig: eight files of 168 volumes in the timing check. First real experiment: three files of 1834. |

**Standard protocol** means: Loop Blocks, 10 stimuli x 4 repetitions, 20 stimuli per block, 12.5 s pauses before and after, 20 s between blocks, 3 frames x 5 planes, the stimulus set of the M013 runs.

- **Too many late frames, but not with `--no-timeline`:** experiments run with `--no-timeline`.
- **Too many late frames either way:** the cause is the separate process or the PC. The version before step 4 then runs the same stimuli, to see which.
- **What the short runs cannot show:** a delay that only builds up over 46 minutes. Every run saves its frame times, so the first real experiment shows it. The last stimulus ends 10 s before its block, so it is recorded even if frames are late.

**Late frames compared with the projector delay.** Blocks on the rig last 0.32 % longer than planned: 2.8 to 3.3 s per 911.7 s. That is almost the same in every run, so the buffer covers it. A slower projector (about 59.8 Hz) explains it, but the old logs have no frame times, so this is inferred. The timing check shows which it is: a typical frame of 16.72 ms means a slower projector, 16.67 ms with many long frames means late frames. 1834 volumes leave 5.3 s after the planned end, so about 2 s for late frames on top of the projector delay.

Trials on a Mac in daily use do not count: with timeline 312 and 7 late frames, without 67 and 3 (15 and 2 minutes each). The late frames came in bursts that do not match the redraws of the timeline every 250 ms, but the cause was not found.

These checks use the software clock. They do not measure light on the projector. If a doubt remains, a light sensor on the screen would settle it.

### H. Code quality

Reference: `CLAUDE.md` on `main` (Matilde's rules).

| ID | Requirement | Check |
|---|---|---|
| H1 | Every module and function in the dots GUI files, the visual test and new modules has a docstring, Google style, with types. | Script: none missing. |
| H2 | No type hints except dataclass fields. | Script: none. |
| H3 | Functions are about 40 lines or shorter. Longer ones are listed with a reason. | Script and review. |
| H4 | No unexplained numbers: timing, colours and limits are named constants. | Review. |
| H5 | The restyle changes no behaviour. | Reference tests identical before and after. |
| H6 | PsychoPy, pyfirmata and the optional video libraries (OpenCV, MoviePy) are imported inside the functions that need them, so tests run without hardware. This departs from the rule on imports. Matilde has to agree. | Noted in the pull request. |

## Not included

- Acquisitions per loop, or any communication with ScanImage.
- Correcting the 0.32 % slower projector. It is covered by the buffer.
- Preprocessing, `loom_gratings*.py` and the other standalone stimulus scripts.
- Pushing, opening a pull request or merging into `main`, until Danin asks.
