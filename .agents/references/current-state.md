# Current State

Purpose

Record practical mixed-state caveats so agents do not mistake them for stable repo rules.

## Current caveats
- Tests live in `tests/` and run with `python3 -m unittest`; there is no package manifest.
- `utils.init_experiment_tree` defines the canonical experiment tree, but not every visual script follows it.
- Dots Loop Stimuli writes under `<data_path>/<experimenter>`, while Loop Blocks and Continuous Session add `/Microscopy`. This was kept from the scripts before the GUI; treat it as an inconsistency to resolve intentionally, not implicit policy.
- `visual_stimulation/loom_gratings.py` writes to a separate date/fish folder layout outside the canonical tree. That is current local behavior, not a repo-wide standard.
- PsychoPy, pyfirmata and the video libraries are imported inside the functions of the dots GUI that use them, so tests run without the rig. This departs from the rule on imports and needs Matilde's agreement.
- `old2new_migration_no_docstrings.py` appears semantically fragile: `copy_file` copies to `dst.stem` instead of `dst`, and the manifest filename uses a literal `{now}` string. Treat migration changes as high-risk and validate them carefully.
- `preprocessing/dFoF_extraction.py` has likely runtime issues in the `__main__` block around `f_path`, file naming expectations, and not all saved filenames obviously match the renamed Suite2P outputs.

## How to use this file
- Read this before resume or bug-fix work that touches legacy or inconsistent behavior.
- Move items out of this file only when code and docs have been brought into a consistent state.
