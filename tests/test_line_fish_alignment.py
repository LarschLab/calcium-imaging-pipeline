from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

import line_fish_alignment  # noqa: E402


class LineFishAlignmentTests(unittest.TestCase):
    def test_module_import_has_no_psychopy_side_effects(self) -> None:
        self.assertTrue(hasattr(line_fish_alignment, "show_fish_alignment"))

    def test_alignment_marker_color_is_black(self) -> None:
        self.assertEqual(line_fish_alignment.MARKER_COLOR, "black")

    def test_alignment_geometry_matches_existing_dot_positions(self) -> None:
        top_right = line_fish_alignment.compute_alignment_geometry("top-right", 10)
        bottom_left = line_fish_alignment.compute_alignment_geometry("bottom-left", 10)

        self.assertTrue(top_right["dot_pos"][0] < 0)
        self.assertTrue(top_right["dot_pos"][1] > 0)
        self.assertTrue(bottom_left["dot_pos"][0] > 0)
        self.assertTrue(bottom_left["dot_pos"][1] < 0)
        self.assertAlmostEqual(top_right["dot_size"], 1.0)
        self.assertAlmostEqual(bottom_left["dot_size"], 1.0)
        self.assertAlmostEqual(top_right["line_start"][0], -line_fish_alignment.LINE_LENGTH_CM * 10 / math.sqrt(2))

    def test_alignment_geometry_rejects_unknown_dot_position(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unsupported dot position"):
            line_fish_alignment.compute_alignment_geometry("center", 10)

    def test_marker_is_drawn_until_a_key_is_pressed(self):
        """Two lines and the dot are drawn on the projector, and the window closes after an error as well."""
        psychopy = MagicMock()
        psychopy.tools.monitorunittools.cm2pix.return_value = 10
        psychopy.event.waitKeys.side_effect = RuntimeError("no keyboard")
        with patch.dict(sys.modules, {"psychopy": psychopy}), self.assertRaisesRegex(RuntimeError, "no keyboard"):
            line_fish_alignment.show_fish_alignment("top-right", {"screen": 2})
        geometry = line_fish_alignment.compute_alignment_geometry("top-right", 10)
        window = psychopy.visual.Window
        self.assertEqual(window.call_args.kwargs["screen"], 2)
        self.assertEqual(window.call_args.kwargs["size"], line_fish_alignment.PIXELS_MONITOR)
        line_starts = [call.kwargs["start"] for call in psychopy.visual.Line.call_args_list]
        self.assertEqual(line_starts, [geometry["line_start"], geometry["perpendicular_start"]])
        self.assertEqual(psychopy.visual.Circle.call_args.kwargs["pos"], geometry["dot_pos"])
        window.return_value.flip.assert_called_once()
        window.return_value.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
