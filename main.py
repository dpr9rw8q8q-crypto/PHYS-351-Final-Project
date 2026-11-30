# Code written with assistance from OpenAI ChatGPT (Codex).
from website import website_start, update_progress, RESULTS
from queue import Queue, Empty
import json
import sys
import threading
import time

from HCSR04 import HCSR04
from servo_motor import SolenoidValve
from DC_motor import DCMotor
from stepper_motor import StepperMotor
from pins import expander



def main():

    # 1. Settings. Replace placeholder pins and calibrate the valve-open times.
    # Prefer real GPIO on the Pi; fall back to simulation if hardware is unavailable.
    demo = "--demo" in sys.argv or sys.platform == "darwin"

    # GPIO Pins
    SENSOR_TRIG_PIN = 17
    SENSOR_ECHO_PIN = 27
    DC_MOTOR_PIN = 12
    STEPPER_PINS = (4, 22, 13, 19)
    STEPPER_SLEEP_PIN = 26
    VALVE_WATER_CHANNEL = 0
    VALVE_SYRUP1_CHANNEL = 1
    VALVE_SYRUP2_CHANNEL = 2
    VALVE_SUGAR_CHANNEL = 3

    # Default Durations
    WATER_SECONDS = 4.0
    SYRUP1_SECONDS = 1.0
    SYRUP2_SECONDS = 1.0
    SUGAR_SECONDS = 1.0
    STIR_SECONDS = 3.0
    STIR_STEPS = 200
    COMPLETE_SECONDS = 6  # How long to show "Order complete".
    SENSOR_TIMEOUT_SECONDS = 10  # Missing echoes for this long switches to demo.
    IDLE_SECONDS = 3      # Minimum snowy idle time before detecting the next customer, to prevent accidental triggers.

    DC_FREQ = 100
    DC_DC = 50


    # 2. Keep the website running while this main thread operates the machine.
    # Multi-threading begins here.
    submitted_orders = Queue()
    website_stop_event = threading.Event()
    begin_order_pressed = threading.Event()
    # WEBSITE SECTION SWITCHER: idle -> intro -> ordering -> progress -> complete.
    # update_progress sends this variable to the canvas as "Website section".
    website_section = "idle"
    update_progress("idle", "Waiting for a customer…", busy=False, section=website_section, demo=demo)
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
            # 3. Detect a customer. Ignore invalid readings and close the sensor.
            if demo:
                print("Demo: customer detected.")
            else:
                distance_sensor = HCSR04()
                waiting_for_departure = not first_customer
                try:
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
                            if distance_m is not None and distance_m > 0.65:
                                waiting_for_departure = False
                            time.sleep(0.1)
                            continue
                        # Checks when customer is within range.
                        if distance_m is not None and 0 < distance_m <= 0.5:
                            print("Customer detected within range!")
                            break
                        time.sleep(0.1)
                except (ImportError, OSError, RuntimeError) as error:
                    if not website_thread.is_alive():
                        raise
                    demo = True
                    print("Hardware unavailable; continuing in DEMO mode:", error, flush=True)
                    update_progress("idle", "Demo: hardware unavailable", busy=False,
                                    section="idle", demo=True)
                finally:
                    try:
                        distance_sensor.close()
                    except Exception as error:
                        print("Sensor cleanup:", error)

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
            valve_water = None
            valve_syrup1 = None
            valve_syrup2 = None
            valve_sugar = None
            motor_dc_stirrer = None
            motor_stepper_stirrer = None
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
                if not demo:
                    try:
                        valve_water = SolenoidValve()
                        valve_water.setup_pins(pin=expander(VALVE_WATER_CHANNEL))
                        valve_syrup1 = SolenoidValve()
                        valve_syrup1.setup_pins(pin=expander(VALVE_SYRUP1_CHANNEL))
                        valve_syrup2 = SolenoidValve()
                        valve_syrup2.setup_pins(pin=expander(VALVE_SYRUP2_CHANNEL))
                        valve_sugar = SolenoidValve()
                        valve_sugar.setup_pins(pin=expander(VALVE_SUGAR_CHANNEL))
    
                        motor_dc_stirrer = DCMotor()
                        motor_dc_stirrer.setup_pins(pin=DC_MOTOR_PIN)
    
                        motor_stepper_stirrer = StepperMotor()
                        motor_stepper_stirrer.setup_pins(pins=STEPPER_PINS, sleep_pin=STEPPER_SLEEP_PIN)
                    except (ImportError, OSError, RuntimeError) as error:
                        # Nothing has dispensed yet. Close partial setup before simulating.
                        for component in (motor_stepper_stirrer, motor_dc_stirrer,
                                          valve_sugar, valve_syrup2, valve_syrup1, valve_water):
                            if component is not None:
                                try:
                                    component.close()
                                except Exception as cleanup_error:
                                    print("Hardware cleanup:", cleanup_error)
                        valve_water = valve_syrup1 = valve_syrup2 = valve_sugar = None
                        motor_dc_stirrer = motor_stepper_stirrer = None
                        demo = True
                        print("Hardware setup failed; continuing in DEMO mode:", error, flush=True)
                        update_progress("queued", "Simulating your drink…", section=website_section, demo=True)



                # Dispensing code.
                # 7a. Dispense water. Skip it when its duration is zero.
                if water_duration > 0:
                    print(f"Opening water for {water_duration:.2f} seconds")
                    update_progress(
                        "water", "Dispensing water…",
                        elapsed_duration / total_duration * 100,
                        duration=water_duration,
                        end_percent=(elapsed_duration + water_duration) / total_duration * 100,
                        section=website_section,
                    )
                    if demo:
                        time.sleep(water_duration)
                    else:
                        valve_water.run(duty_cycle=100, duration=water_duration)
                    elapsed_duration += water_duration

                # 7b. Dispense syrup 1. Skip it when its duration is zero.
                if syrup1_duration > 0:
                    print(f"Opening syrup1 for {syrup1_duration:.2f} seconds")
                    update_progress(
                        "syrup1", "Dispensing syrup 1…",
                        elapsed_duration / total_duration * 100,
                        duration=syrup1_duration,
                        end_percent=(elapsed_duration + syrup1_duration) / total_duration * 100,
                        section=website_section,
                    )
                    if demo:
                        time.sleep(syrup1_duration)
                    else:
                        valve_syrup1.run(duty_cycle=100, duration=syrup1_duration)
                    elapsed_duration += syrup1_duration

                # 7c. Dispense syrup 2. Skip it when its duration is zero.
                if syrup2_duration > 0:
                    print(f"Opening syrup2 for {syrup2_duration:.2f} seconds")
                    update_progress(
                        "syrup2", "Dispensing syrup 2…",
                        elapsed_duration / total_duration * 100,
                        duration=syrup2_duration,
                        end_percent=(elapsed_duration + syrup2_duration) / total_duration * 100,
                        section=website_section,
                    )
                    if demo:
                        time.sleep(syrup2_duration)
                    else:
                        valve_syrup2.run(duty_cycle=100, duration=syrup2_duration)
                    elapsed_duration += syrup2_duration

                # 7d. Dispense sugar. Skip it when its duration is zero.
                if sugar_duration > 0:
                    print(f"Opening sugar for {sugar_duration:.2f} seconds")
                    update_progress(
                        "sugar", "Dispensing sugar…",
                        elapsed_duration / total_duration * 100,
                        duration=sugar_duration,
                        end_percent=(elapsed_duration + sugar_duration) / total_duration * 100,
                        section=website_section,
                    )
                    if demo:
                        time.sleep(sugar_duration)
                    else:
                        valve_sugar.run(duty_cycle=100, duration=sugar_duration)
                    elapsed_duration += sugar_duration


                # 8. Stir with the DC motor and stepper running together.
                update_progress(
                    "stirring", "Stirring your drink…", elapsed_duration / total_duration * 100,
                    duration=STIR_SECONDS, end_percent=99, section=website_section,
                )
                if demo:
                    time.sleep(STIR_SECONDS)
                else:
                    motor_dc_stirrer.start(freq=DC_FREQ, dc=DC_DC)
                    try:
                        motor_stepper_stirrer.move(steps=STIR_STEPS, step_delay=STIR_SECONDS / STIR_STEPS)
                    finally:
                        motor_dc_stirrer.stop()

            except BaseException as error:
                website_section = "progress"
                update_progress("error", "Preparation stopped. Please check the machine.",
                                busy=False, section=website_section)
                if not isinstance(error, Exception):
                    raise
                print("Drink preparation failed:", error)
                time.sleep(COMPLETE_SECONDS)
                continue
            finally:
                # 9. Close all valves and motors, including after errors/Ctrl+C.
                # This list is only for cleanup; dispensing above uses explicit names.
                for component in (motor_stepper_stirrer, motor_dc_stirrer,
                                  valve_sugar, valve_syrup2, valve_syrup1, valve_water):
                    if component is not None:
                        try:
                            component.close()
                        except Exception as error:
                            print("Could not close component:", error)

            # 10. Show completion and return to waiting for the next customer.
            # SCREEN 5: completion, then the loop returns to snowy idle.
            website_section = "complete"
            update_progress("complete", ("Demo complete. No drink was dispensed." if demo else "Order complete. Enjoy your drink!"), 100,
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
