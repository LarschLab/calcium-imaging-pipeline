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

    @staticmethod
    def fake_psychopy(keys_per_frame):
        """Simulate PsychoPy with keys pressed at given frames.

        Args:
            keys_per_frame (list): What ``event.getKeys`` returns on each call.

        Returns:
            MagicMock: Stand-in for the ``psychopy`` package.
        """
        psychopy = MagicMock()
        psychopy.tools.monitorunittools.cm2pix.return_value = 10
        psychopy.event.getKeys.side_effect = keys_per_frame
        return psychopy

    def test_marker_is_drawn_until_a_key_is_pressed(self):
        """Two lines and the dot are drawn on every frame until a key, then the window closes."""
        psychopy = self.fake_psychopy([[], [], ["space"]])
        with patch.dict(sys.modules, {"psychopy": psychopy}):
            line_fish_alignment.show_fish_alignment("top-right", {"screen": 2})
        geometry = line_fish_alignment.compute_alignment_geometry("top-right", 10)
        window = psychopy.visual.Window
        self.assertEqual(window.call_args.kwargs["screen"], 2)
        self.assertEqual(window.call_args.kwargs["size"], line_fish_alignment.PIXELS_MONITOR)
        line_starts = [call.kwargs["start"] for call in psychopy.visual.Line.call_args_list]
        self.assertEqual(line_starts, [geometry["line_start"], geometry["perpendicular_start"]])
        self.assertEqual(psychopy.visual.Circle.call_args.kwargs["pos"], geometry["dot_pos"])
        self.assertTrue(all(call.kwargs["autoDraw"] for call in psychopy.visual.Line.call_args_list))
        self.assertEqual(window.return_value.flip.call_count, 2)
        window.return_value.close.assert_called_once()

    def test_marker_closes_when_the_gui_asks(self):
        """Without any key, a stop request closes the marker at the next frame."""
        psychopy = self.fake_psychopy([[]] * 10)
        stop_requests = MagicMock(side_effect=[False, False, True])  # the stop comes before the third frame
        with patch.dict(sys.modules, {"psychopy": psychopy}):
            line_fish_alignment.show_fish_alignment("top-right", {}, should_stop=stop_requests)
        self.assertEqual(psychopy.visual.Window.return_value.flip.call_count, 2)
        psychopy.visual.Window.return_value.close.assert_called_once()

    def test_window_closes_after_an_error(self):
        """The projector is freed also when drawing fails, and the process reports the error."""
        psychopy = self.fake_psychopy(RuntimeError("no keyboard"))
        messages = MagicMock()
        stop_flag = MagicMock()
        stop_flag.is_set.return_value = False
        with patch.dict(sys.modules, {"psychopy": psychopy}):
            line_fish_alignment.present_fish_alignment("top-right", {}, messages, stop_flag)
        psychopy.visual.Window.return_value.close.assert_called_once()
        self.assertIn("no keyboard", messages.put.call_args.args[0]["error"])


if __name__ == "__main__":
    unittest.main()
