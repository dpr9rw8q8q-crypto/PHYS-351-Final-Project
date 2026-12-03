"""AW9523B GPIO helper and terminal test. Run python3 -m components.drivers.AW9523B --help."""

# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "components.drivers"


import argparse

ADDRESS = 0x58
ADDRESSES = (ADDRESS,)

WIRING = """AW9523B -> Raspberry Pi (40-pin header)
  VIN/VCC -> 3.3 V (pin 1)
  GND     -> GND (pin 6)
  SDA     -> GPIO2 / SDA (pin 3)
  SCL     -> GPIO3 / SCL (pin 5)

Share SDA and SCL with other I2C devices, each at a unique address.
Do not use GPIO2 or GPIO3 for unrelated signals while using I2C.
Project expander address: fixed at 0x58.
INT and RST are optional on the Adafruit breakout.
expander(n) in components.pins uses 0x58 directly without auto-detection.
Expander pins 0-15 are separate from the Pi's GPIO numbers.
For a button, use an external 10 kΩ pull-up to 3.3 V and switch to GND.
Digital I/O uses GPIO mode; direct RGB LEDs also support 8-bit current dimming.
Use Pi pins for precise pulses or PWM to motor drivers.
Use a driver for motors, servos, or solenoids; don't power them from the board.
"""


def open_i2c():
    """Open Blinka's default I2C bus, supporting older board modules too."""
    import board

    factory = getattr(board, 'I2C', None)
    if callable(factory):
        return factory()
    if not hasattr(board, 'SCL') or not hasattr(board, 'SDA'):
        location = getattr(board, '__file__', '(unknown location)')
        raise RuntimeError(
            f'Imported board from {location}, but it has no I2C or SCL/SDA pins. '
            'Check for a local board.py or the unrelated board package shadowing '
            'Adafruit Blinka. Install adafruit-blinka in the Python environment '
            'used to run this command.'
        )
    import busio
    return busio.I2C(board.SCL, board.SDA)


def scan_i2c():
    i2c = open_i2c()
    if not i2c.try_lock():
        raise RuntimeError("I2C bus is busy; stop other tests and retry.")
    try:
        return i2c.scan()
    finally:
        i2c.unlock()


def detect_aw9523():
    """Check chip ID at fixed address 0x58 without resetting any pins."""
    i2c = open_i2c()
    if not i2c.try_lock():
        raise RuntimeError('I2C bus is busy; stop other hardware apps and retry.')
    try:
        chip_id = bytearray(1)
        try:
            # Read identity only: discovery must not reset output modes.
            i2c.writeto_then_readfrom(ADDRESS, bytes([0x10]), chip_id)
        except OSError:
            return []
        return [ADDRESS] if chip_id[0] == 0x23 else []
    finally:
        i2c.unlock()


def parse_address(value):
    try:
        address = int(value, 0)
    except ValueError:
        raise argparse.ArgumentTypeError('The expander board uses fixed address 0x58.')
    if address not in ADDRESSES:
        raise argparse.ArgumentTypeError('The expander board uses fixed address 0x58.')
    return address


class AW9523B:
    def __init__(self):
        self.expander = None

    def setup_pins(self, address=ADDRESS):
        """Initialize the board once. The driver resets all pins to inputs."""
        if type(address) is not int or address != ADDRESS:
            raise ValueError('The expander board uses fixed address 0x58.')
        import adafruit_aw9523
        self.expander = adafruit_aw9523.AW9523(open_i2c(), address=address)

    def get_pin(self, number):
        """Return a GPIO-style pin with switch_to_input/output and .value."""
        if not 0 <= number <= 15:
            raise ValueError("Use an expander pin from 0 to 15.")
        if self.expander is None:
            raise RuntimeError("Call setup_pins() first.")
        return self.expander.get_pin(number)

    def configure_led(self, number):
        """Enable one current-sink LED channel, leaving other pins unchanged."""
        self.get_pin(number)  # Validate the channel and initialized board.
        mask = 1 << number
        # Do not silently use full current with an older library lacking this property.
        if not hasattr(self.expander, 'constant_current_range'):
            raise RuntimeError('Update adafruit-circuitpython-aw9523: LED current-range control is required.')
        # Lowest range: approximately 9.3 mA full scale, not the 37 mA default.
        self.expander.constant_current_range = 3
        self.expander.set_constant_current(number, 0)
        self.expander.LED_modes |= mask
        self.expander.directions |= mask

    def set_led_current(self, number, brightness):
        if type(brightness) is not int or not 0 <= brightness <= 255:
            raise ValueError('LED brightness must be an integer from 0 to 255.')
        self.get_pin(number)
        self.expander.set_constant_current(number, brightness)

    def disable_led(self, number):
        """Stop sinking LED current and restore the channel as digital HIGH."""
        self.get_pin(number)
        mask = 1 << number
        try:
            self.expander.set_constant_current(number, 0)
        finally:
            try:
                self.expander.outputs |= mask  # Preload OFF before GPIO mode.
            finally:
                self.expander.LED_modes &= ~mask
                self.expander.directions |= mask


def main():
    parser = argparse.ArgumentParser(
        description="Print AW9523B wiring, scan I2C, or read/write a digital pin.",
        epilog="Each read/write test initializes the board and resets its pin modes.",
    )
    parser.add_argument("--address", type=parse_address, default=ADDRESS, metavar="0x58",
                        help="fixed project expander address: 0x58")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("wiring", help="show the wiring without hardware")
    commands.add_parser("scan", help="list responding I2C addresses")
    commands.add_parser("detect", help="identify connected AW9523 boards without changing outputs")
    for name in ("read", "write"):
        command = commands.add_parser(name, help=f"{name} an expander pin")
        command.add_argument("pin", type=int, choices=range(16), metavar="0-15")
        if name == "write":
            command.add_argument("value", type=int, choices=(0, 1))

    args = parser.parse_args()
    if args.command in (None, "wiring"):
        print(WIRING)
        return

    try:
        if args.command == "detect":
            addresses = detect_aw9523()
            print("AW9523 boards:", " ".join(f"0x{addr:02X}" for addr in addresses) or "none")
            return

        if args.command == "scan":
            addresses = scan_i2c()
            print("I2C addresses:", " ".join(f"0x{addr:02X}" for addr in addresses) or "none")
            for addr in addresses:
                if addr in ADDRESSES:
                    print(f"0x{addr:02X} is the configured expander address.")
            return

        board_io = AW9523B()
        address = args.address
        print(f"Using AW9523 at 0x{address:02X}")
        board_io.setup_pins(address)
        pin = board_io.get_pin(args.pin)
        if args.command == "read":
            pin.switch_to_input()
            value = int(pin.value)
        else:
            value = args.value
            pin.switch_to_output(value=bool(value))
        print(f"Expander pin {args.pin}: {value} ({'HIGH' if value else 'LOW'})")

    except ImportError as error:
        parser.exit(1, f"{error}\nInstall on the Pi: python3 -m pip install "
                    "adafruit-blinka adafruit-circuitpython-aw9523\n")
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"I2C error: {error}\nCheck I2C is enabled, then check wiring and address.\n")


if __name__ == "__main__":
    main()
