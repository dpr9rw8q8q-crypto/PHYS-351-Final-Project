# Bob-omb Tea Maker

This project uses a Raspberry Pi to take an order, dispense a drink, and stir it. The customer uses a JScratch touchscreen menu. `main.py` controls the sequence and tells the website what to display.

All of the main sequence is inside `def main()`. Read its numbered comments from top to bottom.

## Start the program

Open a terminal in the `final` folder and run:

```bash
python3 main.py
```

On a Mac, the program automatically uses demo mode. It opens Chrome, simulates customer detection, and waits instead of operating hardware.

To explicitly use demo mode, including on the Pi:

```bash
python3 main.py --demo
```

On the Pi, running without `--demo` first tries the real sensor, valves, and motors. If GPIO or I2C setup fails, it keeps the website running and switches to demo mode. A sensor returning no valid echoes for 10 seconds also triggers demo mode; valid readings of a distant customer continue normal waiting. Demo progress is labeled **DEMO**, and completion confirms that no drink was dispensed. Restart the program after fixing hardware to try GPIO again. The Pi needs its hardware libraries installed, I2C enabled, and the desktop available for Chromium. The pin assignments and dispensing times in the code are placeholders until checked against the actual machine.

The website opens this same page on Mac and Pi:

```text
http://localhost:8000/JScratch/canvas.html
```

The Pi opens it in kiosk mode. The Mac opens it in a browser window.

Use `main.py` for the complete machine. Running `website.py` alone starts the website, but does not run customer detection or prepare a drink.

Press **Ctrl+C** in the terminal to stop the program.

## The complete sequence

```text
Start the website once
        |
Show idle snow
        |
Detect a customer
        |
Play the sled intro
        |
Customer presses Begin Order
        |
Customer selects beverage, sugar, and size
        |
Customer presses Submit
        |
Save and read the order
        |
Dispense water, selected syrup, and sugar
        |
Stir the drink
        |
Show Order complete
        |
Return to idle snow and repeat
```

The website stays running throughout this sequence. It is not restarted between customers.

## 1. Settings at the top of main()

The first section contains the values you are most likely to adjust.

### Component pins

| Setting | Current value | Purpose |
| --- | --- | --- |
| `SENSOR_TRIG_PIN` | `17` | Distance sensor trigger |
| `SENSOR_ECHO_PIN` | `27` | Distance sensor echo |
| `DC_MOTOR_PIN` | `12` | DC stirring motor control |
| `STEPPER_PINS` | `(4, 22, 13, 19)` | Four stepper control signals |
| `STEPPER_SLEEP_PIN` | `26` | Stepper driver sleep control |
| `VALVE_WATER_CHANNEL` | `0` | Water valve expander channel |
| `VALVE_SYRUP1_CHANNEL` | `1` | Syrup 1 valve expander channel |
| `VALVE_SYRUP2_CHANNEL` | `2` | Syrup 2 valve expander channel |
| `VALVE_SUGAR_CHANNEL` | `3` | Sugar valve expander channel |

The sensor and motor pin numbers are **BCM GPIO numbers**. The valve channels are **AW9523B expander channels**, not Pi GPIO numbers. For example, `expander(0)` means channel 0 on the expander.

### Timing settings

| Setting | Current value | Meaning |
| --- | --- | --- |
| `WATER_SECONDS` | `4.0` | Water time for a small drink |
| `SYRUP1_SECONDS` | `1.0` | Syrup 1 time for a small drink |
| `SYRUP2_SECONDS` | `1.0` | Syrup 2 time for a small drink |
| `SUGAR_SECONDS` | `1.0` | Sugar time at 100% sugar for a small drink |
| `STIR_SECONDS` | `3.0` | Target stirring duration |
| `STIR_STEPS` | `200` | Number of stepper steps |
| `COMPLETE_SECONDS` | `6` | Time the completed screen stays visible |
| `IDLE_SECONDS` | `3` | Minimum idle time before checking for another customer |

These dispensing times do not represent a calibrated volume. Measure the actual flow and adjust the values for your machine.

## 2. The website thread

`main.py` starts `website_start()` in a separate thread:

```python
website_thread = threading.Thread(
    target=website_start,
    kwargs={
        "on_order": submitted_orders.put,
        "on_begin": begin_order_pressed.set,
        "stop_event": website_stop_event,
    },
    daemon=True,
)
website_thread.start()
```

This happens **before** the repeating customer loop, so the website starts only once.

The two parts work at the same time:

- The main thread checks the sensor and operates the machine.
- The website thread serves the menu, receives button presses, and answers progress requests.

`time.sleep()` pauses the main sequence without stopping the website.

The three shared objects have simple jobs:

| Object | Job |
| --- | --- |
| `begin_order_pressed` | Signals that Begin Order was pressed |
| `submitted_orders` | Notifies the main loop that Submit saved an order |
| `website_stop_event` | Tells the website to stop when the program ends |

## 3. The website section switcher

Look for this comment in `main.py`:

```python
# WEBSITE SECTION SWITCHER: idle -> intro -> ordering -> progress -> complete.
```

The variable is named **`website_section`**.

| Value | What the customer sees |
| --- | --- |
| `"idle"` | Snowy background while waiting for a customer |
| `"intro"` | Welcome animation and Begin Order button |
| `"ordering"` | Beverage, sugar, and size selections |
| `"progress"` | Preparation image, message, and progress bar |
| `"complete"` | Order complete message and 100% progress |

Changing the variable alone does not update the browser. Pass it to `update_progress()`:

```python
website_section = "ordering"
update_progress(
    "ready",
    "Choose your drink",
    busy=False,
    section=website_section,
)
```

There are two different ideas here:

- **Section** chooses the overall screen, such as `"progress"`.
- **Stage** describes the current task, such as `"water"`, `"sugar"`, or `"stirring"`.

Several dispensing stages use the same progress screen.

## 4. Customer detection and the intro

At the beginning of each cycle, the program shows idle snow and waits `IDLE_SECONDS`.

In hardware mode, it then checks the ultrasonic sensor:

- A valid distance greater than 0 and no more than **0.5 meters** means a customer is in range.
- A reading of `None` is ignored.
- After the first customer, the sensor must first see a distance greater than **0.65 meters**. This prevents immediately serving the same person again while they are still standing there.

The sensor is closed before moving on to ordering.

In demo mode, the program skips the sensor and simulates an arriving customer after the idle pause.

The program switches to `"intro"` and sends `customer=True` with the update. The website uses this arrival signal to play the sled animation once for that customer. It then shows Begin Order.

When the customer presses Begin Order, the website signals `begin_order_pressed`. The main loop switches to `"ordering"`.

## 5. Selecting and saving an order

The customer chooses three settings:

| Setting | Choices |
| --- | --- |
| Beverage | Water, Syrup 1, Syrup 2 |
| Sugar | 0%, 25%, 50%, 75%, 100% |
| Size | Small, Medium, Large |

They can tap arrows, tap option dots, or swipe the cup area. Continue advances to the next setting. Submit finishes the selection.

After Submit, `website.py` replaces the contents of:

```text
JScratch/results.txt
```

The file holds **one order**, for example:

```json
{"beverage": "syrup1", "sugar": 50, "size": "medium"}
```

The website finishes saving before notifying `submitted_orders`. It replaces the file atomically, so the main loop does not read a partly written order.

The main loop waits for that notification, then reads the file:

```python
order = json.loads(RESULTS.read_text(encoding="utf-8"))
beverage = order["beverage"]
sugar_percent = order["sugar"]
size = order["size"]
```

`RESULTS` is the file path imported from `website.py`. The notification is used only to know when to read it. Old file contents are not automatically processed when the program starts.

## 6. Turning choices into valve durations

Size sets a multiplier:

| Size | Multiplier |
| --- | --- |
| Small | `1.0` |
| Medium | `1.5` |
| Large | `2.0` |

The duration calculations are:

```python
water_duration = WATER_SECONDS * size_multiplier
sugar_duration = SUGAR_SECONDS * size_multiplier * sugar_percent / 100
```

Both syrup durations start at zero. Only the selected syrup gets a dispensing duration:

```python
if beverage == "syrup1":
    syrup1_duration = SYRUP1_SECONDS * size_multiplier
elif beverage == "syrup2":
    syrup2_duration = SYRUP2_SECONDS * size_multiplier
```

**Water is always the base of the drink.** Selecting a syrup adds that syrup to the water. Selecting Water leaves both syrup valves off. Sugar is controlled separately, so a Water order can still include sugar if a nonzero sugar level was selected.

### Example: medium Syrup 1 drink with 50% sugar

Using the current settings:

| Operation | Calculation | Duration |
| --- | --- | --- |
| Water | `4.0 * 1.5` | 6 seconds |
| Syrup 1 | `1.0 * 1.5` | 1.5 seconds |
| Syrup 2 | Not selected | 0 seconds |
| Sugar | `1.0 * 1.5 * 50 / 100` | 0.75 seconds |
| Stirring | `STIR_SECONDS` | About 3 seconds |

The planned preparation time is **11.25 seconds**, excluding setup and communication overhead.

## 7. Dispensing and stirring

Hardware mode creates each component explicitly:

```python
valve_water
valve_syrup1
valve_syrup2
valve_sugar
motor_dc_stirrer
motor_stepper_stirrer
```

The code then works through separate, labeled blocks:

1. Open the water valve for `water_duration`.
2. Open syrup 1 if `syrup1_duration` is greater than zero.
3. Open syrup 2 if `syrup2_duration` is greater than zero.
4. Open sugar if `sugar_duration` is greater than zero.
5. Run the DC motor and stepper together for stirring.

Each valve's `run()` method closes the valve after its duration. A zero-duration valve is skipped. All valves use digital HIGH to open and LOW to close, on both Pi GPIO and the expander. For example, `valve_water.run(duration=water_duration)` holds the output HIGH for the chosen time. Sugar percentage changes the **open time**. The valve driver does not use PWM.

During stirring, the DC motor uses 50% duty at 100 Hz. The stepper runs `STIR_STEPS` with a delay of `STIR_SECONDS / STIR_STEPS` between steps. With the current settings, that is 200 steps with a 0.015-second delay. Real stirring takes slightly longer because GPIO operations also take time.

In demo mode, the same stages and progress updates occur, but `time.sleep()` replaces hardware operation.

## 8. Live progress on the website

Before each operation, `main.py` calls `update_progress()` with:

- The stage name.
- A message to display.
- The starting percentage.
- The operation's planned duration.
- The percentage expected at the end of that operation.
- The current `website_section`.

`website.py` stores this shared state with a lock so its threads can access it consistently. The browser requests `/api/progress` roughly every 250 milliseconds and updates JScratch variables, including:

```text
Website section
Progress stage
Progress message
Progress percent
Progress busy
```

`JScratch/program/progress.js` uses those variables for its image, text, and progress bar.

The bar estimates progress from the configured times. It does not measure liquid flow or prove that a motor moved. During stirring it approaches 99%; after preparation and cleanup, the main loop publishes 100% and the complete section.

The website rejects another submission while a drink is being prepared.

## 9. Cleanup, completion, and repetition

The `finally` block attempts to close every component that was created. It runs after normal preparation, errors, and interruptions.

Valve and motor cleanup attempts to turn their outputs off. Pi PWM cleanup sets duty to zero and stops PWM. Expander output cleanup leaves its driver signal LOW.

After successful preparation, the program switches to `"complete"`, displays **Order complete. Enjoy your drink!**, and waits `COMPLETE_SECONDS`.

The loop then returns to `"idle"` and waits `IDLE_SECONDS`. In hardware mode, it waits for the previous customer to move away and a customer to approach. The website thread continues running throughout.

If preparation raises an error, the program publishes an error message, prints details in the terminal, waits `COMPLETE_SECONDS`, and returns through cleanup to the next cycle. This is different from a successful completed drink.

On Ctrl+C, cleanup is attempted, `website_stop_event` is set, and the main thread waits up to seven seconds for the website thread to stop.

## Files to know

| File | Purpose |
| --- | --- |
| `main.py` | Main sequence, settings, and website section switches |
| `website.py` | Local web server, order saving, Begin Order signal, and progress state |
| `HCSR04.py` | Ultrasonic sensor driver |
| `servo_motor.py` | `SolenoidValve` driver; the filename is retained from earlier work |
| `DC_motor.py` | DC motor driver |
| `stepper_motor.py` | Stepper motor driver |
| `pins.py` | Pi GPIO and expander pin wrapper |
| `assets/AW9523B.py` | AW9523B expander helper |
| `JScratch/canvas.html` | Website entry page used on Mac and Pi |
| `JScratch/intro.json` | Welcome text, company name, and intro timing |
| `JScratch/program/intro.js` | Idle scene and welcome animation |
| `JScratch/program/begin.js` | Beverage, sugar, and size menu |
| `JScratch/program/progress.js` | Preparation and completion display |
| `JScratch/js/tea-order.js` | Browser communication with Python |
| `JScratch/results.txt` | The latest submitted order |

## Common questions

**Why does the screen stay idle?**

On the Pi, check whether the sensor is returning valid readings. After the first drink, a reading greater than 0.65 meters is required before another approach can trigger the intro. In demo mode, arrival is simulated after the idle pause.

**Why does pressing Begin Order matter?**

It signals the main loop that the customer is ready. The code waits for this signal before allowing selection and submission.

**Why does a valve not open?**

First check its duration. The unselected syrup and 0% sugar are intentionally skipped. Also check whether demo mode is enabled. Hardware mode still requires the correct expander address, channels, drivers, and connections.

**Why does the progress bar move without hardware on my Mac?**

Mac mode is a timed demonstration. It uses the same screen updates without operating components.

**Why does a second copy of the program fail to start?**

Both copies would try to use port 8000. Stop the previous program before starting another.

## Run the automated checks

From the `final` folder:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

These checks use simulated components. They check the program logic and shutdown behavior without proving the physical wiring, flow rates, or touchscreen hardware.

## Code assistance

The code includes comments crediting OpenAI ChatGPT (Codex) assistance. Review the implementation and follow your course's requirements for tool use and attribution.


### Pi desktop shortcuts and startup errors

Keep `pi_launcher.py` in the repository and copy `Run Tea Maker.desktop` to the Pi desktop. This shortcut starts `main.py` without a terminal window. The launcher prefers a working Python installation with `RPi.GPIO`; if none has GPIO, the website can still operate as a demo. Both Wayland and X11 desktop sessions are supported. Chromium and a logged-in graphical desktop are still required.

If the shortcut displays a startup error, the traceback is saved in `~/.cache/bob-omb-tea/main.log`. Browser output is saved separately in `~/.cache/tea-maker-browser.log`. These logs identify errors unrelated to GPIO, such as a port already being used or a missing browser.

A hardware fault after dispensing starts stops that order and shows an error. It does not replay the partially dispensed order as a successful demo.


The small **×** in the top-right corner is always visible. Press it with a mouse or touch to stop the program immediately. During an order, the program runs its cleanup to switch off valves and motors, then closes its browser window. It also works when running `website.py` alone.


### Test a solenoid driver on BCM GPIO 21

Close the tea-maker app first, then run this from the repository folder on the Pi:

```sh
python3 servo_motor.py --pin 21 --seconds 5
```

The test sets LOW, holds HIGH for five seconds, sets LOW, and releases the GPIO. It prints GPIO readback and does not fall back to demo. Errors remain visible in the terminal. BCM GPIO 21 is physical header pin 40; physical pin 21 is a different GPIO. For another available BCM output, change `--pin`. A pin used by the touchscreen, SPI, another enabled peripheral, or another process may not be available.

The normal `main.py` still sends valve signals to expander channels 0–3; this standalone test does not change those assignments. A DEMO label means the main program is not operating hardware.

Use the GPIO as the control input of the valve driver/relay, with a suitable external valve supply and the grounding required by the driver. Do not power the solenoid coil directly from a Pi GPIO. A conventional three-wire hobby servo requires position pulses and will not be controlled correctly by this solenoid HIGH/LOW driver.


### Open error logs from the Pi desktop

Copy `Open Error Logs.desktop` to the Pi desktop. Right-click it and select **Allow Launching** or **Make Executable** if prompted. Double-click it to open `~/.cache/bob-omb-tea` in the file manager without opening a terminal. It works even if the project was moved or the tea maker is still running.

Open `main.log` for the tea-maker shortcut's errors, or `website.log` for the website-only shortcut's errors. The newest run is at the bottom. If the folder is empty, run one of those shortcuts first. Chromium's separate log is `~/.cache/tea-maker-browser.log`.
