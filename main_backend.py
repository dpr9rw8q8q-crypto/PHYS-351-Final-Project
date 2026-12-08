"""Hardware helpers and drink calculations; edit the sequence/settings in main.py."""
import json
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from math import isfinite
from queue import Empty, Queue

from components.DC_motor import DC_PWM_PIN, DCMotor
from components.HCSR04 import HCSR04, HCSR04_ECHO_PIN, HCSR04_TRIG_PIN
from components.LIS3DH_SPI import CS_PIN, LIS3DH, validate_cs
from components.RGB import (
    BUTTON_PIN, RGB_ACTIVE_HIGH, RGB_BLUE_PIN, RGB_GREEN_PIN, RGB_RED_PIN, RGBLight,
)
from components.pins import check_pin_assignments, expander, require_pi
from components.valve import SolenoidValve
from components.servo import Servo, SERVO_PIN, REST_ANGLE, ANGLE, SETTLE_SECONDS, angle_to_duty
from components.stepper_motor import (
    STEPPER_STEP_PIN, STEPPER_DIR_PIN, STEPPER_ENABLE_PIN, STEPPER_SLEEP_PIN, StepperMotor,
)
from tools.component_feedback import ComponentFeedback
from tools.order_progress import update_stage
from website import RESULTS, update_progress, website_start


@dataclass
class Settings:
    """Editable machine configuration, supplied by main.py to each helper."""

    # RGB hardware and button timing.
    rgb_red: object = RGB_RED_PIN
    rgb_green: object = RGB_GREEN_PIN
    rgb_blue: object = RGB_BLUE_PIN
    rgb_button: object = BUTTON_PIN
    rgb_active_high: bool = RGB_ACTIVE_HIGH
    startup_flash_seconds: float = 1.0
    prepare_flash_seconds: float = 0.5
    button_poll_seconds: float = 0.005
    button_debounce_seconds: float = 0.02

    # Valve and motor hardware.
    water_pin: object = field(default_factory=lambda: expander(5))
    syrup1_pin: object = field(default_factory=lambda: expander(6))
    syrup2_pin: object = field(default_factory=lambda: expander(7))
    sensor_trig: int = HCSR04_TRIG_PIN
    sensor_echo: int = HCSR04_ECHO_PIN
    dc_pin: object = DC_PWM_PIN
    servo_pin: int = SERVO_PIN
    servo_rest_angle: float = REST_ANGLE
    servo_stir_angle: float = ANGLE
    servo_settle_seconds: float = SETTLE_SECONDS
    stepper_step: object = STEPPER_STEP_PIN
    stepper_dir: object = STEPPER_DIR_PIN
    stepper_enable: object = STEPPER_ENABLE_PIN
    stepper_sleep: object = STEPPER_SLEEP_PIN

    # Leveling: gravity is included, so flat with Z pointing up is (0, 0, +1) g.
    accelerometer_cs: int = CS_PIN
    level_target: tuple = (0.0, 0.0, 1.0)
    level_tolerance: float = 0.15
    level_seconds: float = 3.0
    level_interval: float = 0.1

    # Dispensing and stirring calibration.
    water_seconds: dict = field(default_factory=lambda: {"small": 4.0, "medium": 6.0, "large": 8.0})
    syrup_seconds: dict = field(default_factory=lambda: {"syrup1": 1.0, "syrup2": 1.0})
    stir_seconds: float = 3.0
    dc_frequency: float = 100
    dc_duty: float = 50

    # Conveyor travel and speed.
    conveyor_steps: int = 200
    conveyor_seconds: float = 3.0
    conveyor_direction: str = "cw"

    # Customer detection and screen timing.
    customer_distance: float = 0.5
    customer_clear: float = 0.65
    sensor_timeout: float = 10
    idle_seconds: float = 3
    complete_seconds: float = 6

    # Single-channel RGB stage colors.
    ordering_color: str = "blue"
    water_color: str = "green"
    syrup1_color: str = "red"
    syrup2_color: str = "blue"
    conveyor_color: str = "blue"
    stir_color: str = "blue"
    complete_color: str = "green"


VALVE_NAMES = {"water": "Water valve", "syrup1": "Syrup 1 valve", "syrup2": "Syrup 2 valve"}


def valve_pins(settings):
    return {"water": settings.water_pin, "syrup1": settings.syrup1_pin, "syrup2": settings.syrup2_pin}


def check_settings(settings):
    # Reserve SPI1 signals and the accelerometer's CS even while it is not sampled.
    from components.LIS3DH_SPI import CLOCK_PIN, MOSI_PIN, MISO_PIN
    check_pin_assignments(rgb=(settings.rgb_red, settings.rgb_green, settings.rgb_blue, settings.rgb_button),
                          **valve_pins(settings), sensor_trigger=settings.sensor_trig,
                          sensor_echo=settings.sensor_echo, dc_motor=settings.dc_pin, servo=settings.servo_pin,
                          stepper=(settings.stepper_step, settings.stepper_dir, settings.stepper_enable, settings.stepper_sleep),
                          accelerometer=(CLOCK_PIN, MOSI_PIN, MISO_PIN, settings.accelerometer_cs))
    validate_cs(settings.accelerometer_cs)
    if len(settings.level_target) != 3 or any(not isfinite(value) for value in settings.level_target):
        raise ValueError("Level target must contain three finite g values.")
    if not isfinite(settings.level_seconds) or settings.level_seconds < 3:
        raise ValueError("Level screen time must be at least 3 seconds.")
    for seconds in (*settings.water_seconds.values(), *settings.syrup_seconds.values(), settings.stir_seconds):
        if type(seconds) not in (int, float) or not isfinite(seconds) or seconds < 0:
            raise ValueError("Valve and stir times must be finite and nonnegative.")
    for seconds in (settings.startup_flash_seconds, settings.prepare_flash_seconds,
                    settings.button_poll_seconds, settings.button_debounce_seconds,
                    settings.level_tolerance, settings.level_interval):
        if type(seconds) not in (int, float) or not isfinite(seconds) or seconds <= 0:
            raise ValueError("RGB flash, poll, and debounce times must be positive and finite.")
    check_conveyor_settings(settings)
    require_pi(settings.servo_pin, 'MG996R servo')
    angle_to_duty(settings.servo_rest_angle)
    angle_to_duty(settings.servo_stir_angle)
    if not isfinite(settings.servo_settle_seconds) or settings.servo_settle_seconds < 0:
        raise ValueError('Servo settling time must be finite and nonnegative.')


def check_conveyor_settings(settings):
    if type(settings.conveyor_steps) is not int or settings.conveyor_steps <= 0:
        raise ValueError("Conveyor full steps must be a positive integer (one unit = one STEP pulse).")
    if not isfinite(settings.conveyor_seconds) or settings.conveyor_seconds <= 0:
        raise ValueError("Conveyor seconds must be positive and finite.")
    if settings.conveyor_direction not in ('cw', 'ccw'):
        raise ValueError("Conveyor direction must be cw or ccw.")


def move_cup(settings, *, rgb=None, progress=True, steps=None, direction=None):
    """Move an integer number of full steps (one STEP pulse per unit)."""
    # Keep the calibrated step rate when a call changes only the travel distance.
    if steps is not None:
        if type(steps) is not int or steps < 0:
            raise ValueError("Conveyor full steps must be a nonnegative integer; fractions are not rounded.")
        check_conveyor_settings(settings)
        if steps == 0:
            return
        settings = replace(settings, conveyor_seconds=steps * settings.conveyor_seconds / settings.conveyor_steps,
                           conveyor_steps=steps)
    if direction is not None:
        settings = replace(settings, conveyor_direction=direction)
    check_conveyor_settings(settings)
    with prepare_conveyor(settings, rgb=rgb, progress=progress) as motor:
        motor.move(steps=settings.conveyor_steps,
                   step_delay=settings.conveyor_seconds / settings.conveyor_steps,
                   direction=settings.conveyor_direction)


@contextmanager
def prepare_conveyor(settings, *, rgb=None, progress=True):
    """Yield the real StepperMotor; handle feedback, setup, and cleanup only."""
    check_conveyor_settings(settings)
    if rgb is not None:
        rgb.show(settings.conveyor_color)
    if progress:
        update_progress('stirring', 'Moving the cup on the conveyor…',
                        duration=settings.conveyor_seconds, end_percent=99, section='progress')
    with ComponentFeedback() as components:
        motor = components.setup('Conveyor stepper', StepperMotor,
                                 step_pin=settings.stepper_step, dir_pin=settings.stepper_dir,
                                 enable_pin=settings.stepper_enable, sleep_pin=settings.stepper_sleep)
        try:
            yield motor
        except Exception as error:
            print(f"[Conveyor stepper] OPERATION FAILED: {error}", flush=True)
            raise RuntimeError(f"Conveyor stepper operation failed: {error}") from error


def calculate_recipe(settings, order):
    """Cup size sets water; sweetness independently scales the selected syrup."""
    beverage, sugar, size = order["beverage"], order["sugar"], order["size"]
    if beverage not in ("water", "syrup1", "syrup2"):
        raise ValueError("Invalid beverage")
    if type(sugar) is not int or sugar not in (0, 25, 50, 75, 100):
        raise ValueError("Invalid sugar level")
    if size not in ("small", "medium", "large"):
        raise ValueError("Invalid size")
    recipe = {"water": settings.water_seconds[size], "syrup1": 0.0, "syrup2": 0.0}
    if beverage != "water":
        recipe[beverage] = settings.syrup_seconds[beverage] * sugar / 100
    if any(type(value) not in (int, float) or not isfinite(value) or value < 0 for value in recipe.values()):
        raise ValueError("Valve times must be finite and nonnegative.")
    return recipe


class Drink:
    """Run the visible drink steps; share the same operations with calibration."""

    def __init__(self, settings, recipe, *, stirring=True, progress=True, rgb=None):
        self.settings, self.recipe = settings, recipe
        self.stirring, self.progress, self.rgb = stirring, progress, rgb
        self.elapsed = 0
        self._remaining_valves = dict(recipe)
        self.stir_duration = settings.stir_seconds + 3 * settings.servo_settle_seconds
        self.total = sum(recipe.values()) + (self.stir_duration if stirring and settings.stir_seconds > 0 else 0)

    def move_cup_right(self, step_num=1):
        """CW by step_num full steps; omit step_num for exactly one STEP pulse."""
        self._move_cup(step_num, "cw")

    def move_cup_left(self, step_num=1):
        """CCW by step_num full steps; omit step_num for exactly one STEP pulse."""
        self._move_cup(step_num, "ccw")

    def _move_cup(self, step_num, direction):
        move_cup(
            self.settings, steps=step_num, direction=direction,
            rgb=self.rgb, progress=self.progress)

    def dispense_water(self, seconds=None):
        self.dispense("water", seconds)

    def dispense_syrup1(self, seconds=None):
        self.dispense("syrup1", seconds)

    def dispense_syrup2(self, seconds=None):
        self.dispense("syrup2", seconds)

    def dispense(self, liquid, seconds=None):
        """Use the recipe duration unless this call supplies an explicit duration."""
        if liquid not in VALVE_NAMES:
            raise ValueError("Choose water, syrup1, or syrup2.")
        planned = self._remaining_valves.get(liquid, 0)
        seconds = self.recipe[liquid] if seconds is None else seconds
        check_seconds(seconds)
        self.total += seconds - planned
        self._remaining_valves[liquid] = 0
        if seconds <= 0:
            return
        if self.rgb is not None:
            self.rgb.show(getattr(self.settings, f"{liquid}_color"))
        if self.progress:
            update_stage(liquid, f"Dispensing {liquid}…", self.elapsed, self.total, seconds)
        # Only this valve exists during this step; close it before the next step.
        with ComponentFeedback() as components:
            valve = components.setup(VALVE_NAMES[liquid], SolenoidValve,
                                     pin=valve_pins(self.settings)[liquid])
            components.run(VALVE_NAMES[liquid], valve.run, duration=seconds)
        self.elapsed += seconds

    def stir(self, seconds=None, *, angle=None):
        """Lift, stir for seconds, then stop the motor and return the lift to rest."""
        seconds = self.settings.stir_seconds if seconds is None else seconds
        angle = self.settings.servo_stir_angle if angle is None else angle
        check_seconds(seconds)
        angle_to_duty(angle)
        duration = seconds + 3 * self.settings.servo_settle_seconds
        if not self.stirring or seconds <= 0:
            return
        if self.rgb is not None:
            self.rgb.show(self.settings.stir_color)
        if self.progress:
            update_progress("stirring", "Stirring your drink…", self.elapsed / max(self.total, self.elapsed + duration) * 100,
                            duration=duration, end_percent=99, section="progress")
        # Cleanup closes the DC motor first, then returns the servo to rest.
        with ComponentFeedback() as components:
            lift = components.setup("Stirrer lift servo", Servo, pin=self.settings.servo_pin,
                                    rest_angle=self.settings.servo_rest_angle,
                                    settle_seconds=self.settings.servo_settle_seconds)
            components.run("Stirrer lift servo", lift.move_to, angle=angle)
            dc = components.setup("DC stirrer", DCMotor, pin=self.settings.dc_pin)
            components.run("DC stirrer", dc.run, freq=self.settings.dc_frequency,
                           dc=self.settings.dc_duty, duration=seconds)

    def move_servo(self, angle, seconds=0):
        """Move the lift, hold for seconds, then return to rest and release it."""
        angle_to_duty(angle)
        check_seconds(seconds)
        with ComponentFeedback() as components:
            servo = components.setup("Stirrer lift servo", Servo, pin=self.settings.servo_pin,
                                     rest_angle=self.settings.servo_rest_angle,
                                     settle_seconds=self.settings.servo_settle_seconds)
            components.run("Stirrer lift servo", servo.run, angle=angle, duration=seconds)

    def run_dc_motor(self, seconds, *, duty=None):
        """Run just the stirrer motor; use stir() when the lift must also move."""
        check_seconds(seconds)
        duty = self.settings.dc_duty if duty is None else duty
        if type(duty) not in (int, float) or not isfinite(duty) or not 0 <= duty <= 100:
            raise ValueError("Motor duty must be between 0 and 100.")
        if seconds == 0:
            return
        with ComponentFeedback() as components:
            motor = components.setup("DC stirrer", DCMotor, pin=self.settings.dc_pin)
            components.run("DC stirrer", motor.run, freq=self.settings.dc_frequency,
                           dc=duty, duration=seconds)


def check_seconds(seconds):
    if type(seconds) not in (int, float) or not isfinite(seconds) or seconds < 0:
        raise ValueError("Duration must be finite and nonnegative.")


def stir(settings, seconds=None, *, angle=None, rgb=None, progress=True):
    """Run only the servo/DC stirrer, independently of valve choices and recipe."""
    Drink(settings, dict(water=0, syrup1=0, syrup2=0), rgb=rgb, progress=progress).stir(
        seconds, angle=angle)


@contextmanager
def prepare_drink(settings, recipe, *, stirring=True, progress=True, rgb=None):
    """Plan the drink; each step sets up and closes only the hardware it uses."""
    check_pin_assignments(**valve_pins(settings))
    if progress:
        update_progress("queued", "Getting your drink ready…", section="progress")
    yield Drink(settings, recipe, stirring=stirring, progress=progress, rgb=rgb)


class OrderLight:
    """Single-threaded RGB feedback: no competing expander writes in a timer thread."""
    def __init__(self):
        self.light = RGBLight()
        self.interval = None

    def setup(self, **pins):
        self.light.setup_pins(**pins)

    def show(self, color):
        if color not in ("red", "green", "blue"):
            raise ValueError("Order feedback uses red, green, or blue only.")
        self.interval = None
        self.light.set_color(color)

    def flash(self, seconds):
        if not isfinite(seconds) or seconds <= 0:
            raise ValueError("Flash interval must be positive and finite.")
        self.interval = seconds
        self.started = time.monotonic()
        self.light.set_color("red")
        self._flash_on = True

    def update(self):
        if self.interval is not None:
            phase = int((time.monotonic() - self.started) / self.interval)
            flash_on = phase % 2 == 0
            if flash_on != self._flash_on:
                if flash_on:
                    self.light.set_color("red")
                else:
                    self.light.off()
                self._flash_on = flash_on

    def wait_for_press(self, check_running, *, poll_seconds, debounce_seconds):
        # A button already held when Prepare was selected must be released first.
        released = False
        pressed_since = None
        while True:
            check_running()
            self.update()
            if not self.light.is_pressed():
                released = True
                pressed_since = None
            elif released:
                now = time.monotonic()
                if pressed_since is None:
                    pressed_since = now
                elif now - pressed_since >= debounce_seconds:
                    return
            time.sleep(poll_seconds)

    def close(self):
        self.light.close()


class Session:
    """Website lifetime, customer detection, and order retrieval."""
    def __init__(self, settings, *, rgb=None):
        self.settings = settings
        self.first_customer = True
        self.rgb = OrderLight() if rgb is None else rgb
        self.submitted_orders = Queue()
        self.stop_event = threading.Event()
        self.begin_pressed = threading.Event()
        self.website_thread = threading.Thread(target=website_start, kwargs={
            "on_order": self.submitted_orders.put, "on_begin": self.begin_pressed.set,
            "stop_event": self.stop_event}, daemon=True)

    def __enter__(self):
        check_settings(self.settings)
        return self

    def setup_rgb(self, settings):
        self.rgb.setup(red=settings.rgb_red, green=settings.rgb_green, blue=settings.rgb_blue,
                       button=settings.rgb_button, active_high=settings.rgb_active_high)

    def start_website(self, settings):
        self.rgb.flash(settings.startup_flash_seconds)
        update_progress("idle", "Waiting for a customer…", busy=False, section="idle")
        self.website_thread.start()

    def __exit__(self, kind, error, traceback):
        try:
            if error is not None:
                update_progress("error", str(error) or "Preparation stopped.", busy=False, section="progress")
        finally:
            self.stop_event.set()
            try:
                if self.website_thread.ident is not None:
                    self.website_thread.join(timeout=7)
            finally:
                try:
                    self.rgb.close()
                except Exception as cleanup_error:
                    if error is None:
                        raise
                    print(f"RGB cleanup failed: {cleanup_error}", flush=True)

    def check_website(self):
        if not self.website_thread.is_alive():
            raise RuntimeError("Website stopped. Check the terminal or main.log.")

    def wait_for_customer(self, settings):
        trig, echo = settings.sensor_trig, settings.sensor_echo
        update_progress("idle", "Waiting for a customer…", busy=False, section="idle")
        self.rgb.flash(settings.startup_flash_seconds)
        # Keep blinking during the minimum idle time as well as sensor polling.
        deadline = time.monotonic() + settings.idle_seconds
        while time.monotonic() < deadline:
            self.check_website()
            self.rgb.update()
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        self.check_website()
        distance_sensor = None
        waiting_for_departure = not self.first_customer
        try:
            distance_sensor = HCSR04()
            distance_sensor.setup_pins(trig=trig, echo=echo)
            last_valid_echo = time.monotonic()
            while True:
                self.check_website()
                self.rgb.update()
                distance_m = distance_sensor.read_distance()
                if distance_m is not None:
                    last_valid_echo = time.monotonic()
                elif time.monotonic() - last_valid_echo >= settings.sensor_timeout:
                    raise OSError(f"Customer sensor returned no valid echoes for {settings.sensor_timeout} seconds")
                # After serving, require the previous customer to move away.
                if waiting_for_departure:
                    if distance_m is not None and distance_m > settings.customer_clear:
                        waiting_for_departure = False
                elif distance_m is not None and 0 < distance_m <= settings.customer_distance:
                    break
                time.sleep(0.1)
        except Exception as error:
            message = f"Customer sensor (TRIG BCM {trig}, ECHO BCM {echo}) failed: {error}"
            print(message, flush=True)
            update_progress("error", message, busy=False, section="progress")
            raise RuntimeError(message) from error
        finally:
            original_error = sys.exc_info()[0]
            try:
                if distance_sensor is not None:
                    distance_sensor.close()
            except Exception as error:
                print("Customer sensor cleanup failed:", error, flush=True)
                if original_error is None:
                    raise RuntimeError(f"Customer sensor cleanup failed: {error}") from error

        self.first_customer = False

    def wait_for_begin(self, settings):
        self.rgb.flash(settings.startup_flash_seconds)
        self.begin_pressed.clear()
        update_progress("ready", "Welcome! Begin your order when ready.", busy=False, customer=True, section="intro")
        while not self.begin_pressed.wait(timeout=0.2):
            self.check_website()
            self.rgb.update()

    def wait_for_order(self, settings):
        self.rgb.show(settings.ordering_color)
        update_progress("ready", "Choose your drink", busy=False, section="ordering")
        while True:
            self.check_website()
            try:
                self.submitted_orders.get(timeout=0.2)
                return json.loads(RESULTS.read_text(encoding="utf-8"))
            except Empty:
                continue

    def wait_for_level(self, settings):
        """Show leveling for three seconds, then accept the first in-range sample."""
        started = time.monotonic()
        initial = dict(x=None, y=None, z=None, leveled=False, elapsed_seconds=0,
                       required_seconds=settings.level_seconds)
        update_progress("leveling", "Reading accelerometer…", section="progress", leveling=initial)
        with ComponentFeedback() as components:
            sensor = components.setup("Accelerometer", LIS3DH, cs=settings.accelerometer_cs)
            while True:
                self.check_website()
                values = components.run("Accelerometer", sensor.read_acceleration)
                if len(values) != 3 or any(not isfinite(value) for value in values):
                    raise ValueError("Accelerometer returned invalid X/Y/Z readings.")
                now = time.monotonic()
                leveled = all(abs(value - target) <= settings.level_tolerance + 1e-9
                              for value, target in zip(values, settings.level_target))
                elapsed = now - started
                self.rgb.show("green" if leveled else "red")
                data = dict(zip(("x", "y", "z"), values))
                data.update(leveled=leveled, elapsed_seconds=elapsed, required_seconds=settings.level_seconds)
                update_progress("leveling", "Teamaker is Leveled" if leveled else "Teamaker is not leveled",
                                min(100, elapsed / settings.level_seconds * 100),
                                section="progress", leveling=data)
                if leveled and elapsed >= settings.level_seconds:
                    return
                time.sleep(settings.level_interval)

    def wait_for_prepare_press(self, settings):
        self.rgb.flash(settings.prepare_flash_seconds)
        update_progress("queued", "Press the flashing RGB button to prepare your drink.",
                        busy=True, section="progress")
        self.rgb.wait_for_press(self.check_website, poll_seconds=settings.button_poll_seconds,
                                debounce_seconds=settings.button_debounce_seconds)
        self.rgb.show("green")

    def show_complete(self, settings):
        self.rgb.show(settings.complete_color)
        update_progress("complete", "Order complete. Enjoy your drink!", 100, busy=False, section="complete")
        time.sleep(settings.complete_seconds)
