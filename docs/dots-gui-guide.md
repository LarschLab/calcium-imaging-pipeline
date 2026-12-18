# Dots GUI: a guide for first-time users

The dots GUI runs a two-photon experiment with moving dots or videos. You fill in one window from top to bottom. The GUI then shows the stimuli on the projector, tells ScanImage when to record, and saves the logs.

**On this page:** [How an experiment works](#how-an-experiment-works) · [Try it without a fish](#try-it-without-a-fish) · [Run an experiment](#run-an-experiment) · [Where your files are](#where-your-files-are) · [If something goes wrong](#if-something-goes-wrong) · [Why the live timeline is safe](#why-the-live-timeline-is-safe)

## How an experiment works

![Three blocks in a row. Each block starts with a trigger, and ScanImage records one acquisition per block that lasts slightly longer than the block.](images/dots-gui/experiment-structure.svg)

- An experiment consists of **blocks**. Block 0 is the baseline: the fish sees no stimuli. The later blocks contain the stimuli.
- At the start of each block, the GUI sends a **trigger**. This is the signal for ScanImage to record one acquisition.
- ScanImage records a few extra volumes per block, the **buffer**. The projector is slightly slower than planned, so without a buffer the recording would stop before the block ends.

This is how **Loop Blocks** works, the protocol the GUI opens with. There are two others:

| Protocol | When ScanImage records | Order of the stimuli |
|---|---|---|
| **Loop Blocks** | Once per block | Random |
| **Continuous Session** | Once per block | Random. All dots have the same fixed size |
| **Loop Stimuli** | Once per stimulus | By the number in the file name |

## Try it without a fish

A **mock run** goes through all the steps without the projector, the Arduino or ScanImage. It takes seconds and also works on your own computer, as long as Python has the packages of this repository.

1. Start the GUI from the repository folder:

   ```bash
   python visual_stimulation/dots_gui.py
   ```

2. Click **Use sample** to load the example stimuli.
3. Tick **Mock run**.
4. Click **Run**, tick the checklist and click **Start**.

The files of a mock run go to `tmp/mock_runs` in the repository, never to the NAS.

## Run an experiment

### Fill in the main window

The numbers in the window are the order of work.

![Main window with six numbered sections, from protocol to review, and the Run button at the bottom right.](images/dots-gui/main-window.png)

| Section | What you do |
|---|---|
| **1. Protocol** | Choose the protocol and the folder with your stimuli. Make sure **Mock run** is not ticked. |
| **2. Fish** | Fill in the fish. **The GUI remembers the previous fish, so always change the fish ID.** Use session 2 or higher if you image the same fish again. |
| **3. Orient fish** | Choose the orientation and click **Orient fish**. A marker appears on the projector, and the button becomes **Close marker**. Line up the fish with it, then click **Close marker** (or press any key on the projector). The stimuli are turned to match this orientation. |
| **4. Check responses** | Click **Visual test bouts** to see whether the fish responds (next step). Tick what it responds to. |
| **5. Microscope and stimulus timing** | Enter the same microscope settings as in ScanImage. The large number on the right is the number of volumes to enter there. Scroll down in this section for **More settings**, the ones that rarely change. |
| **6. Review** | Check the planned experiment. Every colour is a different stimulus. Rest the mouse on a part to see what it is. |

Rest the mouse on the name of a field to see what it means.

If **Run** is grey, the text at the bottom left says why.

### Check that the fish responds

**Visual test bouts** shows two moving dots, six times in a row. The countdown tells you when the dots will move, so you know when to watch the fish.

![Visual test window with a countdown, a timeline of all six repetitions and a timeline of the current repetition.](images/dots-gui/visual-test.png)

- **Blue:** the dots are moving.
- **Brown:** the dots are visible but still.
- **White line:** now.

Click **Stop test** when you have seen enough. The experiment cannot start while the test is running.

### Set up ScanImage and start

Click **Run**. A checklist opens, and **Start** only works once everything is ticked.

![Checklist with six items, including the number of volumes to enter in ScanImage.](images/dots-gui/checklist.png)

Two items are easy to get wrong, and each has cost us recordings:

- **Volumes:** enter the total, here 1834. With too few volumes, the end of the block is not recorded. With too many, ScanImage is still busy at the next trigger and misses that block.
- **Loop, not Grab:** with **Grab**, ScanImage records the first block and then stops.

### Follow the experiment

![Window during the experiment: stimulus 7 of 20 in block 1, a countdown, and a timeline of the whole experiment.](images/dots-gui/experiment-running.png)

The window shows what the fish sees now and how much time is left.

**After every trigger, compare the line at the bottom with ScanImage.** Here it says "ScanImage should be on acquisition 2". If ScanImage shows a lower number, it missed a block. The GUI cannot see ScanImage, so it cannot warn you.

**Stop experiment** asks for confirmation first. Everything up to that point is kept.

### Answer the questions at the end

![Window after the run with fish status, comments and four fields about the anatomy stack.](images/dots-gui/after-the-run.png)

Choose whether the fish is alive, check the values of the anatomy stack and click **Save**. If you did not take an anatomy stack, empty all four fields.

The logs are already safe when this window opens. The GUI closes afterwards, so start it again for the next fish.

## Where your files are

Your files go to your own folder on the NAS, the same place as before the GUI:

```text
Z:\FAC\FBM\CIG\jlarsch\default\D2c\07_Data\<experimenter>\Microscopy\<fish ID>\01_raw\2p\metadata\
```

`<experimenter>` is what you type in the **Experimenter** field, so check that it matches the name of your folder. Loop Stimuli leaves out `Microscopy`. Runs that were stopped or crashed go into `incomplete_runs` inside the `metadata` folder.

During the run, the files are first saved on the rig PC, in `.calcium_imaging_pipeline\runs\` in your user folder. When the run ends, they are copied to the NAS. This way, a lost network connection during an experiment costs nothing.

The run name is the start time and the fish, for example `2026-12-17-1436_fL999_f01`. All files of a run start with it:

| File ends with | What is in it |
|---|---|
| `_metadata.csv` | Everything you filled in, and whether the run was completed |
| `_experiment_log.csv` | When every block, stimulus and pause really started, counted from the start of the experiment |
| `_block_log.csv` | The same, counted from the start of each block |
| `_trial_sequence.csv` | The order of the stimuli |
| `_planned_schedule.csv`, `_planned_blocks.csv` | What was planned |

For analysis, use the recorded times, not the planned ones.

## If something goes wrong

| What you see | What to do |
|---|---|
| **Run** is grey | Read the text at the bottom left. Usually the stimulus folder is missing or a field is not filled in correctly. |
| ScanImage missed a block | Click **Stop experiment**. Check **Loop**, the number of volumes and the external trigger, then start again. |
| "Less than 15 s between recordings is untested" | Make the inter-block pause longer. |
| The GUI window froze or disappeared during the experiment | Leave it. The stimuli continue and are saved on the rig PC. The next time you start the GUI, it offers to copy them. |
| "Not on the NAS" after the run | Your files are safe on the rig PC. Reconnect the NAS and click **Try again to copy**. |
| "Runs to copy" when you start the GUI | An earlier run is not yet on the NAS. Click **Yes**. |
| Frames came late | The number is in the metadata as `n_dropped_frames`. A standard run has about 166,000 frames, so more than about 160 is worth looking into. |

## Why the live timeline is safe

Stimuli have to appear at exactly the right moment, so drawing a live timeline next to them could be a risk. If one program did both, every redraw could delay a stimulus.

**That is why the timeline and the stimuli run in two separate processes.** A process is a program with its own memory that the computer runs independently of the others.

![The window only receives progress and can ask to stop. The stimulus process controls the projector and the Arduino and saves the logs.](images/dots-gui/two-processes.svg)

The stimulus process sends short messages about where it is and never waits for an answer. If the window is slow, freezes or crashes, the stimuli go on.

**We tested this on the rig** on 17 December 2026, with the real projector and without a fish. Four identical runs of 3 minutes, two with and two without the timeline:

| Run | Timeline | Frames shown | Late frames |
|---|---|---|---|
| 1 | on | 10,949 | 1 |
| 2 | off | 10,949 | 1 |
| 3 | off | 10,950 | 0 |
| 4 | on | 10,950 | 0 |

With and without the timeline, 1 of 21,899 frames was late. That is 0.005 %, and our limit was 0.1 %. **The timeline does not delay the stimuli.**

The test used the computer's clock. It did not measure the light of the projector, and it was shorter than a full experiment. That is why every run counts its own late frames.

- **To repeat the test**, for example on a new PC, run `python visual_stimulation/check_run_timing.py`. It takes 13 minutes on its own.
- **To run without the timeline**, start the GUI with `--no-timeline`.

---

*For developers: the requirements are in [dots-gui-update/spec.md](dots-gui-update/spec.md), and the files are listed in the [script index](../.agents/references/visual-stimulation-script-index.md).*
