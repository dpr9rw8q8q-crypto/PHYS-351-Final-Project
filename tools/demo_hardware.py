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

    def get_pin(self, number):
        if number not in self.pins:
            self.pins[number] = DemoPin()
        return self.pins[number]
