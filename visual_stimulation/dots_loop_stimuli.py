"""Start the dots GUI with the Loop Stimuli protocol."""

from dots_gui import launch_dots_gui
from dots_protocol import MODE_LOOP_STIMULI

if __name__ == "__main__":
    launch_dots_gui(initial_mode=MODE_LOOP_STIMULI)
