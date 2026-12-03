"""Adafruit #3350 RGB button control. Assisted by ChatGPT."""

# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"


from time import sleep

from .pins import Pin, expander, check_pin_assignments

# RGB channels on the shared 0x58 expander; select polarity for the wiring.
RGB_RED_PIN = expander(1)
RGB_GREEN_PIN = expander(2)
RGB_BLUE_PIN = expander(3)
BUTTON_PIN = expander(4)

RGB_ACTIVE_HIGH = False  # False for direct common-anode cathodes; True for active-HIGH drivers.
RGB_IDLE_COLOR = "green"
RGB_PRESSED_COLOR = "blue"
RGB_POLL_INTERVAL = 0.005


class RGBLight:
    def __init__(self):
        self.channels = []
        self.button = None
        self.active_high = RGB_ACTIVE_HIGH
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
        signals = dict(red=red, green=green, blue=blue)
        if button is not None:
            signals['button'] = button
        check_pin_assignments(**signals)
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
        previous = self.COLORS.get(self._color)
        self._color = None
        # Update only changed channels, switching old colors off first.
        channels = [(pin, enabled) for index, (pin, enabled) in
                    enumerate(zip(self.channels, self.COLORS[color]))
                    if previous is None or previous[index] != enabled]
        for pin, enabled in sorted(channels, key=lambda item: item[1]):
            pin.write(bool(enabled) == self.active_high)
        self._color = color

    def update_button(self, idle_color=RGB_IDLE_COLOR, pressed_color=RGB_PRESSED_COLOR):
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


# Test uses the same defaults as update_button() and the shortcut tester.
def main(red=RGB_RED_PIN, green=RGB_GREEN_PIN, blue=RGB_BLUE_PIN,
         button=BUTTON_PIN, active_high=RGB_ACTIVE_HIGH,
         idle_color=RGB_IDLE_COLOR, pressed_color=RGB_PRESSED_COLOR):
    light = RGBLight()
    try:
        light.setup_pins(red=red, green=green, blue=blue, button=button, active_high=active_high)
        print(f"{idle_color} = released; {pressed_color} = pressed. Ctrl+C to stop.", flush=True)
        while True:
            if button is None:
                light.set_color(idle_color)
            else:
                light.update_button(idle_color=idle_color, pressed_color=pressed_color)
            sleep(RGB_POLL_INTERVAL)
    except KeyboardInterrupt:
        pass
    finally:
        light.close()


if __name__ == "__main__":
    main()
