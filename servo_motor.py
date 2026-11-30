"""HIGH/LOW control for an active-high solenoid valve driver."""

from math import isfinite
from time import sleep

from pins import Pin


# Use a BCM GPIO number, or pass expander(0..15) from main.py.
SOLENOID_PIN = 23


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
    valve.setup_pins(pin=21)
    try:
        print("Opening the solenoid valve for second.")
        valve.run(duration=5)
    except KeyboardInterrupt:
        print("\nProgram ended.")
    finally:
        valve.close()


if __name__ == "__main__":
    main()
