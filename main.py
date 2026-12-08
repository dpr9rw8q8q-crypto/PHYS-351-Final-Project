"""Tea maker: edit these settings, then read the order sequence below."""
from components.pins import expander
from main_backend import Settings, Session, calculate_recipe, prepare_drink, prepare_conveyor, stir

# BCM numbers for Pi pins; expander(n) for AW9523 channels at 0x58.
SETTINGS = Settings(
    # RGB button and blink timing.
    rgb_red=expander(1),
    rgb_green=expander(2),
    rgb_blue=expander(3),
    rgb_button=expander(4),
    rgb_active_high=False,  # Direct common-anode LED: LOW lights a color.
    startup_flash_seconds=1.0,  # Alternate red/on and off each second.
    prepare_flash_seconds=0.5,
    button_poll_seconds=0.005,
    button_debounce_seconds=0.02,

    # Three valve driver inputs.
    water_pin=expander(6),
    syrup1_pin=expander(5),
    syrup2_pin=expander(7),

    # Ultrasonic sensor.
    sensor_trig=5,  # Physical pin 29.
    sensor_echo=6,

    # Hardware SPI1 accelerometer: level target in g, including gravity on Z.
    accelerometer_cs=23,
    level_target=(0.0, 0.0, 1.0),
    level_tolerance=0.15,
    level_seconds=3.0,
    level_interval=0.1,

    # Motors.
    dc_pin=4,
    # DRV8825 inputs; RESET to 3.3 V, MODE0/1/2 to GND for full steps.
    stepper_enable=expander(8),  # Active LOW; HIGH while idle.
    stepper_sleep=expander(9),
    stepper_step=expander(10),
    stepper_dir=expander(0),

    # Valve opening times in seconds; calibrate in Comp Test.
    water_seconds={"small": 8.0, "medium": 10.0, "large": 15.0},
    syrup_seconds={"syrup1": 4.0, "syrup2": 4.0},  # At 100% sweetness, independent of cup size.

    # MG996R stirrer lift: hold this angle throughout DC stirring, then return.
    servo_pin=13,  # Physical pin 33; separate from expander channel 13.
    servo_rest_angle=0.0,
    servo_stir_angle=-120.0,
    servo_settle_seconds=0.5,

    # Stirring.
    stir_seconds=5.0,
    dc_frequency=1000,
    dc_duty=20,

    # Conveyor distance: 1 unit = 1 full motor step = 1 STEP pulse (M0/M1/M2 LOW).
    # Integer counts only; seconds / full steps sets speed, not travel distance.
    conveyor_steps=270,  # 200 full steps = 1 revolution for a 1.8-degree motor.
    conveyor_seconds=7.0,
    conveyor_direction="cw",  # Tester default; main uses explicit directions below.

    # Customer detection and screen timing.
    customer_distance=0.5,
    customer_clear=0.65,
    sensor_timeout=10,
    idle_seconds=3,
    complete_seconds=6,

    # Use only red, green, or blue for each stage.
    ordering_color="blue",
    water_color="green",
    syrup1_color="red",
    syrup2_color="blue",
    conveyor_color="blue",
    stir_color="blue",
    complete_color="green",
)


def main():
    with Session(SETTINGS) as machine:
        machine.setup_rgb(SETTINGS)
        machine.start_website(SETTINGS)

        while True:
            machine.wait_for_customer(SETTINGS)
            machine.wait_for_begin(SETTINGS)
            order = machine.wait_for_order(SETTINGS)
            recipe = calculate_recipe(SETTINGS, order)

            # Show live leveling for at least three seconds, then confirm an in-range reading.
            machine.wait_for_level(SETTINGS)

            # Then wait for a fresh press of the physical RGB button.
            machine.wait_for_prepare_press(SETTINGS)

            with prepare_drink(SETTINGS, recipe, stirring=False, rgb=machine.rgb) as drink:
                # Blocking calls: wait the full duration, then switch the valve LOW.
                drink.dispense_water(recipe["water"])
                drink.dispense_syrup1(recipe["syrup1"])
                drink.dispense_syrup2(recipe["syrup2"])
            # All dispensing and valve cleanup finish before conveyor movement.
            # These fixed moves are independent of drink, cup size, and sweetness.
            with prepare_conveyor(SETTINGS, rgb=machine.rgb) as motor:
                motor.move(steps=270, duration=7, direction="cw")

            stir(SETTINGS, seconds=SETTINGS.stir_seconds,
                 angle=SETTINGS.servo_stir_angle, rgb=machine.rgb)

            with prepare_conveyor(SETTINGS, rgb=machine.rgb) as motor:
                motor.move(steps=270, duration=7, direction="ccw")
            # Each step has already closed the hardware it used.
            machine.show_complete(SETTINGS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nProgram stopped.")
