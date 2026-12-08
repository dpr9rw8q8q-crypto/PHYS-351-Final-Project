"""In-memory GPIO/I2C endpoints for exercising the real component drivers."""


class DemoPWM:
    def __init__(self, pin, frequency):
        self.pin = pin
        self.frequency = frequency
        self.duty = 0

    def start(self, duty):
        self.duty = duty

    def ChangeDutyCycle(self, duty):
        self.duty = duty

    def ChangeFrequency(self, frequency):
        self.frequency = frequency

    def stop(self):
        self.duty = 0


class DemoGPIO:
    BCM = 11
    OUT = 0
    IN = 1
    LOW = 0
    HIGH = 1

    def __init__(self):
        self.levels = {}

    def setup(self, pin, mode, initial=0):
        self.levels[pin] = initial

    def output(self, pin, value):
        self.levels[pin] = int(bool(value))

    def input(self, pin):
        return self.levels.get(pin, 0)

    def cleanup(self, pin):
        self.levels.pop(pin, None)

    def PWM(self, pin, frequency):
        return DemoPWM(pin, frequency)


class DemoPin:
    def __init__(self):
        self.value = False

    def switch_to_output(self, value=False):
        self.value = value

    def switch_to_input(self):
        pass


class DemoExpander:
    def __init__(self):
        self.pins = {}
        self.led_channels = set()
        self.brightness = {}

    def get_pin(self, number):
        if number not in self.pins:
            self.pins[number] = DemoPin()
        return self.pins[number]

    def configure_led(self, number):
        self.led_channels.add(number)
        self.set_led_current(number, 0)

    def set_led_current(self, number, brightness):
        self.brightness[number] = brightness
        self.get_pin(number).value = brightness == 0

    def disable_led(self, number):
        self.set_led_current(number, 0)
        self.led_channels.discard(number)


class DemoLGPIO:
    """Sensor GPIO endpoint; demo.py supplies the simulated distances."""
    BOTH_EDGES = 3
    SET_PULL_DOWN = 64

    def __init__(self, gpio):
        self.gpio = gpio
        self.claimed = set()

    def gpiochip_open(self, number):
        return 0

    def gpio_claim_output(self, chip, pin, level=0):
        self.claimed.add(pin)
        self.gpio.setup(pin, self.gpio.OUT, initial=level)

    def gpio_claim_alert(self, chip, pin, edges, lFlags=0):
        self.claimed.add(pin)
        self.gpio.setup(pin, self.gpio.IN)

    def gpio_set_debounce_micros(self, chip, pin, micros):
        pass

    def callback(self, chip, pin, edges, function):
        self.on_edge = function
        return self

    def cancel(self):
        self.on_edge = None

    def gpio_read(self, chip, pin):
        return self.gpio.input(pin)

    def gpio_write(self, chip, pin, level):
        self.gpio.output(pin, level)

    def gpiochip_close(self, chip):
        for pin in self.claimed:
            self.gpio.cleanup(pin)
        self.claimed.clear()
