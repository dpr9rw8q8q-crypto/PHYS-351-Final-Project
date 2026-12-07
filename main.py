"""Tea maker: edit these settings, then read the order sequence below."""
from components.pins import expander
from main_backend import Settings, Session, calculate_recipe, prepare_drink

# BCM numbers for Pi pins; expander(n) for AW9523 channels at 0x58.
SETTINGS = Settings(
    # RGB button on the shared 0x58 expander and its pin and settings.
    rgb_red=expander(1),
    rgb_green=expander(2),
    rgb_blue=expander(3),
    rgb_button=expander(4),
    rgb_active_high=False,  # Direct common-anode LED: LOW lights a color.
    startup_flash_seconds=1.0,  # Alternate red/blue each second; ring stays lit.
    prepare_flash_seconds=0.5,
    button_poll_seconds=0.005,
    button_debounce_seconds=0.02,
    # Solenoid Valve pins.
    water_pin=expander(5),
    syrup1_pin=expander(6),
    syrup2_pin=expander(7),
    # Ultrasonic sensor pins.
    sensor_trig=22,
    sensor_echo=27,
    # DC motor pins.
    dc_pin=4,
    # Stepper motor pins and sleep pin.
    stepper_pins=(expander(10), expander(11), expander(12), expander(13)),
    stepper_sleep=expander(14),

    # Calibrate these opening times in Comp Test → Valve calibration.
    # These are durations in seconds.
    water_seconds={"small": 4.0, "medium": 6.0, "large": 8.0},
    syrup_seconds={"syrup1": 1.0, "syrup2": 1.0},  # At 100% sweetness, independent of cup size.

    stir_seconds=3.0,
    stir_steps=200,

    dc_frequency=100,
    dc_duty=50,

    customer_distance=0.5,
    customer_clear=0.65,
    sensor_timeout=10,

    idle_seconds=3,
    complete_seconds=6,
)


# Use only single-channel colors for this button. Edit the stage colors here.
ORDERING_COLOR = "blue"
WATER_COLOR = "green"
SYRUP1_COLOR = "red"
SYRUP2_COLOR = "blue"
STIR_COLOR = "blue"
COMPLETE_COLOR = "green"


def main():
    with Session(SETTINGS) as machine:
        # Set up the RGB once and keep it lit across the entire customer cycle.
        machine.setup_rgb(red=SETTINGS.rgb_red, green=SETTINGS.rgb_green,
                          blue=SETTINGS.rgb_blue, button=SETTINGS.rgb_button,
                          active_high=SETTINGS.rgb_active_high)
        machine.start_website(flash_seconds=SETTINGS.startup_flash_seconds)

        while True:
            machine.wait_for_customer(
                trig=SETTINGS.sensor_trig, echo=SETTINGS.sensor_echo,
                distance=SETTINGS.customer_distance, clear_distance=SETTINGS.customer_clear,
                timeout=SETTINGS.sensor_timeout, idle_seconds=SETTINGS.idle_seconds,
                flash_seconds=SETTINGS.startup_flash_seconds,
            )
            machine.wait_for_begin(flash_seconds=SETTINGS.startup_flash_seconds)
            order = machine.wait_for_order(color=ORDERING_COLOR)
            recipe = calculate_recipe(
                order=order, water_seconds=SETTINGS.water_seconds,
                syrup_seconds=SETTINGS.syrup_seconds,
            )

            # The on-screen Prepare Order button submits the choices. The physical
            # RGB button flashes faster; a fresh press confirms actual dispensing.
            machine.wait_for_prepare_press(
                flash_seconds=SETTINGS.prepare_flash_seconds,
                poll_seconds=SETTINGS.button_poll_seconds,
                debounce_seconds=SETTINGS.button_debounce_seconds,
            )

            with prepare_drink(
                recipe=recipe,
                water_pin=SETTINGS.water_pin, syrup1_pin=SETTINGS.syrup1_pin,
                syrup2_pin=SETTINGS.syrup2_pin,
                dc_pin=SETTINGS.dc_pin, dc_frequency=SETTINGS.dc_frequency,
                dc_duty=SETTINGS.dc_duty,
                stepper_pins=SETTINGS.stepper_pins, stepper_sleep=SETTINGS.stepper_sleep,
                stir_seconds=SETTINGS.stir_seconds, stir_steps=SETTINGS.stir_steps,
            ) as drink:
                machine.rgb.show(WATER_COLOR)
                drink.dispense("water")
                if recipe["syrup1"] > 0:
                    machine.rgb.show(SYRUP1_COLOR)
                    drink.dispense("syrup1")
                if recipe["syrup2"] > 0:
                    machine.rgb.show(SYRUP2_COLOR)
                    drink.dispense("syrup2")
                machine.rgb.show(STIR_COLOR)
                drink.stir()
            # All three valves and both motors are closed before completion.
            machine.show_complete(seconds=SETTINGS.complete_seconds, color=COMPLETE_COLOR)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nProgram stopped.")
