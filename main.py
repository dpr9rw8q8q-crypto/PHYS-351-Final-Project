"""Tea maker: edit these settings, then read the order sequence below."""
from components.pins import expander
from main_backend import Settings, Session, calculate_recipe, move_cup, prepare_drink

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
    water_pin=expander(5),
    syrup1_pin=expander(6),
    syrup2_pin=expander(7),

    # Ultrasonic sensor.
    sensor_trig=5,  # Physical pin 37; piscreen reserves GPIO22.
    sensor_echo=6,

    # Hardware SPI1 accelerometer: level target in g, including gravity on Z.
    accelerometer_cs=23,
    level_target=(0.0, 0.0, 1.0),
    level_tolerance=0.15,
    level_seconds=3.0,
    level_interval=0.1,

    # Motors.
    dc_pin=4,
    stepper_pins=(expander(10), expander(11), expander(12), expander(13)),
    stepper_sleep=expander(14),

    # Valve opening times in seconds; calibrate in Comp Test.
    water_seconds={"small": 4.0, "medium": 6.0, "large": 8.0},
    syrup_seconds={"syrup1": 1.0, "syrup2": 1.0},  # At 100% sweetness, independent of cup size.

    # Stirring.
    stir_seconds=3.0,
    dc_frequency=100,
    dc_duty=50,

    # Conveyor: step count sets travel; seconds sets the delay budget for those steps.
    conveyor_steps=200,
    conveyor_seconds=3.0,
    conveyor_direction="cw",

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

            with prepare_drink(SETTINGS, recipe, rgb=machine.rgb) as drink:
                drink.dispense("water")
                drink.dispense("syrup1")
                drink.dispense("syrup2")
                move_cup(SETTINGS, rgb=machine.rgb)
                drink.stir()
            # Each step has already closed the hardware it used.
            machine.show_complete(SETTINGS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nProgram stopped.")
