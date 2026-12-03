"""Digital pins: use a BCM integer or expander(0..15) in component settings.

Made with assistance from ChatGPT 6.1 Sol
"""

# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"


from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import time

from .drivers.AW9523B import ADDRESS, AW9523B


@dataclass(frozen=True)
class ExpanderPin:
    number: int
    address: int


def expander(number, *, address=ADDRESS):
    """Declare channel 0–15 on the project's AW9523 at fixed address 0x58."""
    if type(number) is not int or not 0 <= number <= 15:
        raise ValueError("Use an expander pin from 0 to 15.")
    if type(address) is not int or address != ADDRESS:
        raise ValueError("The expander board uses fixed address 0x58.")
    return ExpanderPin(number, address)


@lru_cache(maxsize=None)
def _board(address):
    board = AW9523B()
    board.setup_pins(address)
    return board


def pi_gpio():
    import RPi.GPIO as GPIO

    model_path = Path('/proc/device-tree/model')
    if model_path.exists() and 'Raspberry Pi 5' in model_path.read_text(errors='replace'):
        if not hasattr(GPIO, 'lgpio'):
            raise RuntimeError('Pi 5 requires rpi-lgpio (imported as RPi.GPIO), not the original RPi.GPIO package. See README Pi 5 setup.')
    GPIO.setmode(GPIO.BCM)
    return GPIO


def require_pi(pin, signal):
    if type(pin) is not int:
        raise ValueError(f"{signal} needs a native Pi BCM pin for timing.")
    if not 0 <= pin <= 27:
        raise ValueError(f"{signal}: use a BCM GPIO number from 0 to 27, not a physical header position.")
    return pin


def check_pin_assignments(**signals):
    """Reject duplicate wiring and I2C conflicts before claiming any GPIO."""
    used = {}
    assignments = []
    for name, assignment in signals.items():
        for value in assignment if isinstance(assignment, (tuple, list)) else (assignment,):
            if not isinstance(value, ExpanderPin):
                require_pi(value, name)
            if value in used:
                raise ValueError(f"Pin conflict: {name} and {used[value]} both use {value}.")
            used[value] = name
            assignments.append(value)
    if any(isinstance(value, ExpanderPin) for value in assignments):
        if any(type(value) is int and value in (2,3) for value in assignments):
            raise ValueError('BCM GPIO 2/3 are reserved for I2C when the AW9523B is used.')


class Pin:
    """GPIO-style digital input or output on either board."""

    def __init__(self, assignment, *, output=False, initial=False):
        self.assignment = assignment
        self.output = output
        if isinstance(assignment, ExpanderPin):
            self.io = _board(assignment.address).get_pin(assignment.number)
            if output:
                # Preload the output latch before enabling the driver.
                self.io.value = bool(initial)
                self.io.switch_to_output(value=bool(initial))
            else:
                self.io.switch_to_input()
        else:
            require_pi(assignment, "Digital pin")
            try:
                self.gpio = gpio = pi_gpio()
                if output:
                    gpio.setup(assignment, gpio.OUT, initial=int(bool(initial)))
                else:
                    gpio.setup(assignment, gpio.IN)
            except Exception as error:
                # lgpio.error inherits Exception directly, so main's RuntimeError
                # handler would otherwise miss it. Keep the original traceback.
                mode = "output" if output else "input"
                hint = ""
                if "busy" in str(error).lower():
                    hint = (" This GPIO is already claimed. Close other hardware tests "
                            "and check gpioinfo for a process or kernel driver using it. "
                            "Do not force-release a pin used by the touchscreen.")
                raise RuntimeError(
                    f"Cannot configure BCM GPIO {assignment} as {mode}: {error}.{hint}"
                ) from error

    def read(self):
        if isinstance(self.assignment, ExpanderPin):
            return bool(self.io.value)
        return bool(self.gpio.input(self.assignment))

    def write(self, value):
        if not self.output:
            raise ValueError("Configure the pin as an output before writing.")
        if isinstance(self.assignment, ExpanderPin):
            self.io.value = bool(value)
        else:
            self.gpio.output(self.assignment, int(bool(value)))

    def close(self, *, value=False):
        if isinstance(self.assignment, ExpanderPin):
            if self.output:
                # Keep the requested inactive level instead of leaving outputs floating.
                self.io.value = bool(value)
            else:
                self.io.switch_to_input()
        else:
            try:
                if self.output:
                    self.gpio.output(self.assignment, int(bool(value)))
            finally:
                self.gpio.cleanup(self.assignment)



class LEDOutput:
    """Dimmable, active-LOW LED cathode on the AW9523 (not a motor output)."""

    def __init__(self, assignment):
        if not isinstance(assignment, ExpanderPin):
            raise ValueError('LED dimming requires an expander channel.')
        self.assignment = assignment
        self.board = _board(assignment.address)
        self.digital = Pin(assignment, output=True, initial=True)
        try:
            self.board.configure_led(assignment.number)
        except BaseException:
            self.close()
            raise

    def set_brightness(self, brightness):
        self.board.set_led_current(self.assignment.number, brightness)

    def write(self, value):
        # Keep digital active-LOW semantics for off() and existing RGB code.
        self.set_brightness(0 if value else 255)

    def close(self, *, value=True):
        try:
            self.board.disable_led(self.assignment.number)
        finally:
            self.digital.close(value=True)


def main(pin=None, mode="pulse", duration=3):
    """Test a digital pin: timed HIGH, or read continuously until stopped."""
    if mode not in ('pulse', 'read'):
        raise ValueError('Choose pulse or read mode.')
    device = None
    try:
        device = Pin(expander(0) if pin is None else pin, output=mode=='pulse', initial=False)
        if mode == 'pulse':
            device.write(True)
            print('Output HIGH', flush=True)
            time.sleep(duration)
        else:
            while True:
                print('Input:', int(device.read()), flush=True)
                time.sleep(.2)
    except KeyboardInterrupt:
        print('Digital pin test stopped.', flush=True)
    finally:
        if device is not None:
            device.close()


if __name__ == '__main__':
    main()
