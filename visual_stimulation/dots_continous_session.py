"""Start the dots GUI with the Continuous Session protocol."""

from dots_gui import launch_dots_gui
from dots_protocol import MODE_CONTINUOUS_SESSION

if __name__ == "__main__":
    launch_dots_gui(initial_mode=MODE_CONTINUOUS_SESSION)
