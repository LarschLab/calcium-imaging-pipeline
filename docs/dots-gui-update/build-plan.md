# Dots GUI update: build plan

Requirements and checks are in [spec.md](spec.md). Work starts only after Danin says so. Claude builds, Codex checks, Danin decides and runs the rig checks.

## Order of work

Each step is one commit on `gui`. The GUI works after every step.

| Step | What | Requirements | Why here |
|---|---|---|---|
| 1 | Merge `main`. Resolve `.gitignore`, `AGENTS.md`, `dots_loop_blocks.py`. Keep the GUI launcher. Apply her pause fix where the GUI code now has it: `dots_protocol.py` and two places in `dots_runner.py`. | Test with unequal pauses | Brings Matilde's rules and her pause fix |
| 2 | Save reference outputs: plans, event order, pin changes, drawn frames and CSVs for all three protocols, with a fixed seed and clock. Use a fake window and Arduino with real stimulus files; the current hardware tests use an empty plan | G1, A8 | Shows later whether anything changed by accident |
| 3 | Run names, local saving, copying, stopped runs, recovery at start | A1 to A9 | Highest risk of losing data |
| 4 | Run stimuli in their own process, with stop and late-frame count | F3 to F5, F7, F8 | The popup and timelines depend on it |
| 5 | Popup after the run | B1 to B5 | |
| 6 | Volumes and checklist | C1 to C7 | |
| 7 | Main window order | D1 to D5 | |
| 8 | Visual test window and stimulus file | E1 to E6 | Tries the timeline where timing is not critical |
| 9 | Timeline during the experiment | F1, F2, F6 | Reuses the timeline from step 8 |
| 10 | Restyle the remaining old code, no behaviour change | H1 to H6 | Last, so reviews of steps 3 to 9 stay readable |
| **R** | **Rig check**, no fish | D5, E5, E6, F5, G2, G4 | Required before the first fish |

New and changed code follows Matilde's rules from step 2 on. Step 10 covers only old code that was not touched.

## Planned files

| File in `visual_stimulation/` | Purpose |
|---|---|
| `dots_protocol.py`, `dots_defaults.py` (new) | Plan, plus volume and buffer calculation; default parameters |
| `dots_runner.py` | Order of stimuli and triggers; saves locally |
| `dots_rig.py` (new) | Projector and trigger pins, and a mock of both, so hardware and mock runs share one sequence |
| `run_files.py` (new) | Run names, local folder, copy to the NAS |
| `run_process.py` (new) | Start, follow and stop the stimulus process |
| `run_window.py` (new), `run_progress.py` (new) | Window during the experiment, and the position of the experiment in its plan |
| `gui_theme.py` (new) | Dark look, moved out of `dots_gui.py` so all windows share it |
| `timeline_view.py` (new) | Timeline drawing shared by test and experiment |
| `dots_dialogs.py` (new) | Checklist and popup after the run |
| `dots_gui.py` | Main window |
| `dots_gui_settings.py` (new), `plan_texts.py` (new) | Remembered settings, and texts about a plan |
| `visual_test.py` (new), `visual_test_window.py` (new) | Visual test: timing and presentation, and its window |
| `check_run_timing.py` (new) | Timing check on the rig, with and without timeline |
| `visual_test_bouts.py` | Opens the visual test without the GUI |
| `dots_gui_fields.py` (new) | Where each field is shown, its label and its explanation |
| `review_timeline.py` (new), `gui_tooltip.py` (new) | Planned schedule in the main window, and tooltips |

## For every step

1. **Build.** Claude implements only that step and adds its tests.
2. **Test.** All dots tests and the reference comparison pass. For visible changes, a screenshot is compared with the mockup.
3. **Codex checks.** A new, read-only Codex session gets a frozen copy of the step, the spec, the step and the diff, not Claude's opinion. It answers for each requirement assigned to that step: met, not met or cannot tell, with file and line. It also confirms that requirements met in earlier steps still hold. It also looks for timing risks, data loss and unrequested changes.
4. **Resolve.** Claude verifies each finding and fixes the real ones. Codex checks the fixes. Findings Claude rejects are recorded below with the reason.
5. **Record.** Update the table below and `recent-changes-visual-stimulation.md`, and commit locally. From step 5 on, the step is committed before the check so the next step can start, and fixes are a separate commit.

A step is done when none of its own requirements is "not met", no earlier one has broken, and every "cannot tell" is assigned to a rig check.

**Claude stops and asks Danin when:** the spec turns out wrong or incomplete, Claude and Codex still disagree after one more round, or a reference output changes unexpectedly.

After step 10, a new Codex session checks the whole change against every requirement in the spec.

## Rig check (no fish)

Danin decided on 2026-12-17 to do all rig checks once, after step 10, and to keep them as short as the question allows. Only about 5 minutes need someone at the rig. The timing check runs on its own.

1. **Main window.** Orientation, volume count and **Run** are visible without scrolling (D5).
2. **Visual test, 1 minute.** Start it and compare the countdown with the projector for one repetition. Click another window: the test window stays on top. Click **Stop test** (E5, E6).
3. **Timing, 13 minutes on its own** (G2). Run `python visual_stimulation/check_run_timing.py` with the Python of the dots GUI. It presents four runs of 3 minutes with the sample stimuli: with, without, without and with timeline. Leave the PC alone meanwhile. The last window names one zip file in `tmp/timing_checks`: copy it to where the data can be inspected. ScanImage is not needed: it runs on another computer and cannot delay frames. **Done on 2026-12-17, passed.**
4. **Stop, 1 minute** (F5, A5). Start a run with the sample stimuli and fish ID `TEST_f01` in the GUI, and stop it during the first minute. The projector window closes within 1 s, both trigger pins are low, and the logs are in `metadata/incomplete_runs/`.

The first real experiment then shows the rest: three files of 1834 volumes, blocks of 914.5 to 915.0 s, and its number of late frames (G3, G4).

## Progress

| Step | Commit | Tests | Codex | Open points |
|---|---|---|---|---|
| 1 | 802335a | 166 pass | met | |
| 2 | a2f801c, 6482570 | five deliberate changes are all caught | two gaps in the reference, fixed | |
| 3 | 89b489a | 184 pass, same pins, frames and logs | 3 real findings fixed | Try again and warnings come with step 5 |
| 4 | 2bed081 | 195 pass; real PsychoPy on a Mac: 2 of 2664 frames late | 4 findings, all fixed | Ctrl+C and stop time on the rig |
| 5 | 47c7706 and the fix after it | 206 pass | 1 real finding, fixed | Windows look of the popup |
| 6 | d8e6c19, tests and wrapping in step 7 | 212 pass | 3 small findings, all fixed | |
| 7 | d783e4d, tooltips in step 8 | 217 pass | 2 real findings, fixed | D5 on the rig |
| 8 | 3a205a9, checksum in step 9 | 230 pass; real PsychoPy on a Mac: 20.45 s for 20.40 s planned | no defect; one weak test, fixed | E5 and E6 on the rig |
| 9 | 7ac3052 and the fix after step 10 | 246 pass; real PsychoPy on a Mac, 44.6 s runs: 3, 3, 2 late frames with and 4, 1, 1 without timeline | 2 display faults, both fixed | Windows look; stop on the rig |
| 10 | da02f73, and the fix after it | 247 pass; old and new code agree in 2544 plans and 138 steps in the main window | Final check of all steps: one real finding (full disk on the rig PC hid the questions after the run), fixed | Matilde's agreement on H6 |
| R | 9a34fbf | Timing check passed: 1 and 0 late frames with timeline, 1 and 0 without | | Main window, visual test and stop (points 1, 2 and 4) |

## Rejected findings

| Stage | Codex finding | Why not |
|---|---|---|
| Step 10 | Keep ignoring the microscope settings if the remembered stimulus settings are damaged | Only possible after the settings file was edited by hand, and using the intact part is better |
| Spec review, 2026-12-17 | Drop the restyle of untouched code (step 10) | Danin asked for it and agreed to it as a separate step |
| Spec review | Stop before the next trigger if a local save fails | Ending a fish recording is worse than a late log. The run continues and reports it (A4) |
| Step 3 | Lock the metadata file on the NAS between check and replace | The gap is milliseconds, and only a person editing that file at that moment is affected |
| Step 8 | Lock the projector for the test opened without the GUI | That script always ran on its own, and only the operator starts it. Inside the GUI the guard works |
| Step 7 | No single letters for screen positions (`x`, `y`) | The existing code and Tk itself call them `x` and `y`; longer names say nothing more |
| Step 3 | Keep the position of `fish_died` in the metadata CSV | Parameters are looked up by name. Order is not part of the format |
| Spec review | Check the projector with an external sensor | Kept as a fallback only (section G) |
