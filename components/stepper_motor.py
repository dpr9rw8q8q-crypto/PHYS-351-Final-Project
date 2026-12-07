# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

from .pins import Pin, expander, check_pin_assignments
from time import sleep
from math import isfinite

# Use BCM numbers or expander(0..15). Prefer Pi pins for faster stepping.
STEPPER_AIN1_PIN = expander(10)
STEPPER_AIN2_PIN = expander(11)
STEPPER_BIN1_PIN = expander(12)
STEPPER_BIN2_PIN = expander(13)
STEPPER_SLEEP_PIN = expander(14)

# Defines the GPIO pins for the stepper motor coils and sleep pin as constants.
STEPPER_PINS = (
    STEPPER_AIN1_PIN,
    STEPPER_AIN2_PIN,
    STEPPER_BIN1_PIN,
    STEPPER_BIN2_PIN
    )


class StepperMotor:
    # NEMA17: 200 full steps per revolution.
    FULL_STEP_TABLE = [
        # AIN1, AIN2, BIN1, BIN2
        # Pin0, Pin1, Pin2, Pin3
        [1, 0, 1, 0], # A+ B+
        [0, 1, 1, 0], # A- B+
        [0, 1, 0, 1], # A- B-
        [1, 0, 0, 1], # A+ B-
    ]

    def __init__(self):
        # Pins are configured separately before using the component.
        self.pins = []
        self.sleep_pin = None

    def setup_pins(self, pins=STEPPER_PINS, sleep_pin=STEPPER_SLEEP_PIN):
        if len(pins) != 4 or len(set((*pins,sleep_pin))) != 5:
            raise ValueError("Use four distinct coil pins and a separate sleep pin.")
        check_pin_assignments(coils=pins, sleep=sleep_pin)
        self.sleep_pin = Pin(sleep_pin, output=True)
        self.pins = []
        for pin in pins:
            self.pins.append(Pin(pin, output=True))
        self._phase = None

    def move(self, steps=600, step_delay=0.01, direction="cw"):
        """Move full steps, then release the coils and put the driver to sleep."""
        if type(steps) is not int or steps < 0 or not isfinite(step_delay) or step_delay <= 0:
            raise ValueError("Use nonnegative integer steps and a positive finite step delay.")
        if direction not in ('cw','ccw'):
            raise ValueError("Direction must be cw or ccw.")
        if self.sleep_pin is None or len(self.pins) != 4:
            raise RuntimeError("Call setup_pins before moving the stepper.")
        # Sets direction: either +1 or -1 for clockwise or counterclockwise rotation.
        step_direction = 1 if direction == "cw" else -1
        try:
            self.sleep_pin.write(True)
            for _ in range(steps):
                # Preserve phase across calls so successive moves remain continuous.
                if self._phase is None:
                    self._phase = 0 if direction == "cw" else 3
                else:
                    self._phase = (self._phase + step_direction) % 4
                state = self.FULL_STEP_TABLE[self._phase]
                for pin, value in zip(self.pins, state):
                    pin.write(value)
                sleep(step_delay)
        finally:
            self.stop()

    def stop(self):
        error = None
        for pin in (self.sleep_pin, *self.pins):
            if pin is not None:
                try:
                    pin.write(False)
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
        for pin in (*self.pins, self.sleep_pin):
            if pin is not None:
                try:
                    pin.close()
                except Exception as problem:
                    error = error or problem
        self.pins = []
        self.sleep_pin = None
        if error is not None:
            raise error


# Test

def main(pins=STEPPER_PINS, sleep_pin=STEPPER_SLEEP_PIN, steps=600,
         step_delay=0.01, direction="ccw", duration=None):
    motor = StepperMotor()
    try:
        if duration is not None:
            if not isfinite(duration) or duration <= 0 or steps <= 0:
                raise ValueError("Use a positive duration and step count.")
            step_delay = duration / steps
        motor.setup_pins(pins=pins, sleep_pin=sleep_pin)
        motor.move(steps=steps, step_delay=step_delay, direction=direction)
    except KeyboardInterrupt:
        print("\nProgram ended.")
    finally:
        motor.close()


if __name__ == "__main__":
    main()
