# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

from .pins import ExpanderPin, Pin, expander, pi_gpio, require_pi
from time import sleep
from math import isfinite

# BCM GPIO for PWM; expander(0..15) for full on/off only.
DC_PWM_PIN = 12


class DCMotor:
    def __init__(self):
        # Pins are configured separately before using the component.
        self.digital = None
        self.pwm = None
        self.gpio = None
        self.pin = None
        self.claimed = False

    def setup_pins(self, pin=DC_PWM_PIN, freq=10):
        if not isfinite(freq) or freq <= 0:
            raise ValueError("PWM frequency must be positive and finite.")
        self.pin = pin
        self.digital = Pin(pin, output=True) if isinstance(pin, ExpanderPin) else None
        if self.digital is not None:
            return
        require_pi(pin, "DC motor")
        self.gpio = GPIO = pi_gpio()
        GPIO.setup(pin, GPIO.OUT, initial=GPIO.LOW)
        self.claimed = True
        self.pwm = GPIO.PWM(pin, freq)
        self.pwm.start(0)

    def start(self, freq=10, dc=50):
        """Run continuously; dc is a percentage from 0 to 100.

        Args:
            freq (float): Frequency in Hz.
            dc (float): Duty cycle percentage (0–100).
        """
        if not isfinite(freq) or freq <= 0 or not isfinite(dc) or not 0 <= dc <= 100:
            raise ValueError("Use a positive finite frequency and duty from 0 to 100.")
        if self.digital is not None:
            if dc not in (0, 100):
                raise ValueError("DC motor speed control uses PWM; choose a Pi pin or 0/100%.")
            self.digital.write(dc == 100)
            return
        if self.pwm is None:
            raise RuntimeError("Call setup_pins before starting the motor.")
        self.pwm.ChangeFrequency(freq)
        self.pwm.ChangeDutyCycle(dc)

    def run(self, freq, dc, duration):
        """Run for duration seconds, then stop.

        Args:
            freq (float): Frequency in Hz.
            dc (float): Duty cycle percentage (0–100).
            duration (float): Duration in seconds.
        """
        if not isfinite(duration) or duration < 0:
            raise ValueError("Duration must be finite and nonnegative.")
        try:
            self.start(freq, dc)
            sleep(duration)
        finally:
            self.stop()

    def stop(self):
        """Stop the motor and set duty cycle to 0."""
        if self.digital is not None:
            self.digital.write(False)
        elif self.pwm is not None:
            self.pwm.ChangeDutyCycle(0)

    def close(self):
        # Destroy the rpi-lgpio PWM object while the GPIO is still claimed.
        # Its destructor calls stop() too; releasing the GPIO first causes errors.
        try:
            self.stop()
        finally:
            if self.digital is not None:
                self.digital.close()
                self.digital = None
            else:
                try:
                    if self.pwm is not None:
                        pwm = self.pwm
                        self.pwm = None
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


# Test

def main(pin=DC_PWM_PIN, freq=10, dc=None, duration=5):
    motor = DCMotor()
    try:
        motor.setup_pins(pin=pin, freq=freq)
        if dc is None:
            dc = 100 if motor.digital else 50
        motor.run(freq=freq, dc=dc, duration=duration)
    except KeyboardInterrupt:
        print("\nProgram ended.")
    finally:
        motor.close()


if __name__ == "__main__":
    main()
