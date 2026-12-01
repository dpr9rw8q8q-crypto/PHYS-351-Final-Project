"""HIGH/LOW control for an active-high solenoid valve driver."""

import argparse
from math import isfinite
from time import sleep

from .pins import Pin


# Use a BCM GPIO number, or pass expander(0..15) from main.py.
SOLENOID_PIN = 21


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
    parser = argparse.ArgumentParser(description="Real GPIO HIGH/LOW test; no demo fallback.")
    parser.add_argument("--pin", type=int, default=SOLENOID_PIN, help="BCM GPIO number (default: 21, physical pin 40)")
    parser.add_argument("--seconds", type=float, default=5, help="Seconds to hold HIGH (default: 5)")
    args = parser.parse_args()
    if not 0 <= args.pin <= 27:
        parser.error("Use a BCM GPIO number from 0 to 27, not a physical header position.")
    if not isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be positive and finite")
    valve = SolenoidValve()
    try:
        print(f"REAL hardware test: BCM GPIO {args.pin}. No demo mode.", flush=True)
        if args.pin == 21:
            print("BCM 21 is physical header pin 40, NOT physical pin 21.", flush=True)
        valve.setup_pins(pin=args.pin)
        print("Initial output: LOW (closed).", flush=True)
        valve.digital.write(True)
        print(f"HIGH requested for {args.seconds:g} seconds; GPIO reads {int(valve.digital.read())}.", flush=True)
        print("Readback checks the GPIO state only, not valve movement or driver power.", flush=True)
        sleep(args.seconds)
        valve.stop()
        print(f"LOW requested; GPIO reads {int(valve.digital.read())}.", flush=True)
    except KeyboardInterrupt:
        print("\nTest stopped.", flush=True)
    finally:
        valve.close()
        print("Cleanup attempted: output LOW and GPIO released.", flush=True)


if __name__ == "__main__":
    main()
