# Code written with assistance from OpenAI ChatGPT (Codex).
from website import website_start, update_progress, RESULTS
from tools.component_feedback import ComponentFeedback
from tools.order_progress import update_stage
from queue import Queue, Empty
import json
import sys
import threading
import time

from components.HCSR04 import HCSR04
from components.servo_motor import SolenoidValve
from components.DC_motor import DCMotor
from components.stepper_motor import StepperMotor
from components.pins import expander, check_pin_assignments



def main():

    # 1. Settings. Replace placeholder pins and calibrate the valve-open times.
    # GPIO Pins
    # Ultrasonic Sensor
    SENSOR_ECHO_PIN = 20
    SENSOR_TRIG_PIN = 21
    # DC Motor
    DC_MOTOR_PIN = 12
    # Stepper Motor
    STEPPER_PINS = (4, 22, 13, 19)
    STEPPER_SLEEP_PIN = 26
    # Solenoid Valve
    VALVE_WATER_PIN = expander(0) # expander channel
    VALVE_SYRUP1_PIN = expander(1)
    VALVE_SYRUP2_PIN = expander(2)
    VALVE_SUGAR_PIN = expander(3)

    # Check our own assignments before attempting any hardware setup.
    check_pin_assignments(sensor_trigger=SENSOR_TRIG_PIN, sensor_echo=SENSOR_ECHO_PIN,
                          dc_motor=DC_MOTOR_PIN, stepper=(*STEPPER_PINS, STEPPER_SLEEP_PIN),
                          water=VALVE_WATER_PIN, syrup1=VALVE_SYRUP1_PIN,
                          syrup2=VALVE_SYRUP2_PIN, sugar=VALVE_SUGAR_PIN)

    # Default Durations
    WATER_SECONDS = 4.0
    SYRUP1_SECONDS = 1.0
    SYRUP2_SECONDS = 1.0
    SUGAR_SECONDS = 1.0
    STIR_SECONDS = 3.0
    STIR_STEPS = 200
    COMPLETE_SECONDS = 6  # How long to show "Order complete".
    CUSTOMER_DISTANCE_M = 0.5  # Detect a hand within 50 cm; use 0.2 for 20 cm.
    CUSTOMER_CLEAR_M = 0.65   # Must move beyond 65 cm before the next customer.
    SENSOR_TIMEOUT_SECONDS = 10  # Stop with an error after this long without valid echoes.
    IDLE_SECONDS = 3      # Minimum snowy idle time before detecting the next customer, to prevent accidental triggers.

    # DC motor settings
    DC_FREQ = 100
    DC_DC = 50

    print("Loaded component modules; starting hardware sequence.", flush=True)


    # 2. Keep the website running while this main thread operates the machine.
    # Multi-threading begins here.
    submitted_orders = Queue()
    website_stop_event = threading.Event()
    begin_order_pressed = threading.Event()
    # WEBSITE SECTION SWITCHER: idle -> intro -> ordering -> progress -> complete.
    # update_progress sends this variable to the canvas as "Website section".
    website_section = "idle"
    update_progress("idle", "Waiting for a customer…", busy=False, section=website_section)
    website_thread = threading.Thread(
        target=website_start,
        kwargs={"on_order": submitted_orders.put, "on_begin": begin_order_pressed.set, "stop_event": website_stop_event},
        daemon=True,
    )
    website_thread.start()


    # Begins the main loop sequence.
    first_customer = True
    try:
        while True:
            # SCREEN 1: snowy idle background. The server is already running.
            website_section = "idle"
            update_progress("idle", "Waiting for a customer…", busy=False, section=website_section)
            time.sleep(IDLE_SECONDS) # Prevents the ultrasonic sensor from triggering early.
            if not website_thread.is_alive():
                raise RuntimeError("Website startup failed. See the earlier traceback in main.log.")
            # 3. Detect a customer. Ignore invalid readings and close the sensor.
            distance_sensor = None
            waiting_for_departure = not first_customer
            try:
                distance_sensor = HCSR04()
                print(f"Setting up customer sensor: TRIG BCM {SENSOR_TRIG_PIN}, ECHO BCM {SENSOR_ECHO_PIN}", flush=True)
                distance_sensor.setup_pins(trig=SENSOR_TRIG_PIN, echo=SENSOR_ECHO_PIN)
                last_valid_echo = time.monotonic()
                while True:
                    if not website_thread.is_alive():
                        raise RuntimeError("Website stopped. Check the terminal.")
                    distance_m = distance_sensor.read_distance()
                    if distance_m is not None:
                        last_valid_echo = time.monotonic()
                    elif time.monotonic() - last_valid_echo >= SENSOR_TIMEOUT_SECONDS:
                        raise OSError("Customer sensor returned no valid echoes for 10 seconds")
                    # After serving, require the previous customer to move away.
                    if waiting_for_departure:
                        if distance_m is not None and distance_m > CUSTOMER_CLEAR_M:
                            waiting_for_departure = False
                        time.sleep(0.1)
                        continue
                    # Checks when customer is within range.
                    if distance_m is not None and 0 < distance_m <= CUSTOMER_DISTANCE_M:
                        print("Customer detected within range!")
                        break
                    time.sleep(0.1)
            except Exception as error:
                message = f"Customer sensor (TRIG BCM {SENSOR_TRIG_PIN}, ECHO BCM {SENSOR_ECHO_PIN}) failed: {error}"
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


            first_customer = False
            # SCREEN 2: customer is in range; play the intro and show Begin Order.
            begin_order_pressed.clear()
            website_section = "intro"
            update_progress("ready", "Welcome! Begin your order when ready.",
                            busy=False, customer=True, section=website_section)
            while not begin_order_pressed.wait(timeout=0.2):
                if not website_thread.is_alive():
                    raise RuntimeError("Website stopped. Check the terminal.")

            # SCREEN 3: Begin Order was pressed; let the customer choose options.
            website_section = "ordering"
            update_progress("ready", "Choose your drink", busy=False, section=website_section)

            # 4. Wait for Submit. The website finishes saving results.txt before notifying us.
            while True:
                if not website_thread.is_alive():
                    raise RuntimeError("Website stopped. Check the terminal.")
                try:
                    submitted_orders.get(timeout=0.2)  # Notification only; read the options below.
                    break
                except Empty:
                    continue

            # 5. Retrieve the one saved order after the customer finishes selection.
            components = ComponentFeedback()
            try:
                order = json.loads(RESULTS.read_text(encoding="utf-8"))
                beverage = order["beverage"]
                sugar_percent = order["sugar"]
                size = order["size"]
                if beverage not in ("water", "syrup1", "syrup2"):
                    raise ValueError("Invalid beverage")
                if type(sugar_percent) is not int or sugar_percent not in (0, 25, 50, 75, 100):
                    raise ValueError("Invalid sugar level")

                # A larger drink keeps the selected valves open for longer.
                if size == "small":
                    size_multiplier = 1.0
                elif size == "medium":
                    size_multiplier = 1.5
                elif size == "large":
                    size_multiplier = 2.0
                else:
                    raise ValueError("Invalid size")

                # Default durations set for how long the valve remains open.
                water_duration = WATER_SECONDS * size_multiplier
                syrup1_duration = 0.0
                syrup2_duration = 0.0
                sugar_duration = SUGAR_SECONDS * size_multiplier * sugar_percent / 100
                # If either of the syrups were chosen, then their new duration is set.
                if beverage == "syrup1":
                    syrup1_duration = SYRUP1_SECONDS * size_multiplier
                elif beverage == "syrup2":
                    syrup2_duration = SYRUP2_SECONDS * size_multiplier
                # Final total duration used for the progress bar.
                total_duration = water_duration + syrup1_duration + syrup2_duration + sugar_duration + STIR_SECONDS
                elapsed_duration = 0.0

                # SCREEN 4: Submit was pressed; show the live preparation bar.
                website_section = "progress"
                update_progress("queued", "Getting your drink ready…", section=website_section)
                print("Making:", order)

                # 6. Set up each valve and each stirring motor separately.
                valve_water = components.setup("Water valve", SolenoidValve, pin=VALVE_WATER_PIN)
                valve_syrup1 = components.setup("Syrup 1 valve", SolenoidValve, pin=VALVE_SYRUP1_PIN)
                valve_syrup2 = components.setup("Syrup 2 valve", SolenoidValve, pin=VALVE_SYRUP2_PIN)
                valve_sugar = components.setup("Sugar valve", SolenoidValve, pin=VALVE_SUGAR_PIN)

                motor_dc_stirrer = components.setup("DC stirrer", DCMotor, pin=DC_MOTOR_PIN)

                motor_stepper_stirrer = components.setup("Stepper stirrer", StepperMotor, pins=STEPPER_PINS, sleep_pin=STEPPER_SLEEP_PIN)

                # Dispensing code.
                # 7a. Dispense water. Skip it when its duration is zero.
                if water_duration > 0:
                    print(f"Opening water for {water_duration:.2f} seconds")
                    update_stage("water", "Dispensing water…",
                                 elapsed_duration, total_duration, water_duration)
                    components.run("Water valve", valve_water.run, duration=water_duration)
                    elapsed_duration += water_duration

                # 7b. Dispense syrup 1. Skip it when its duration is zero.
                if syrup1_duration > 0:
                    print(f"Opening syrup1 for {syrup1_duration:.2f} seconds")
                    update_stage("syrup1", "Dispensing syrup 1…",
                                 elapsed_duration, total_duration, syrup1_duration)
                    components.run("Syrup 1 valve", valve_syrup1.run, duration=syrup1_duration)
                    elapsed_duration += syrup1_duration

                # 7c. Dispense syrup 2. Skip it when its duration is zero.
                if syrup2_duration > 0:
                    print(f"Opening syrup2 for {syrup2_duration:.2f} seconds")
                    update_stage("syrup2", "Dispensing syrup 2…",
                                 elapsed_duration, total_duration, syrup2_duration)
                    components.run("Syrup 2 valve", valve_syrup2.run, duration=syrup2_duration)
                    elapsed_duration += syrup2_duration

                # 7d. Dispense sugar. Skip it when its duration is zero.
                if sugar_duration > 0:
                    print(f"Opening sugar for {sugar_duration:.2f} seconds")
                    update_stage("sugar", "Dispensing sugar…",
                                 elapsed_duration, total_duration, sugar_duration)
                    components.run("Sugar valve", valve_sugar.run, duration=sugar_duration)
                    elapsed_duration += sugar_duration


                # 8. Stir with the DC motor and stepper running together.
                update_progress(
                    "stirring", "Stirring your drink…", elapsed_duration / total_duration * 100,
                    duration=STIR_SECONDS, end_percent=99, section=website_section,
                )
                components.run("DC stirrer", motor_dc_stirrer.start, freq=DC_FREQ, dc=DC_DC)
                try:
                    components.run("Stepper stirrer", motor_stepper_stirrer.move, steps=STIR_STEPS, step_delay=STIR_SECONDS / STIR_STEPS)
                finally:
                    components.run("DC stirrer shutdown", motor_dc_stirrer.stop)

            except BaseException as error:
                website_section = "progress"
                update_progress("error", str(error) or "Preparation stopped.",
                                busy=False, section=website_section)
                raise  # Stop at the first error; cleanup below still runs.
            finally:
                # 9. Close all valves and motors, including after errors/Ctrl+C.
                # This list is only for cleanup; dispensing above uses explicit names.
                cleanup_error = components.close()
                if cleanup_error is not None and sys.exc_info()[0] is None:
                    update_progress("error", str(cleanup_error), busy=False, section="progress")
                    raise cleanup_error

            # 10. Show completion and return to waiting for the next customer.
            # SCREEN 5: completion, then the loop returns to snowy idle.
            website_section = "complete"
            update_progress("complete", "Order complete. Enjoy your drink!", 100,
                            busy=False, section=website_section)
            print("Drink ready!")
            time.sleep(COMPLETE_SECONDS)

    finally:
        website_stop_event.set()
        website_thread.join(timeout=7)




if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nProgram stopped.")
