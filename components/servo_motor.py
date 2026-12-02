"""HIGH/LOW control for an active-high solenoid valve driver."""

# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"


from math import isfinite
from time import sleep

from .pins import Pin


# Use a BCM GPIO number, or pass expander(0..15) from main.py.
SOLENOID_PIN = 15
DURATION = 5


class SolenoidValve:
    def __init__(self):
        self.digital = None

    def setup_pins(self, pin=SOLENOID_PIN):
        # Both native GPIO and expander outputs start LOW (valve closed).
        self.digital = Pin(pin, output=True, initial=False)

    def run(self, duration):
        """Set HIGH for duration seconds, then always return LOW."""
        if not isfinite(duration) or duration < 0:
            raise ValueError("Duration must be finite and nonnegative.")
        if self.digital is None:
            raise RuntimeError("Call setup_pins before running the valve.")
        try:
            if duration > 0:
                self.digital.write(True)
                sleep(duration)
        finally:
            self.stop()

    def stop(self):
        if self.digital is not None:
            self.digital.write(False)

    def close(self):
        try:
            self.stop()
        finally:
            if self.digital is not None:
                self.digital.close()


# Test

def main():
    valve = SolenoidValve()
    try:
        valve.setup_pins(pin=SOLENOID_PIN)
        valve.run(duration=DURATION)  # HIGH for one second, then LOW.
    finally:
        valve.close()


if __name__ == "__main__":
    main()
