# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

import argparse
from math import isfinite
import time
from .pins import Pin, require_pi

# Code Works 

# Native BCM pins only: trigger and echo use short pulses.
HCSR04_ECHO_PIN = 20
HCSR04_TRIG_PIN = 21

# Constants
SOUND_SPEED = 343.0  # m/s at 20 degrees C
TIMEOUT = 0.040
MAX_PULSE = 0.025  # Same long-echo rejection as lab task1.py.
INTERVAL = 0.5  # Keep above 0.060 seconds between readings.
MIN_INTERVAL = 0.065
TRIGGER_PULSE = 0.000010  # 10 microseconds; do not sleep through a close echo.


class HCSR04:
    def __init__(self):
        # Pins are configured separately before using the component.
        self.last_error = ""
        self.last_pulse = None
        self.last_trigger = None

    def setup_pins(self, trig=HCSR04_TRIG_PIN, echo=HCSR04_ECHO_PIN):
        require_pi(trig, "HC-SR04 trigger")
        require_pi(echo, "HC-SR04 echo")
        if trig == echo:
            raise ValueError("Trigger and echo must use different BCM pins.")
        self.trig = Pin(trig, output=True)
        self.echo = Pin(echo)
        time.sleep(0.1)

    def read_distance(self):
        """Return meters, or None; last_error explains an invalid echo."""
        if not hasattr(self, "echo") or not hasattr(self, "trig"):
            raise RuntimeError("Call setup_pins before reading distance.")
        self.last_error = ""
        self.last_pulse = None
        # Prevent repeated calls from retriggering the previous measurement.
        if self.last_trigger is not None:
            remaining = MIN_INTERVAL - (time.perf_counter() - self.last_trigger)
            if remaining > 0:
                time.sleep(remaining)

        # Like task1.py, poll native GPIO directly to reduce short-pulse overhead.
        gpio = self.echo.gpio
        echo_pin = self.echo.assignment
        if gpio.input(echo_pin):
            self.last_error = "Echo already HIGH before trigger (busy or stuck)."
            return None

        self.trig.write(True)
        try:
            self.last_trigger = time.perf_counter()
            pulse_end = self.last_trigger + TRIGGER_PULSE
            # A very short busy wait avoids Linux sleep overshooting the pulse.
            while time.perf_counter() < pulse_end:
                pass
        finally:
            self.trig.write(False)

        deadline = time.perf_counter() + TIMEOUT
        while not gpio.input(echo_pin):
            if time.perf_counter() > deadline:
                self.last_error = "Echo never rose: no return pulse detected."
                return None
        start = time.perf_counter()

        while gpio.input(echo_pin):
            if time.perf_counter() - start > TIMEOUT:
                self.last_error = "Echo stayed HIGH beyond the timeout."
                return None
        duration = time.perf_counter() - start
        self.last_pulse = duration
        if duration <= 0 or duration > MAX_PULSE:
            self.last_error = "Echo pulse length is invalid or too long (no target)."
            return None
        return SOUND_SPEED * duration / 2

    def test_continuously(self, interval=INTERVAL):
        """Print readings until Ctrl+C. Configure pins before calling this."""
        if not isfinite(interval) or interval < MIN_INTERVAL:
            raise ValueError(f"Interval must be at least {MIN_INTERVAL} seconds.")
        print("Continuous distance test. Press Ctrl+C to stop.", flush=True)
        while True:
            meters = self.read_distance()
            if meters is None:
                print(f"No valid echo: {self.last_error}", flush=True)
            else:
                print(f"{meters:.3f} m | {meters*100:.1f} cm | "
                      f"{meters*1000:.0f} mm | {meters*100/2.54:.1f} in | "
                      f"echo {self.last_pulse*1_000_000:.0f} us", flush=True)
            time.sleep(interval)

    def close(self):
        try:
            if hasattr(self, "trig"):
                try:
                    self.trig.write(False)
                finally:
                    self.trig.close()
        finally:
            if hasattr(self, "echo"):
                self.echo.close()






# Test

def main():
    parser = argparse.ArgumentParser(description="Continuously test the HC-SR04 using BCM pins.")
    parser.add_argument("--trig", type=int, default=HCSR04_TRIG_PIN)
    parser.add_argument("--echo", type=int, default=HCSR04_ECHO_PIN)
    parser.add_argument("--interval", type=float, default=INTERVAL)
    args = parser.parse_args()
    if not isfinite(args.interval) or args.interval < MIN_INTERVAL:
        parser.error(f"--interval must be at least {MIN_INTERVAL} seconds")
    sensor = HCSR04()
    try:
        print(f"TRIG BCM {args.trig}, ECHO BCM {args.echo}", flush=True)
        sensor.setup_pins(trig=args.trig, echo=args.echo)
        sensor.test_continuously(interval=args.interval)
    except KeyboardInterrupt:
        print("\nProgram ended.")
    finally:
        sensor.close()


if __name__ == "__main__":
    main()
 