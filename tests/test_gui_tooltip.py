"""Test that tooltips stay on the screen."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "visual_stimulation"))

from gui_tooltip import place_on_screen  # noqa: E402

SCREEN_SIZE = (1280, 720)
TOOLTIP_SIZE = (400, 150)


class TooltipPlaceTests(unittest.TestCase):
    """Place a tooltip of 400 x 150 pixels on a small screen."""

    def test_tooltip_stays_on_the_screen(self):
        """It is right below the mouse, above it at the bottom, and moved left at the right edge."""
        expectations = (((100, 100), (116, 118)), ((100, 700), (116, 532)), ((1270, 100), (880, 118)))
        for pointer, expected in expectations:
            with self.subTest(pointer=pointer):
                self.assertEqual(place_on_screen(pointer, TOOLTIP_SIZE, SCREEN_SIZE), expected)


if __name__ == "__main__":
    unittest.main()
