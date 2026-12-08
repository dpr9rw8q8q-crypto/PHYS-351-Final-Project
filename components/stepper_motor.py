"""DRV8825 full-step STEP/DIR driver, using native GPIO or AW9523 outputs.

Wiring: M0/M1/M2 -> GND; RESET -> 3.3 V; shared Pi/driver/supply GND.
ENABLE and SLEEP are controlled by this driver; motor power is external.
Each STEP rising edge is one full step only with the mode pins held LOW.
Pulse sequence reference (Arduino example, adapted to 3.3 V Pi controls):
https://lastminuteengineers.com/drv8825-stepper-motor-driver-arduino-tutorial/
Timing requirements: https://www.ti.com/lit/ds/symlink/drv8825.pdf
"""
if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

from .pins import Pin, expander, check_pin_assignments
from time import sleep
from math import isfinite
from threading import Lock

STEPPER_ENABLE_PIN = expander(8)  # DRV8825 nENBL: HIGH disables the motor.
STEPPER_SLEEP_PIN = expander(9)  # nSLEEP: LOW sleeps. Wire nRESET to 3.3 V.
STEPPER_STEP_PIN = expander(10)
STEPPER_DIR_PIN = expander(0)

# Standalone test settings: edit these, then run this file.
DEFAULT_STEPS = 270  # Calibrated travel; a 1.8-degree motor has 200 full steps/rev.
DEFAULT_DURATION = 7
DEFAULT_DIRECTION = "cw"
MIN_PULSE_SECONDS = 0.000002     # Both STEP levels must last at least 1.9 us.
DIRECTION_SETUP_SECONDS = 0.000002  # DIR/ENABLE setup minimum is 650 ns.
WAKE_SECONDS = 0.002            # Allow at least 1.7 ms after leaving sleep.


def validate_move(steps, step_delay, direction):
    """Reject invalid pulse commands before claiming outputs or enabling motion."""
    if type(steps) is not int or steps < 0:
        raise ValueError("Use a nonnegative integer full-step count; fractions are not rounded.")
    if type(step_delay) not in (int, float) or not isfinite(step_delay) or step_delay < 2 * MIN_PULSE_SECONDS:
        raise ValueError("Step period must be finite and at least 4 microseconds.")
    if direction not in ('cw', 'ccw'):
        raise ValueError("Direction must be cw or ccw.")


def step_period(steps, step_delay, direction, duration=None):
    """Convert a test duration to seconds per full step before touching hardware."""
    if duration is not None:
        if (type(duration) not in (int, float) or not isfinite(duration) or duration <= 0
                or type(steps) is not int or steps <= 0):
            raise ValueError("Use a positive duration and integer step count.")
        step_delay = duration / steps
    validate_move(steps, step_delay, direction)
    return step_delay


class StepperMotor:
    def __init__(self):
        self.pins = {}
        self._move_lock = Lock()

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        # Always release partial setup too; preserve an earlier operation error.
        try:
            self.close()
        except Exception:
            if error is None:
                raise

    def setup_pins(self, step_pin=STEPPER_STEP_PIN, dir_pin=STEPPER_DIR_PIN,
                   enable_pin=STEPPER_ENABLE_PIN, sleep_pin=STEPPER_SLEEP_PIN):
        assignments = dict(step=step_pin, direction=dir_pin, enable=enable_pin, sleep=sleep_pin)
        check_pin_assignments(**assignments)
        # Disable the driver before configuring signals; remember partial setup.
        for name in ('enable', 'sleep', 'step', 'direction'):
            self.pins[name] = Pin(assignments[name], output=True, initial=name == 'enable')

    def move(self, steps=DEFAULT_STEPS, step_delay=0.01, direction="cw", duration=None):
        """One distance unit = one full step = one STEP rising edge.

        steps is an exact integer count in either direction, with no rounding.
        step_delay is seconds per full step (HIGH + LOW), not a distance unit.
        Optional duration sets that period to duration / steps, as main() does.

        Tie MODE0/1/2 LOW for full steps. I2C transfers and Linux scheduling add
        overhead; this is suitable for slow conveyors, not precise pulse timing.
        """
        step_delay = step_period(steps, step_delay, direction, duration)
        if not self._move_lock.acquire(blocking=False):
            raise RuntimeError("A stepper move is already in progress; wait until it finishes.")
        try:
            if len(self.pins) != 4:
                raise RuntimeError("Call setup_pins before moving the stepper.")
            if steps == 0:
                return
            try:
                # Establish direction with the motor disabled and STEP held LOW.
                self.pins['enable'].write(True)
                self.pins['step'].write(False)
                self.pins['direction'].write(direction == 'cw')
                self.pins['sleep'].write(True)
                sleep(WAKE_SECONDS)
                # Reassert after wake-up; never reuse the preceding move's DIR level.
                self.pins['direction'].write(direction == 'cw')
                sleep(DIRECTION_SETUP_SECONDS)
                self._verify_direction(direction)
                self.pins['enable'].write(False)
                sleep(DIRECTION_SETUP_SECONDS)
                self._verify_direction(direction)
                # DIR is never rewritten during the pulse train. Abort on a changed
                # readback before sending the next rising edge (extra I2C overhead).
                for completed_steps in range(steps):
                    self._verify_direction(direction, completed_steps=completed_steps)
                    self.pins['step'].write(True)
                    sleep(step_delay / 2)
                    self.pins['step'].write(False)
                    sleep(step_delay / 2)
                self._verify_direction(direction, completed_steps=steps)
            except BaseException:
                # Cleanup must not replace the original I/O error or Stop/Ctrl+C.
                try:
                    self.stop()
                except Exception:
                    pass
                raise
            else:
                self.stop()
        finally:
            self._move_lock.release()

    def _verify_direction(self, direction, *, completed_steps=0):
        """Check the GPIO/expander input level, not just the requested output."""
        expected = direction == 'cw'
        actual = bool(self.pins['direction'].read())
        if actual != expected:
            raise RuntimeError(
                f"DIR verification failed for {direction}: expected "
                f"{'HIGH' if expected else 'LOW'}, read {'HIGH' if actual else 'LOW'}. "
                f"Aborted after {completed_steps} steps; no further STEP pulses will be sent. "
                "Check DIR wiring, ground, and other hardware apps."
            )

    def stop(self):
        error = None
        # Attempt every output even when a write fails.
        for name, value in (('enable', True), ('step', False), ('sleep', False), ('direction', False)):
            if name in self.pins:
                try:
                    self.pins[name].write(value)
                except Exception as problem:
                    error = error or problem
        if error is not None:
            raise error

    def close(self):
        error = None
        try:
            self.stop()
        except Exception as problem:
            error = problem
        for name, pin in reversed(list(self.pins.items())):
            try:
                pin.close(value=name == 'enable')
            except Exception as problem:
                error = error or problem
        self.pins.clear()
        if error is not None:
            raise error


def main(step_pin=STEPPER_STEP_PIN, dir_pin=STEPPER_DIR_PIN,
         enable_pin=STEPPER_ENABLE_PIN, sleep_pin=STEPPER_SLEEP_PIN,
         steps=DEFAULT_STEPS, step_delay=0.01, direction=DEFAULT_DIRECTION,
         duration=DEFAULT_DURATION):
    """One finite full-step test. duration=None uses step_delay directly."""
    try:
        period = step_period(steps, step_delay, direction, duration)
        with StepperMotor() as motor:
            motor.setup_pins(step_pin=step_pin, dir_pin=dir_pin,
                             enable_pin=enable_pin, sleep_pin=sleep_pin)
            motor.move(steps=steps, step_delay=period, direction=direction)
            sleep(2)
            return_direction = "ccw" if direction == "cw" else "cw"
            motor.move(steps=steps, step_delay=period, direction=return_direction)
    except KeyboardInterrupt:
        print("\nStepper test stopped.")


if __name__ == "__main__":
    main()
