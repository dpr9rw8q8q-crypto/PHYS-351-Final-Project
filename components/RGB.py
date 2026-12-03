"""Adafruit #3350 RGB button control. Assisted by ChatGPT."""

# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"


from time import sleep

from .pins import Pin, LEDOutput, ExpanderPin, expander, check_pin_assignments

# RGB channels on the shared 0x58 expander; select polarity for the wiring.
RGB_RED_PIN = expander(1)
RGB_GREEN_PIN = expander(2)
RGB_BLUE_PIN = expander(3)
BUTTON_PIN = expander(4)

RGB_ACTIVE_HIGH = False  # False for direct common-anode cathodes; True for active-HIGH drivers.
RGB_IDLE_COLOR = "yellow"
RGB_PRESSED_COLOR = "cyan"
RGB_POLL_INTERVAL = 0.01


class RGBLight:
    def __init__(self):
        self.channels = []
        self.button = None
        self.active_high = RGB_ACTIVE_HIGH
        self._color = None
        self._levels = None
        self.dimming = False

    COLORS = {
        "red": (255, 0, 0),
        "green": (0, 255, 0),
        "blue": (0, 0, 255),
        "yellow": (255, 255, 0),
        "cyan": (0, 255, 255),
        "magenta": (255, 0, 255),
        "white": (255, 255, 255),
        "orange": (255, 70, 0),
        "purple": (110, 0, 255),
        "pink": (255, 25, 90),
        "lime": (100, 255, 0),
        "warm_white": (255, 140, 70),
        "off": (0, 0, 0),
    }

    def setup_pins(self, red=RGB_RED_PIN, green=RGB_GREEN_PIN, blue=RGB_BLUE_PIN,
                   active_high=RGB_ACTIVE_HIGH, *, button=BUTTON_PIN):
        signals = dict(red=red, green=green, blue=blue)
        if button is not None:
            signals['button'] = button
        check_pin_assignments(**signals)
        self.active_high = active_high
        self._color = None
        self._levels = None
        self.dimming = not active_high and all(isinstance(pin, ExpanderPin) for pin in (red,green,blue))
        self.channels = []
        for pin in (red, green, blue):
            channel = LEDOutput(pin) if self.dimming else Pin(pin, output=True, initial=not active_high)
            self.channels.append(channel)
        # Use an external 10 kΩ pull-up to 3.3 V on the switch input.
        self.button = Pin(button) if button is not None else None

    def is_pressed(self):
        """Read the momentary switch. Pressing connects the input to GND."""
        if self.button is None:
            raise RuntimeError("No switch input configured.")
        return not self.button.read()

    def set_color(self, color):
        """Select a named color (or legacy index 0–6)."""
        if type(color) is int and 0 <= color < 7:
            color = tuple(self.COLORS)[color]
        if not isinstance(color, str) or color.lower() not in self.COLORS:
            raise ValueError('Choose a supported RGB color.')
        color = color.lower()
        if color == self._color:
            return
        self.set_rgb(*self.COLORS[color])
        self._color = color

    def set_rgb(self, red, green, blue):
        """Mix channel brightness values 0–255; zero is off.

        Direct common-anode expander wiring uses hardware LED current dimming.
        Digital GPIO/driver wiring supports only 0 or 255 on each channel.
        """
        levels = (red, green, blue)
        if any(type(value) is not int or not 0 <= value <= 255 for value in levels):
            raise ValueError('Use integer RGB brightness values from 0 to 255.')
        if len(self.channels) != 3:
            raise RuntimeError('Call setup_pins before setting a color.')
        if not self.dimming and any(value not in (0,255) for value in levels):
            raise ValueError('Brightness mixing requires direct common-anode LEDs on three expander channels.')
        if levels == self._levels:
            return
        self._color = self._levels = None
        # Switch unwanted channels off before enabling the new ones.
        for pin, brightness in sorted(zip(self.channels, levels), key=lambda item:item[1]):
            if self.dimming:
                pin.set_brightness(brightness)
            else:
                pin.write(bool(brightness) == self.active_high)
        self._levels = levels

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
        self._color = self._levels = None
        for pin in self.channels:
            pin.write(not self.active_high)

    def close(self):
        self._color = self._levels = None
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
