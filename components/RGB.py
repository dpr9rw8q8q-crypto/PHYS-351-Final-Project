"""Adafruit #3350 RGB button control. Assisted by ChatGPT."""

# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"


import argparse
from time import sleep

from .pins import Pin, expander

# Direct common-anode RGB button at 3.3 V: LOW lights a color.
RGB_RED_PIN = expander(1)
RGB_GREEN_PIN = expander(2)
RGB_BLUE_PIN = expander(3)
BUTTON_PIN = expander(4)
RGB_ACTIVE_HIGH = False  # Direct LED cathodes: LOW = on, HIGH = off.


class RGBLight:
    def __init__(self):
        self.channels = []
        self.button = None
        self.active_high = True

    COLORS = {
        "red": (1, 0, 0),
        "green": (0, 1, 0),
        "blue": (0, 0, 1),
        "yellow": (1, 1, 0),
        "cyan": (0, 1, 1),
        "magenta": (1, 0, 1),
        "white": (1, 1, 1),
    }

    def setup_pins(self, red=RGB_RED_PIN, green=RGB_GREEN_PIN, blue=RGB_BLUE_PIN,
                   active_high=RGB_ACTIVE_HIGH, *, button=BUTTON_PIN):
        assignments = [red,green,blue] + ([] if button is None else [button])
        if len(set(assignments)) != len(assignments):
            raise ValueError("RGB and button signals must use distinct pins.")
        self.active_high = active_high
        self.channels = []
        for pin in (red, green, blue):
            self.channels.append(Pin(pin, output=True, initial=not active_high))
        # Use an external 10 kΩ pull-up to 3.3 V on the switch input.
        self.button = Pin(button) if button is not None else None

    def is_pressed(self):
        """Read the momentary switch. Pressing connects the input to GND."""
        if self.button is None:
            raise RuntimeError("No switch input configured.")
        return not self.button.read()

    def set_color(self, color):
        """Set a named color or a legacy index (0–6)."""
        if type(color) is int and 0 <= color < len(self.COLORS):
            color = tuple(self.COLORS)[color]
        if not isinstance(color, str) or color.lower() not in self.COLORS:
            raise ValueError("Choose red, green, blue, yellow, cyan, magenta, or white.")
        for pin, enabled in zip(self.channels, self.COLORS[color.lower()]):
            pin.write(bool(enabled) == self.active_high)

    def on(self, color="blue", duration=None):
        """Light the ring until off(), or for duration seconds if given."""
        self.set_color(color)
        if duration is not None:
            try:
                sleep(duration)
            finally:
                self.off()

    def off(self):
        for pin in self.channels:
            pin.write(not self.active_high)

    def close(self):
        first_error = None
        for pin in self.channels:
            try:
                pin.write(not self.active_high)
            except Exception as error:
                first_error = first_error or error
            try:
                # Preserve the inactive level for either driver polarity.
                pin.close(value=not self.active_high)
            except Exception as error:
                first_error = first_error or error
        if self.button is not None:
            try:
                self.button.close()
            except Exception as error:
                first_error = first_error or error
        if first_error is not None:
            raise first_error






# Test

def main(argv=None):
    parser = argparse.ArgumentParser(description='RGB button on AW9523 0x58: R1/G2/B3, switch4.')
    parser.add_argument('--diagnostic', action='store_true', help='cycle colors first and print the raw switch level every second')
    args = parser.parse_args(argv)
    light = RGBLight()
    try:
        light.setup_pins()
        print(f'RGB pins: red={RGB_RED_PIN}, green={RGB_GREEN_PIN}, blue={RGB_BLUE_PIN}; switch={BUTTON_PIN}', flush=True)
        print('Direct 3.3 V common-anode wiring: LOW lights a color, HIGH switches it off.' if not RGB_ACTIVE_HIGH else 'Active-HIGH driver wiring.', flush=True)
        print('Switch needs a 10 kΩ pull-up to 3.3 V, with its other contact to GND.', flush=True)
        if args.diagnostic:
            for color in ('red','green','blue'):
                print(f'LED test: {color}', flush=True)
                light.set_color(color)
                sleep(1)
            light.off()
        print("Blue = idle; green = pressed. Ctrl+C to stop.", flush=True)
        last = None
        ticks = 0
        while True:
            pressed = light.is_pressed()
            if pressed != last:
                light.on(color="green" if pressed else "blue")
                last = pressed
                print(f'Button: {"PRESSED" if pressed else "released"} · raw={int(not pressed)}', flush=True)
            elif args.diagnostic and ticks % 20 == 0:
                print(f'Button raw={int(not pressed)} (released=1, pressed=0)', flush=True)
            ticks += 1
            sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        light.close()


if __name__ == "__main__":
    main()
