# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

import argparse
from math import isfinite
from importlib import import_module
import os
from pathlib import Path
import threading
import time
from .pins import require_pi

# Echo timing uses Linux edge timestamps, not Python polling times.

# Native BCM pins only: trigger and echo use short pulses.
HCSR04_TRIG_PIN = 5
HCSR04_ECHO_PIN = 6

# Constants
SOUND_SPEED = 343.0  # m/s at 20 degrees C
MAX_PULSE = 0.025  # Same long-echo rejection as lab task1.py.
INTERVAL = 0.5  # Keep above 0.060 seconds between readings.
MIN_INTERVAL = 0.065
STARTUP_SETTLE = 0.1  # Hold TRIG LOW before accepting a new measurement.
STARTUP_ECHO_TIMEOUT = 0.12
TRIGGER_LOW = 0.000010  # Establish LOW before each new trigger pulse.
TRIGGER_PULSE = 0.000010  # Minimum trigger HIGH time.
CALLBACK_TIMEOUT = 0.12  # Delivery allowance; pulse validity still uses MAX_PULSE.


def open_header_chip(lgpio):
    """Find the header controller by label; Pi 5 chip numbers vary by OS."""
    override = os.environ.get("RPI_LGPIO_CHIP")
    if override is not None:
        return lgpio.gpiochip_open(int(override))
    for path in sorted(Path("/dev").glob("gpiochip*")):
        chip = lgpio.gpiochip_open(int(path.name.removeprefix("gpiochip")))
        try:
            info = lgpio.gpio_get_chip_info(chip)
            label = info[3]
            if isinstance(label, bytes):
                label = label.decode()
            if label.startswith(("pinctrl-rp1", "pinctrl-bcm")):
                return chip
        except BaseException:
            lgpio.gpiochip_close(chip)
            raise
        lgpio.gpiochip_close(chip)
    raise RuntimeError("Header GPIO controller not found. Check gpioinfo and RPI_LGPIO_CHIP.")


class HCSR04:
    def __init__(self):
        self.last_error = ""
        self.last_pulse = None
        self.last_trigger = None
        self.lgpio = None
        self.chip = None
        self.callback = None
        self.trig = None
        self.echo = None
        self.trigger_claimed = False
        self.echo_claimed = False
        self._lock = threading.Lock()
        self._complete = threading.Event()
        self._armed = False
        self._rise_tick = None
        self._fall_tick = None

    def setup_pins(self, trig=HCSR04_TRIG_PIN, echo=HCSR04_ECHO_PIN):
        require_pi(trig, "HC-SR04 trigger")
        require_pi(echo, "HC-SR04 echo")
        if trig == echo:
            raise ValueError("Trigger and echo must use different BCM pins.")
        # Release only this instance's old claims; never clear other components.
        if self.chip is not None or self.callback is not None:
            self.close()
        with self._lock:
            self._armed = False
            self._rise_tick = self._fall_tick = None
            self._complete.clear()
        self.last_error = ""
        self.last_pulse = self.last_trigger = None
        try:
            self.lgpio = import_module("lgpio")
            self.chip = open_header_chip(self.lgpio)
            self.trig, self.echo = trig, echo
            self.lgpio.gpio_claim_output(self.chip, trig, 0)
            self.trigger_claimed = True
            # ECHO is driven by the sensor: never claim or write it as an output.
            # Bias the input LOW when undriven; this cannot override a stuck HIGH.
            pull_down = getattr(self.lgpio, "SET_PULL_DOWN", None)
            if pull_down is None:  # Older lgpio uses the SET_BIAS_* names.
                pull_down = self.lgpio.SET_BIAS_PULL_DOWN
            self.lgpio.gpio_claim_alert(self.chip, echo, self.lgpio.BOTH_EDGES,
                                        lFlags=pull_down)
            self.echo_claimed = True
            # Debouncing would distort or discard short ultrasonic pulses.
            self.lgpio.gpio_set_debounce_micros(self.chip, echo, 0)
            self.callback = self.lgpio.callback(self.chip, echo, self.lgpio.BOTH_EDGES, self._on_echo)
            time.sleep(STARTUP_SETTLE)
            # A preceding measurement may still be active. Wait a bounded time;
            # ECHO is never driven by the Pi, even if it remains stuck HIGH.
            deadline = time.perf_counter() + STARTUP_ECHO_TIMEOUT
            while self.lgpio.gpio_read(self.chip, echo):
                if time.perf_counter() >= deadline:
                    raise RuntimeError("ECHO stayed HIGH during startup; check sensor power/wiring or power-cycle it.")
                time.sleep(0.001)
        except Exception as error:
            try:
                self.close()
            finally:
                raise RuntimeError(f"HC-SR04 setup failed (TRIG BCM {trig}, ECHO BCM {echo}): {error}") from error

    def _on_echo(self, chip, gpio, level, tick):
        """tick is the kernel event timestamp in nanoseconds, not callback time."""
        with self._lock:
            if not self._armed or gpio != self.echo:
                return
            if level == 1 and self._rise_tick is None:
                self._rise_tick = tick
            elif level == 0 and self._rise_tick is not None and self._fall_tick is None:
                self._fall_tick = tick
                self._complete.set()

    def read_distance(self):
        """Return meters from kernel-timestamped edges; None explains last_error."""
        if self.chip is None or self.callback is None:
            raise RuntimeError("Call setup_pins before reading distance.")
        self.last_error = ""
        self.last_pulse = None
        if self.last_trigger is not None:
            remaining = MIN_INTERVAL - (time.perf_counter() - self.last_trigger)
            if remaining > 0:
                time.sleep(remaining)
        if self.lgpio.gpio_read(self.chip, self.echo):
            self.last_error = "Echo already HIGH before trigger (busy or stuck)."
            return None
        # Re-establish an idle trigger before arming the echo measurement.
        self.lgpio.gpio_write(self.chip, self.trig, 0)
        time.sleep(TRIGGER_LOW)
        with self._lock:
            self._rise_tick = self._fall_tick = None
            self._complete.clear()
            self._armed = True
        try:
            self.lgpio.gpio_write(self.chip, self.trig, 1)
            try:
                self.last_trigger = time.perf_counter()
                pulse_end = self.last_trigger + TRIGGER_PULSE
                while time.perf_counter() < pulse_end:
                    pass
            finally:
                self.lgpio.gpio_write(self.chip, self.trig, 0)
            # Python may wake late; the kernel timestamps still measure the full echo.
            self._complete.wait(CALLBACK_TIMEOUT)
        finally:
            with self._lock:
                self._armed = False
                rise, fall = self._rise_tick, self._fall_tick
        if rise is None:
            self.last_error = "Echo never rose: no return edge received."
            return None
        if fall is None:
            self.last_error = "Echo never fell: no falling edge received."
            return None
        duration = (fall - rise) / 1_000_000_000
        self.last_pulse = duration
        if duration <= 0 or duration > MAX_PULSE:
            self.last_error = "Echo pulse length is invalid or too long (no target)."
            return None
        return SOUND_SPEED * duration / 2

    def test_continuously(self, interval=INTERVAL):
        """Print readings until Ctrl+C. Configure pins before calling this."""
        if not isfinite(interval) or interval < MIN_INTERVAL:
            raise ValueError(f"Interval must be at least {MIN_INTERVAL} seconds.")
        print("Continuous distance test: lgpio kernel edge timestamps. Press Ctrl+C to stop.", flush=True)
        while True:
            distance = self.read_distance()
            if distance is None:
                print(f"No valid echo: {self.last_error}", flush=True)
            else:
                print(f"Distance: {distance:.3f} m ({distance*100:.1f} cm) | echo: {self.last_pulse*1_000_000:.0f} us", flush=True)
            time.sleep(interval)

    def close(self):
        with self._lock:
            self._armed = False
            self._rise_tick = self._fall_tick = None
            self._complete.clear()
        try:
            if self.callback is not None:
                callback, self.callback = self.callback, None
                callback.cancel()
        finally:
            if self.chip is not None:
                chip, self.chip = self.chip, None
                try:
                    if self.trigger_claimed:
                        self.lgpio.gpio_write(chip, self.trig, 0)
                finally:
                    # Closing our own handle releases only this sensor's claims.
                    self.lgpio.gpiochip_close(chip)
                    self.trigger_claimed = self.echo_claimed = False


# Test

def main(trig=HCSR04_TRIG_PIN, echo=HCSR04_ECHO_PIN, interval=INTERVAL):
    sensor = HCSR04()
    try:
        sensor.setup_pins(trig=trig, echo=echo)
        sensor.test_continuously(interval=interval)
    except KeyboardInterrupt:
        print("\nProgram ended.")
    finally:
        sensor.close()


if __name__ == "__main__":
    # Optional terminal settings; main() above stays sequential and simple.
    parser = argparse.ArgumentParser(description="Continuously test the HC-SR04 using BCM pins.")
    parser.add_argument("--trig", type=int, default=HCSR04_TRIG_PIN)
    parser.add_argument("--echo", type=int, default=HCSR04_ECHO_PIN)
    parser.add_argument("--interval", type=float, default=INTERVAL)
    args = parser.parse_args()
    if not isfinite(args.interval) or args.interval < MIN_INTERVAL:
        parser.error(f"--interval must be at least {MIN_INTERVAL} seconds")
    print(f"TRIG BCM {args.trig}, ECHO BCM {args.echo}", flush=True)
    main(trig=args.trig, echo=args.echo, interval=args.interval)
