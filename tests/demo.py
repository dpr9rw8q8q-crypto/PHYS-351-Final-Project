# Support both python3 tests/demo.py and python3 -m tests.demo.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Code written with assistance from OpenAI ChatGPT (Codex).
from itertools import cycle
from unittest.mock import patch
import main as controller
import main_backend as backend
from website import update_progress
from tools.demo_hardware import DemoGPIO, DemoExpander, DemoLGPIO


def show_progress(stage, message, *args, **settings):
    settings["demo"] = True
    if stage == "complete":
        message = "Demo complete. No drink was dispensed."
    update_progress(stage, message, *args, **settings)


def main():
    # Run main.py itself: all its settings, order logic, and component drivers.
    # Only GPIO/I2C connections and sensor readings are replaced. No real outputs.
    gpio = DemoGPIO()
    expander_board = DemoExpander()
    sensor_gpio = DemoLGPIO(gpio)
    print("DEMO: running main.py with simulated GPIO and I2C.", flush=True)
    with patch("components.pins.pi_gpio", return_value=gpio), \
         patch("components.servo.pi_gpio", return_value=gpio), \
         patch("components.DC_motor.pi_gpio", return_value=gpio), \
         patch("components.pins._board", return_value=expander_board), \
         patch("components.HCSR04.import_module", return_value=sensor_gpio), \
         patch("components.HCSR04.open_header_chip", side_effect=lambda lg: lg.gpiochip_open(0)), \
         patch("components.HCSR04.HCSR04.read_distance", side_effect=cycle((0.8, 0.1))), \
         patch("components.RGB.RGBLight.is_pressed", side_effect=cycle((False, True, True, True, True, True, True, True, True, True))), \
         patch("components.LIS3DH_SPI.LIS3DH.setup_pins"), \
         patch("components.LIS3DH_SPI.LIS3DH.read_acceleration", return_value=(0.0, 0.0, 1.0)), \
         patch.object(backend, "update_progress", side_effect=show_progress):
        controller.main()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDemo stopped.")
