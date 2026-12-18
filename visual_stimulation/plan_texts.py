"""Texts of the dots GUI about a plan: summary, volumes for ScanImage, warnings and the checklist."""

from dots_protocol import (
    MODE_LABELS,
    MODE_LOOP_STIMULI,
    SHORTEST_TESTED_GAP_SEC,
    VOLUME_BUFFER_SPARE_SEC,
    compute_block_volumes,
    format_duration,
)


def format_block_volume_count(plan):
    """Describe how many volumes to enter in ScanImage.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        str: For example ``1824 (computed) + 10 (buffer) = 1834 volumes``.
    """
    block_volumes = compute_block_volumes(plan)
    if block_volumes is not None:
        return f"{block_volumes.computed} (computed) + {block_volumes.buffer} (buffer) = {block_volumes.total} volumes"
    if not plan.planned_blocks:
        return "none"
    return f"{plan.planned_blocks[0].acquisition_frame_count} volumes"


def explain_block_volumes(plan):
    """Explain where the volume count comes from and how much time is left before the next block.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        str: Text for the main window, empty for Loop Stimuli.
    """
    block_volumes = compute_block_volumes(plan)
    if block_volumes is None:
        return ""
    block_sec = max(block.duration_sec for block in plan.planned_blocks)
    volume_rate_hz = float(plan.functional_params["framerate"])
    explanation = (
        f"Computed: {block_sec:.1f} s block x {volume_rate_hz:.3g} volumes/s.\n"
        f"Buffer: {block_volumes.lag_sec:.0f} s projector lag + {VOLUME_BUFFER_SPARE_SEC:.0f} s spare.\n"
        f"Recording ends {block_volumes.gap_sec:.0f} s before the next block."
    )
    return explanation


def warn_short_gap(block_volumes):
    """Warn if ScanImage has less time between two blocks than was ever tested.

    Args:
        block_volumes (BlockVolumes): Volumes of the plan.

    Returns:
        str: Warning, or empty if there is enough time.
    """
    if block_volumes.gap_sec >= SHORTEST_TESTED_GAP_SEC:
        return ""
    warning = (
        f"Less than {SHORTEST_TESTED_GAP_SEC:.0f} s between recordings is untested.\n"
        "ScanImage may miss the next block. Make the inter-block pause longer."
    )
    return warning


def build_pre_run_checklist_items(plan):
    """List what the operator confirms before the experiment starts.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        list[str]: One text per item.
    """
    orientation = plan.metadata.get("fish_orientation", "bottom-left")
    checklist_items = [
        f"Fish is oriented to the {orientation} alignment marker.",
        f"In ScanImage, enter {format_block_volume_count(plan)}.",
        "External trigger is armed.",
        "Acquisition is started with Loop, not Grab.",
        "Light-path levers are set.",
        "Fish, stimulus folder and schedule are correct.",
    ]
    return checklist_items


def build_compact_preview_summary(plan):
    """Summarise a plan in one line.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        str: For example ``Loop Blocks | 8 stimuli | 32 trials | 46:15 total | 3 blocks | Mock: no``.
    """
    parts = [
        MODE_LABELS[plan.mode],
        f"{len(plan.stimuli_catalog)} stimuli",
        f"{plan.total_trials} trials",
        f"{format_duration(plan.total_duration_sec)} total",
    ]
    if plan.mode == MODE_LOOP_STIMULI:  # for block protocols the number per block is shown separately
        parts.append(f"{plan.functional_params.get('n_volumes', plan.planned_total_acquisition_frames)} volumes")
    if plan.planned_block_count:
        parts.append(f"{plan.planned_block_count} blocks")
    parts.append(f"Mock: {'yes' if plan.runtime.get('mock_mode') else 'no'}")
    return " | ".join(parts)


def explain_why_not_runnable(plan):
    """Find a reason why ScanImage could not record this plan.

    Args:
        plan (DotsRunPlan): Plan of the run.

    Returns:
        str: Reason with what to change, or None if the plan can run.
    """
    if plan.mode == MODE_LOOP_STIMULI:
        return None
    if len(set(plan.planned_block_frame_counts)) > 1:
        return (
            "Planned acquisition blocks have unequal volume counts; adjust stimuli/block or stimuli so "
            "baseline and stimulus blocks match."
        )
    if compute_block_volumes(plan).gap_sec <= 0:
        return "ScanImage would still be recording when the next block starts. Make the inter-block pause longer."
    return None
