"""Adafruit #3350 RGB button control. Assisted by ChatGPT."""

# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"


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
        self._color = None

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
        self._color = None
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
        if len(self.channels) != 3:
            raise RuntimeError("Call setup_pins before setting a color.")
        color = color.lower()
        if color == self._color:
            return
        self._color = None
        # Switch unwanted channels off before lighting the new color, avoiding
        # a brief mixed-color flash during the separate I2C writes.
        channels = list(zip(self.channels, self.COLORS[color]))
        for pin, enabled in sorted(channels, key=lambda item: item[1]):
            pin.write(bool(enabled) == self.active_high)
        self._color = color

    def update_button(self, idle_color="blue", pressed_color="green"):
        """Call in your main loop; show pressed_color only while held.

        Returns the current pressed state. No sleeps or waiting inside this
        method: releasing restores idle_color on the next call.
        """
        pressed = self.is_pressed()
        self.set_color(pressed_color if pressed else idle_color)
        return pressed

    def on(self, color="blue", duration=None):
        """Light the ring until off(), or for duration seconds if given."""
        self.set_color(color)
        if duration is not None:
            try:
                sleep(duration)
            finally:
                self.off()

    def off(self):
        self._color = None
        for pin in self.channels:
            pin.write(not self.active_high)

    def close(self):
        self._color = None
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




# Test: blue when released, green while pressed.
def main():
    light = RGBLight()
    try:
        light.setup_pins()
        print("White = released; magenta = pressed. Ctrl+C to stop.")
        while True:
            light.update_button(idle_color="white", pressed_color="magenta")
            sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        light.close()


if __name__ == "__main__":
    main()
