"""DRV8825 STEP/DIR conveyor driver, using native GPIO or AW9523 outputs."""
if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

from .pins import Pin, expander, check_pin_assignments
from time import sleep
from math import isfinite

STEPPER_ENABLE_PIN = expander(8)  # DRV8825 nENBL: HIGH disables the motor.
STEPPER_SLEEP_PIN = expander(9)  # nSLEEP: LOW sleeps. Wire nRESET to 3.3 V.
STEPPER_STEP_PIN = expander(10)
STEPPER_DIR_PIN = expander(11)

MIN_PULSE_SECONDS = 0.000002     # Both STEP levels must last at least 1.9 us.
WAKE_SECONDS = 0.002            # Allow at least 1.7 ms after leaving sleep.


class StepperMotor:
    def __init__(self):
        self.pins = {}

    def setup_pins(self, step_pin=STEPPER_STEP_PIN, dir_pin=STEPPER_DIR_PIN,
                   enable_pin=STEPPER_ENABLE_PIN, sleep_pin=STEPPER_SLEEP_PIN):
        assignments = dict(step=step_pin, direction=dir_pin, enable=enable_pin, sleep=sleep_pin)
        check_pin_assignments(**assignments)
        # Disable the driver before configuring signals; remember partial setup.
        for name in ('enable', 'sleep', 'step', 'direction'):
            self.pins[name] = Pin(assignments[name], output=True, initial=name == 'enable')

    def move(self, steps=600, step_delay=0.01, direction="cw"):
        """One distance unit = one full step = one STEP rising edge.

        steps is an exact integer count in either direction, with no rounding.
        step_delay is seconds per full step (HIGH + LOW), not a distance unit.

        Tie MODE0/1/2 LOW for full steps. I2C transfers and Linux scheduling add
        overhead; this is suitable for slow conveyors, not precise pulse timing.
        """
        if type(steps) is not int or steps < 0:
            raise ValueError("Use a nonnegative integer full-step count; fractions are not rounded.")
        if type(step_delay) not in (int, float) or not isfinite(step_delay) or step_delay < 2 * MIN_PULSE_SECONDS:
            raise ValueError("Step period must be finite and at least 4 microseconds.")
        if direction not in ('cw', 'ccw'):
            raise ValueError("Direction must be cw or ccw.")
        if len(self.pins) != 4:
            raise RuntimeError("Call setup_pins before moving the stepper.")
        if steps == 0:
            return
        try:
            self.pins['direction'].write(direction == 'cw')
            self.pins['sleep'].write(True)
            self.pins['enable'].write(False)
            sleep(WAKE_SECONDS)  # Also satisfies DIR and ENABLE setup time.
            for _ in range(steps):
                self.pins['step'].write(True)
                sleep(step_delay / 2)
                self.pins['step'].write(False)
                sleep(step_delay / 2)
        finally:
            self.stop()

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
         steps=600, step_delay=0.01, direction="ccw", duration=None):
    motor = StepperMotor()
    try:
        if duration is not None:
            if type(duration) not in (int, float) or not isfinite(duration) or duration <= 0 or type(steps) is not int or steps <= 0:
                raise ValueError("Use a positive duration and integer step count.")
            step_delay = duration / steps
        motor.setup_pins(step_pin=step_pin, dir_pin=dir_pin,
                         enable_pin=enable_pin, sleep_pin=sleep_pin)
        motor.move(steps=steps, step_delay=step_delay, direction=direction)
    except KeyboardInterrupt:
        print("\nProgram ended.")
    finally:
        motor.close()


if __name__ == "__main__":
    main()
