"""MG996R positional servo: 50 Hz PWM, logical 0 degrees at the resting position."""
if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

from math import isfinite
from time import sleep
from .pins import pi_gpio, require_pi

SERVO_PIN = 13  # BCM13, physical header pin 33. Native GPIO PWM only.
FREQUENCY = 50
REST_ANGLE = 0.0
ANGLE = -100.0  # Working command for stirring; extended travel is uncalibrated.
DURATION = 3.0
SETTLE_SECONDS = 0.5

# Measured angle/duty pairs from lab5. Edit after checking the mounted mechanism.
# The servo's logical zero is the measured neutral position, not zero duty.
CALIBRATION = ((-83.0, 3.2), (-30.0, 5.35), (0.0, 7.5), (18.0, 9.5),
               (30.0, 9.65), (33.0, 9.85), (37.0, 10.0), (75.0, 11.3))
# Command limits are not measured mechanical travel limits.
MIN_ANGLE = -140.0
MAX_ANGLE = 140.0
# Bound estimated commands rather than extrapolating to invalid/negative pulses.
# These are chosen command bounds, not a guarantee of clearance on this servo.
MIN_PULSE_US = 500
MAX_PULSE_US = 2500


def angle_to_duty(angle):
    """Preserve measured positions; estimate extended angles with bounded PWM.

    Outside the lab range, extend the nearest end segment. Pulse saturation
    means some larger angle commands produce the same output, not extra travel.
    """
    if type(angle) not in (int, float) or not isfinite(angle) or not MIN_ANGLE <= angle <= MAX_ANGLE:
        raise ValueError(f"Servo angle must be {MIN_ANGLE:g} to {MAX_ANGLE:g} degrees.")
    # Below the first point, use the first segment; above the last, use the last.
    for (a0, d0), (a1, d1) in zip(CALIBRATION, CALIBRATION[1:]):
        if angle <= a1:
            break
    duty = d0 + (angle-a0) * (d1-d0) / (a1-a0)
    min_duty = MIN_PULSE_US * FREQUENCY / 10000
    max_duty = MAX_PULSE_US * FREQUENCY / 10000
    return max(min_duty, min(max_duty, duty))


class Servo:
    def __init__(self):
        self.gpio = self.pwm = None
        self.claimed = False
        self.angle = None

    def setup_pins(self, pin=SERVO_PIN, rest_angle=REST_ANGLE, settle_seconds=SETTLE_SECONDS):
        require_pi(pin, 'MG996R servo')
        angle_to_duty(rest_angle)
        if not isfinite(settle_seconds) or settle_seconds < 0:
            raise ValueError('Servo settling time must be finite and nonnegative.')
        self.pin, self.rest_angle, self.settle_seconds = pin, rest_angle, settle_seconds
        self.gpio = GPIO = pi_gpio()
        GPIO.setup(pin, GPIO.OUT, initial=GPIO.LOW)
        self.claimed = True
        self.pwm = GPIO.PWM(pin, FREQUENCY)
        self.pwm.start(0)
        self.move_to(rest_angle)

    def set_angle(self, angle):
        """Command an angle and keep sending pulses until another angle or close()."""
        duty = angle_to_duty(angle)
        if self.pwm is None:
            raise RuntimeError('Call setup_pins before moving the servo.')
        self.pwm.ChangeDutyCycle(duty)
        self.angle = angle

    def move_to(self, angle):
        self.set_angle(angle)
        sleep(self.settle_seconds)

    def rest(self):
        self.move_to(self.rest_angle)

    def run(self, angle=ANGLE, duration=DURATION):
        """Move, hold for duration seconds, then return to the resting angle."""
        angle_to_duty(angle)
        if not isfinite(duration) or duration < 0:
            raise ValueError('Servo hold duration must be finite and nonnegative.')
        try:
            self.move_to(angle)
            sleep(duration)
        finally:
            self.rest()

    def close(self):
        # Return while PWM is still active, then stop PWM before releasing GPIO.
        try:
            if self.pwm is not None and self.angle != self.rest_angle:
                self.rest()
        finally:
            try:
                if self.pwm is not None:
                    pwm, self.pwm = self.pwm, None
                    try:
                        pwm.stop()
                    finally:
                        del pwm
            finally:
                if self.claimed:
                    try:
                        self.gpio.output(self.pin, self.gpio.LOW)
                    finally:
                        self.gpio.cleanup(self.pin)
                        self.claimed = False





def main(pin=SERVO_PIN, angle=ANGLE, duration=DURATION, rest_angle=REST_ANGLE,
         settle_seconds=SETTLE_SECONDS):
    servo = Servo()
    try:
        servo.setup_pins(pin=pin, rest_angle=rest_angle, settle_seconds=settle_seconds)
        servo.run(angle=angle, duration=duration)
    except KeyboardInterrupt:
        pass
    finally:
        servo.close()


if __name__ == '__main__':
    main()
