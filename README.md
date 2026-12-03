# Bob-omb Tea Maker

This project uses a Raspberry Pi to take an order, dispense a drink, and stir it. The customer uses a JScratch touchscreen menu. `main.py` controls the sequence and tells the website what to display.

All of the main sequence is inside `def main()`. Read its numbered comments from top to bottom.

## Folder layout

```text
final/
├── main.py                 # Real hardware order sequence
├── demo.py                 # Run main.py with simulated GPIO
├── website.py              # Shared local website server
├── components/             # Sensor, valve, motor, RGB, and GPIO modules
│   └── drivers/            # AW9523B and LIS3DH low-level drivers
├── tools/                  # Desktop launcher and GPIO report utility
├── shortcuts/              # Copy these .desktop files to the Pi desktop
├── tests/                  # Automated checks
└── JScratch/               # Interface, animation, and results.txt
```

Run commands from this folder. Hardware imports use paths such as `from components.servo_motor import SolenoidValve`. To run a component's built-in test, use its module name:

```sh
python3 -m components.servo_motor
python3 -m components.HCSR04
python3 -m components.drivers.AW9523B --help
python3 tools/gpio_report.py --help
```

The sensor, valve, motor, and RGB tests operate real hardware. The RGB test runs until Ctrl+C.

After updating the Pi repository, replace the old desktop shortcuts with the files from `shortcuts/`; they now locate `tools/pi_launcher.py`. Keep the complete folder structure together. The three entry-point commands (`main.py`, `demo.py`, and `website.py`) are unchanged.

## Start the program

Open a terminal in the `final` folder and run:

```bash
python3 main.py
```

`main.py` always uses real hardware and stops at the first error after attempting cleanup. It never switches to a simulation. The Pi needs its GPIO/I2C libraries installed, I2C enabled, and a desktop session with Chromium. Check pin assignments and calibrate dispensing times against the actual machine.

For the complete animated demo on a Mac or Pi, run the separate script:

```bash
python3 demo.py
```

`demo.py` calls `main.main()` directly and runs the same order sequence and component drivers. It replaces GPIO/I2C endpoints and supplies simulated distance readings, so it never operates real hardware. All durations, pin assignments, sugar/size calculations, progress stages, and cleanup come from `main.py`. Progress is labeled **DEMO**, and completion says that no drink was dispensed. `main.py` keeps one sequential `def main()` with imports at the top. `demo.py` is only a small launcher for that function.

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
| `SENSOR_TRIG_PIN` | `21` | Distance sensor trigger |
| `SENSOR_ECHO_PIN` | `20` | Distance sensor echo |
| `DC_MOTOR_PIN` | `12` | DC stirring motor control |
| `STEPPER_PINS` | `(4, 22, 13, 19)` | Four stepper control signals |
| `STEPPER_SLEEP_PIN` | `26` | Stepper driver sleep control |
| `VALVE_WATER_PIN` | `expander(0)` | Water valve expander channel |
| `VALVE_SYRUP1_PIN` | `expander(1)` | Syrup 1 valve expander channel |
| `VALVE_SYRUP2_PIN` | `expander(2)` | Syrup 2 valve expander channel |
| `VALVE_SUGAR_PIN` | `expander(3)` | Sugar valve expander channel |

The sensor and motor pin numbers are **BCM GPIO numbers**. The valve channels are **AW9523B expander channels**, not Pi GPIO numbers. For example, `expander(0)` means channel 0 on the expander.

`expander(1)` declares channel 1 on the project's AW9523 at fixed address **0x58**. All `expander(0)` through `expander(15)` assignments use that board directly, without automatic detection. Declaring pins does not access hardware. Other expander addresses are rejected, and the driver is cached so each channel reuses the same board.

Connect with power off: **VIN → Pi 3.3 V (physical pin 1), GND → pin 6, SDA → GPIO2 (pin 3), SCL → GPIO3 (pin 5)**. INT and RST can remain disconnected on this breakout. Enable I2C with `sudo raspi-config` → Interface Options → I2C. Install `adafruit-blinka` and `adafruit-circuitpython-aw9523` in the Python environment used by the app. See [Adafruit's wiring/library guide](https://learn.adafruit.com/adafruit-aw9523-gpio-expander-and-led-driver/python-circuitpython) and [Raspberry Pi configuration](https://www.raspberrypi.com/documentation/computers/configuration.html).

From the repository root, `python3 -m components.drivers.AW9523B detect` checks the AW9523 identity at 0x58 without changing outputs. Terminal `read`/`write` commands use 0x58 directly; for example, `python3 -m components.drivers.AW9523B write 1 1` sets channel 1 HIGH and `python3 -m components.drivers.AW9523B write 1 0` sets it LOW. Read/write commands initialize the board and can reset other channel modes, so stop the app before using them.

You can change a valve assignment directly to a BCM GPIO number, for example `VALVE_WATER_PIN = 21`. Setup uses the assignment as written; do not wrap it in another `expander(...)` call.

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

In `demo.py`, the real sensor class still sets up and closes its simulated pins; only its distance readings are replaced. The main sequence handles arrival after the same idle pause.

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

In `demo.py`, main.py and the real component drivers execute unchanged. Their GPIO and I2C calls use in-memory endpoints, and sensor readings are simulated. Timing still comes from main.py.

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
| `main.py` | Hardware-only sequence, settings, and website section switches |
| `demo.py` | Runs main.py using simulated hardware endpoints; no copied order sequence |
| `website.py` | Local web server, order saving, Begin Order signal, and progress state |
| `components/HCSR04.py` | Ultrasonic sensor driver |
| `components/servo_motor.py` | `SolenoidValve` driver; the filename is retained from earlier work |
| `components/DC_motor.py` | DC motor driver |
| `components/stepper_motor.py` | Stepper motor driver |
| `components/pins.py` | Pi GPIO and expander pin wrapper |
| `components/drivers/AW9523B.py` | AW9523B expander helper |
| `tools/component_feedback.py` | Named try/except for each component setup, operation, and cleanup |
| `tools/order_progress.py` | Shared progress-bar percentage calculation |
| `tools/demo_hardware.py` | In-memory GPIO, PWM, and expander endpoints for demo |
| `JScratch/canvas.html` | Website entry page used on Mac and Pi |
| `JScratch/intro.json` | Welcome text, company name, and intro timing |
| `JScratch/program/intro.js` | Idle scene and welcome animation |
| `JScratch/program/begin.js` | Beverage, sugar, and size menu |
| `JScratch/program/progress.js` | Preparation and completion display |
| `JScratch/js/tea-order.js` | Browser communication with Python |
| `JScratch/results.txt` | The latest submitted order |

## Common questions

**Why does the screen stay idle?**

On the Pi, check whether the sensor is returning valid readings. After the first drink, a reading greater than 0.65 meters is required before another approach can trigger the intro. In `demo.py`, arrival is simulated after the idle pause.

**Why does pressing Begin Order matter?**

It signals the main loop that the customer is ready. The code waits for this signal before allowing selection and submission.

**Why does a valve not open?**

First check its duration. The unselected syrup and 0% sugar are intentionally skipped. Check which script you launched: `demo.py` never operates hardware. Hardware mode still requires the correct expander address, channels, drivers, and connections.

**Why does the progress bar move without hardware on my Mac?**

`demo.py` runs main.py and its component drivers on either Mac or Pi using simulated GPIO/I2C. The screen updates follow the same order sequence without activating physical components.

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

Keep `tools/pi_launcher.py` in the repository and copy `shortcuts/Run Tea Maker.desktop` to the Pi desktop. This shortcut starts `main.py` without a terminal window. Hardware shortcuts first prefer a working Python environment containing rpi-lgpio, lgpio, Blinka, busio, the AW9523 library, and smbus2; if none contains the full set, they prefer an expander-capable environment and then a GPIO-capable one. Install all packages in `requirements-pi.txt` in that environment to run every component. Menu/demo/website shortcuts do not require hardware imports. The chosen interpreter is recorded in each app log; if GPIO is unavailable, `main.py` raises an error. Use the separate demo shortcut to simulate the machine. Both Wayland and X11 desktop sessions are supported. Chromium and a logged-in graphical desktop are still required.

If the shortcut displays a startup error, the traceback is saved in `~/.cache/bob-omb-tea/main.log`. Browser output is saved separately in `~/.cache/tea-maker-browser.log`. These logs identify errors unrelated to GPIO, such as a port already being used or a missing browser.

A hardware fault after dispensing starts stops that order and shows an error. It does not replay the partially dispensed order as a successful demo.


The small **×** in the top-right corner is always visible. Press it with a mouse or touch to stop the program immediately. During an order, the program runs its cleanup to switch off valves and motors, then closes its browser window. It also works when running `website.py` alone.


### Test a solenoid driver on BCM GPIO 21

Close the tea-maker app first, then run this from the repository folder on the Pi:

```sh
python3 -m components.servo_motor
```

The simple test sets BCM GPIO 21 HIGH for one second, returns LOW, cleans up, and exits. Errors remain visible in the terminal. BCM GPIO 21 is physical header pin 40; physical pin 21 is a different GPIO. For another available BCM output, change `SOLENOID_PIN` at the top of `components/servo_motor.py`. A pin used by the touchscreen, SPI, another enabled peripheral, or another process may not be available.

The normal `main.py` still sends valve signals to expander channels 0–3; this standalone test does not change those assignments. A DEMO label means the main program is not operating hardware.

Use the GPIO as the control input of the valve driver/relay, with a suitable external valve supply and the grounding required by the driver. Do not power the solenoid coil directly from a Pi GPIO. A conventional three-wire hobby servo requires position pulses and will not be controlled correctly by this solenoid HIGH/LOW driver.


### Open error logs from the Pi desktop

Copy `shortcuts/Open Error Logs.desktop` to the Pi desktop. Right-click it and select **Allow Launching** or **Make Executable** if prompted. Double-click it to open the cached logs in a new Pi-targeted browser viewer without a terminal. It can be used while the tea maker is still running; keep tools/ inside the project.

Open `main.log` for the tea-maker shortcut's errors, `website.log` for the website-only shortcut, or `demo.log` for the demo shortcut. The newest run is at the bottom. If the folder is empty, run one of those shortcuts first. Chromium's separate log is `~/.cache/tea-maker-browser.log`.


### Stop on the first hardware error

`main.py` runs the hardware sequence in order, with the website on a separate thread to keep it responsive. It always stops and raises the first hardware error, attempts cleanup, and closes its browser. No `--strict` setting is needed. Demo flags and automatic fallback have been removed from `main.py`. Successful website requests are omitted from the log; HTTP errors are still logged.

`GPIO busy` during sensor setup means a requested GPIO could not be claimed. With the current settings, the trigger is BCM 17 and the echo is BCM 27. The error now names the exact BCM GPIO and input/output mode. Close other hardware programs and tests, and run `gpioinfo` on the Pi to inspect claimed lines and their consumers. If a touchscreen or other enabled kernel driver uses the pin, choose a genuinely unused GPIO and change both the wiring and the corresponding setting. Do not forcibly release a pin belonging to another device.


### Separate demo desktop shortcut

Copy `shortcuts/Run Demo.desktop` to the Pi desktop and allow launching if prompted. Keep `demo.py` and `tools/pi_launcher.py` in the repository. The shortcut finds the repository in the same home/Documents locations as the other shortcuts and starts the full simulated order cycle without a terminal. It writes errors to `~/.cache/bob-omb-tea/demo.log`.

Use `shortcuts/Run Tea Maker.desktop` for real hardware, `shortcuts/Run Demo.desktop` for simulation, and `shortcuts/Run Website Only.desktop` for the website by itself. Close one before opening another; they share the same port and launcher lock. The × button stops either full program and the website-only script.


### Component feedback and shared demo logic

The explicit component names and numbered comments remain in `main.py`. Repeated error handling is in `tools/component_feedback.py`. Each `components.setup(...)` and `components.run(...)` call has its own `try/except` inside that helper, so a failure is identified immediately. For example:

```python
valve_water = components.setup("Water valve", SolenoidValve, pin=VALVE_WATER_PIN)
components.run("Water valve", valve_water.run, duration=water_duration)
```

The log shows setup settings, success, and errors such as `Water valve setup failed: ...` or `Stepper stirrer operation failed: ...`. The sensor has its own named `try/except` in main.py. Errors retain their original traceback, stop preparation, and attempt cleanup of every component initialized so far. Cleanup errors also prevent reporting an order as complete.

`demo.py` uses Python's standard-library `unittest.mock.patch` only to replace hardware endpoints and sensor readings. It then calls the real `main.main()`. Edit timings and order behavior in `main.py` once; demo runs those changes automatically. The real valve, motor, sensor setup, and cleanup code are exercised. Demo cannot prove wiring, available GPIO ownership, flow rate, or motor movement.

Hardware mode keeps the existing Pi modules: `RPi.GPIO` for native GPIO/PWM, and `board`/`adafruit_aw9523` for the expander. No new third-party runtime dependency was added. The helpers use the Python standard library, which also runs on Raspberry Pi OS.


### Centering the Pi screen

The browser opens fullscreen on the Pi, and the interface preserves its 480×320 (3:2) layout, centered horizontally and vertically. On screens with a different aspect ratio, black margins keep the complete interface visible. The top-right × remains available.

On the Pi's labwc Wayland desktop, `website.py` requires `wlr-randr` to confirm the configured output or an enabled SPI/DSI/DPI panel. A required app-specific rule moves each new window to that panel and makes it fullscreen. On X11, `xrandr` and `wmctrl` locate the panel and place the new window. Missing panels/tools produce an error rather than silently falling back to the monitor. Existing labwc settings are backed up and unrelated application rules are preserved.

These settings apply to main, demo, and website-only shortcuts because all use the same `website.py`. They control placement when the app starts; they do not install automatic startup at Pi boot.


### Touchscreen component tester

Opening a component's settings or changing its selected pins now claims its output pins and holds them inactive immediately, on both BCM GPIO and AW9523 expander channels. Active-HIGH outputs idle LOW; direct common-anode RGB outputs idle HIGH (off). Run Test stays disabled until that preparation succeeds. Only Run activates the test; completion or Stop restores the inactive outputs while the component settings remain open. Returning to the component list or closing the tester writes their inactive level before releasing its selected outputs. Do not run another hardware app alongside the tester.

Inputs (ultrasonic echo, RGB button, and digital Read input) are never driven LOW or HIGH. Ultrasonic trigger pulses, DC PWM/duty, RGB color selection, and stepper sequencing still operate normally during Run; Run does not force all motor signals HIGH together. The RGB tester reads its polarity from `RGB_ACTIVE_HIGH` in `components/RGB.py`. Direct common-anode wiring needs False (LOW turns a color on, HIGH turns it off); the active-HIGH driver option uses True.

Copy `shortcuts/comp test.desktop` to the Pi desktop and allow launching if prompted. Keep the whole repository, including `tools/` and `components/`, together. The shortcut opens a fullscreen Chromium menu without a terminal. Close the tea-maker/demo first; the program shortcuts share a lock to prevent simultaneous hardware use.

1. Choose **Solenoid valve**, **DC motor**, **Stepper motor**, **Ultrasonic sensor**, **RGB light / button**, **Accelerometer**, or **GPIO / AW9523**.
2. Tap a number to open the on-screen keypad. Tap digits, then **Done**. No keyboard is required.
3. **BCM** means a native Pi GPIO number (0–27), not a physical header position. Each pin has **Pi GPIO** and **Expander** buttons. Choose **Expander**, then tap its channel number to enter 0–15. The expander address is fixed at **0x58**; no address selection is needed. Ultrasonic signals require native GPIO. LIS3DH uses I²C on BCM 2/3 with address 0x18 or 0x19.
4. Adjust pins, motor duty/frequency, step count/direction, RGB colors/button, or digital input/output mode. Timed valve, motor, stepper, and digital output tests accept a duration up to 99 seconds. RGB, distance, acceleration, and digital input loops run until Stop.
5. Press **Run Test**. **Details** shows readings, tracebacks, and cleanup messages. **Stop** interrupts the test and attempts output shutdown; **×** stops an active test and closes the tester.

The solenoid test works for water, syrup 1, syrup 2, or sugar: choose that valve's actual signal pin. DC PWM requires a native GPIO; expander DC control accepts only 0% or 100%. The tester rejects duplicate pins and native BCM 2/3 assignments that would conflict with an expander used in the same test. Other processes, enabled peripherals, and touchscreen wiring can still reserve a GPIO.

These are real component tests, with no automatic demo fallback. Use proper motor/valve drivers and external power; GPIO cannot power a coil directly. Existing GPIO/I²C libraries must be installed. Sensor values and electrical faults are shown on screen; a completed software test does not prove mechanical operation.

Tester startup errors: `~/.cache/bob-omb-tea/component_test.log`. Last test output: `~/.cache/bob-omb-tea/component_test-last.log`. Both are in the folder opened by **Open Error Logs**.

To open it manually from the repository root:

```sh
python3 tools/component_test.py
```

The menu is `tools/component-test.html` / `tools/component-test.js`, and the worker/controller is `tools/component_test.py`. The worker passes the selected GPIO/expander assignments and test options to each component module’s own `main()` function. There are no separate hardware loops in the tester. Stop sends SIGINT (the terminal Ctrl+C equivalent) to that worker, and the component’s `finally` block closes its hardware before the settings menu reclaims inactive outputs. Setup failures also run component cleanup.


`shortcuts/Comp Tools.desktop` also opens the touchscreen component tester. Copy this shortcut to the Pi desktop and keep `tools/` inside the project.


## Raspberry Pi 5 compatibility review — December 2, 2026

The software was reviewed and tested locally with simulated hardware. Physical GPIO ownership, electrical response, touchscreen wiring, flow rates, and mechanical travel still need validation on the actual Pi 5.

### One-time Pi environment setup

Create the environment **on the Pi**, rather than copying a Mac virtual environment. Use Raspberry Pi OS Desktop with Chromium, I2C enabled, and access to `/dev/i2c-1` and the GPIO devices. The GPIO backend must be **rpi-lgpio**, which provides the existing `import RPi.GPIO` interface. Do not install original `RPi.GPIO` and `rpi-lgpio` into the same environment. See the [backend installation instructions](https://rpi-lgpio.readthedocs.io/en/latest/install.html).

```sh
python3 -m venv --system-site-packages .venv
.venv/bin/python3 -m pip install -r requirements-pi.txt
.venv/bin/python3 main.py
```

If the system already exposes original `RPi.GPIO`, follow the linked installation instructions to resolve that conflict before creating a shared-system-packages environment. Do not overwrite a copied Mac `.venv`; recreate it on the Pi. Required Python packages are listed in `requirements-pi.txt`; Chromium and a graphical desktop are separate OS requirements. Enable I2C through Raspberry Pi Configuration / raspi-config. Run as the desktop user with GPIO/I2C permissions.

The launcher now prefers an interpreter providing the lgpio-backed `RPi.GPIO` module. `components/pins.py` rejects the original backend on a Pi 5 with an explicit message. The compatibility layer selects the appropriate gpiochip; the project does not hardcode gpiochip0 or gpiochip4. See [rpi-lgpio behavior differences](https://rpi-lgpio.readthedocs.io/en/latest/differences.html).

### Changes and reviewed behavior

- `main.py` checks duplicate pins and conflicts with I2C BCM2/3 before hardware setup, keeps its sequential comments, and stops on real hardware errors. A failed website startup is detected before sensor setup. A nonzero Chromium exit is reported instead of leaving an invisible server waiting for orders.
- DC motor cleanup stops and destroys PWM before releasing its GPIO. This matters because [rpi-lgpio's PWM destructor also calls stop](https://rpi-lgpio.readthedocs.io/en/latest/_modules/RPi/GPIO.html). Partially initialized PWM and repeated close are handled.
- Stepper shutdown attempts every pin even when one write/close fails. Invalid step counts, delays, direction, and duplicate coil/sleep pins are rejected. Its standalone defaults now match main.py.
- HC-SR04 requires two distinct native BCM GPIO pins. Its standalone trigger default now matches main.py (BCM16). The echo must be level shifted; readings under Linux are approximate. The configured 10-second no-valid-echo timeout can also expire if the sensor simply sees no reflector in range, so position/calibrate it for the intended idle environment.
- RGB setup rejects duplicate signals, retains partial setup for cleanup, and handles active-low expander shutdown. Verify the real LED/driver polarity and external button pull-up.
- LIS3DH regular I2C reads no longer import GPIO. Its I2C handle is closed when initialization fails, and optional interrupts use the shared GPIO backend only when requested.
- AW9523B uses the official `adafruit_aw9523` API through Blinka, one cached board per address, push-pull GPIO outputs, and preloaded LOW output latches. The library exposes digital channels 0–15; it does not provide Pi-style PWM or internal pull resistors. See the [official API](https://docs.circuitpython.org/projects/aw9523/en/latest/api.html).
- Demo still runs main.py and real component drivers using simulated hardware endpoints. Desktop shortcuts and the component tester use the same module layout. `tools/` stays inside the repository; only `shortcuts/` should be moved to the desktop.

### Physical items that code cannot establish

The current main sequence uses HC-SR04, four valves, the DC motor, and the four-input stepper driver. RGB/button and LIS3DH have component tests but are **not used in main.py**. MCP3008 has no driver in this project. Existing circuit images may show older pin assignments; use the current constants and updated `Pin Connections.txt`.

For a DRV8833, the four-input stepping pattern matches its interface; it will not work unchanged with a STEP/DIR board. The [Adafruit DRV8833 board](https://learn.adafruit.com/adafruit-drv8833-dc-stepper-motor-driver-breakout-board/pinouts) has a 2.7–10.8 V motor supply range. Check motor winding current and current-limit configuration.

The IRL640's [datasheet](https://www.vishay.com/docs/91305/irl640.pdf) specifies on-resistance at 4 V and 5 V gate drive, not at 3.3 V. An adequate gate driver or a switching device verified for the available logic level is needed for dependable motor operation. The valve drivers likewise must accept the expander's actual output voltage and provide coil power/flyback protection. No software test proves these electrical conditions.

The display model and its kernel overlay must be Pi-5-compatible and must not reserve the chosen sensor/motor GPIO. A pin reported busy must be diagnosed with `gpioinfo` or the GPIO report; it is not forcibly reassigned by this project.


### GPIO underneath the 26-pin touchscreen connector

The supplied PCB photo shows a blue 3.5inch RPi Display marked 480×320 and XPT2046. It visually matches the LCDWIKI MPI3501-style SPI display, but no unique SKU/revision is visible. Identification from that photo remains an inference. The linked Notion page could not be accessed. For the [LCDWIKI MPI3501 interface](https://lcdwiki.com/3.5inch_RPi_Display), the manufacturer lists physical pins 3, 5, 7, 8, 10, 12, 13, 15, and 16 as not connected to the display. This is not a universal pinout for every 3.5-inch screen.

With the present main.py, physical 3/5 are already the shared I2C bus, and physical 7/13/15 are already used by the stepper or sensor. The remaining candidates are physical **8 (BCM14), 10 (BCM15), 12 (BCM18), and 16 (BCM23)**, provided the actual display matches that interface and no other peripheral/overlay claims them. UART functionality on BCM14/15 must not be active when they are used as ordinary GPIO. Access to physically covered pins requires an appropriate breakout or stacking header.

Do not confuse physical pin 16 (BCM23) with `SENSOR_TRIG_PIN = 16`, which means BCM16 / physical pin 36. The full conditional list is saved in `Pin Connections.txt`.

Native digital I/O tests now explicitly set the inactive output level before cleanup. RGB shutdown passes its configured inactive polarity, including active-low expander channels. These paths have dedicated regression checks in addition to the existing shared-main/demo and component tests.


### All apps on the small Pi screen — no folder scrolling

Open `shortcuts/00 All Apps.desktop` (shown as **00 All Apps**). This opens a fullscreen six-button menu sized for 480×320: **Tea Maker**, **Demo**, **Comp Test**, **Website Only**, **Error Logs**, and **GPIO Report**. All six fit without scrolling. The menu closes before opening your choice. Reopen **00 All Apps** to choose something else. Close a running hardware app before starting another.

Move/copy the entire `shortcuts/` folder to the Pi desktop if desired, but leave `tools/` inside the project. Refresh the desktop shortcuts from this updated folder. The 00 prefix places the menu first when the file manager sorts by name, so you only need to reach that one icon. Allow launching / make executable with the file manager if prompted.

Comp Test now explicitly requests a headerless Chromium app window using its own browser profile, separate from the ordering website. On the Pi it also uses kiosk mode and the same touchscreen targeting as website.py. On Mac it requests a maximized app window. Ordinary website.py/main.py/demo.py browser launch behavior is unchanged.

Comp Test settings and results also have **↑ / ↓** buttons for mouse/touch scrolling without a wheel. The component-choice menu is condensed to fit the small screen. App-menu diagnostics use the same Pi-targeted browser viewer; no terminal window is opened.

The menu uses `tools/app_menu.py` and `tools/app-menu.html` on local port 8018, with its own browser profile and launcher lock. Machine/tester apps retain their shared lock on port 8000. GPIO Report writes `~/.cache/bob-omb-tea/gpio_report.log` and opens the Pi-targeted browser log viewer.


### New windows on the Pi touchscreen only

Every app shortcut requests a new browser window. Wayland/labwc placement now requires an enabled panel matching `website.OUTPUT` (normally `SPI-1`) or an SPI/DSI/DPI output. The launcher does not fall back to an HDMI monitor if no panel is detected. `wlr-randr` must be installed and the labwc rule reload must succeed.

Under X11, `xrandr` locates the panel and `wmctrl` moves the newly created matching browser window to its coordinates before applying fullscreen. These tools are required for X11 placement. If the output has a different name, update `OUTPUT` in website.py to the actual touchscreen name. No global monitor layout/primary-display setting is changed.

Error Logs and GPIO Report now open in a dedicated browser viewer on the same Pi panel, rather than the desktop's default file manager/editor. This applies both to **All Apps** and **Open Error Logs.desktop**. The viewer has log selection, refresh, ↑/↓, Latest, and a read-only GPIO report button. It uses port 8019 and a separate browser profile/lock, so it can display errors while a hardware app is active.

### Component duration and Cancel

Comp Test accepts **0.1 through 99 seconds** for timed valve, DC motor, stepper, and digital output tests. Continuous RGB/sensor/digital input main loops have no duration field and run until Stop. **Stop** interrupts the current test while keeping the tester open. **Cancel** (also available as **Cancel & close** in Details) interrupts a running test, attempts component shutdown, and closes the tester browser. The header × performs the same Cancel action.

### Pi animation performance

JScratch automatically uses a lighter rendering mode on Linux/Pi: native screen
resolution, a 60 FPS simulation target, and cached static SVG artwork. Mac previews
keep the detailed 2x canvas. The layout, text positions, snow, and controls are the
same. Static UI labels are cached; live progress text and values still update.
Restart the website after updating the JScratch files. For a browser comparison,
append `?quality=pi` or `?quality=high` to `/JScratch/canvas.html`.

Run the rendering cache checks from the project folder with
`node tests/test_jscratch_performance.cjs`.

### Animation smooth on HDMI but slow on the SPI screen

Pi mode now uses a bounded timer for JScratch simulation, drawing, pointer queues,
and order transport, rather than waiting for the screen's requestAnimationFrame
callbacks. The Pi ordering window also passes Chromium's
`--disable-frame-rate-limit` switch to bypass browser compositor frame limiting.
JScratch remains limited to 60 updates/second. This is a workaround for display
frame pacing, not a guarantee of 60 physical screen refreshes per second.
`PI_FRAME_PACING = False` in website.py disables the Chromium switch for comparison.
Mac previews retain normal browser frame pacing.

Close the running app fully and reopen it after updating; an already running
Chromium window keeps its old launch flags. All main/demo/website shortcuts use
this shared launcher.

If it is still slow, choose **GPIO Report**, then **Error Logs**, and select
`display_report.log`. This read-only report records display modes, drivers, SPI
clock configuration and display-related boot settings. It does not alter them.
You can also run `python3 tools/display_report.py` from the project folder.

Pi mode shows a small diagnostic counter at the bottom left: `JS … fps` is how
many engine frames JavaScript produces, and `draw … ms` is CPU time spent issuing
the latest canvas draw. These are not measured LCD refresh rates or GPU timings.
If JS is near 60 FPS while the screen visibly updates once per second, the
remaining bottleneck is downstream of the JS frame loop (browser/compositor/
driver/display). Add `?stats=0` to hide it, or remove the `showStats` setting in
canvas.html after troubleshooting. Use `?quality=pi&stats=1` for a Mac comparison.

### Continuous ultrasonic sensor test

Close Tea Maker and other component tests first so only one process owns the
sensor pins. From the project folder, run the wiring configuration you use:

```bash
# Working lab task1.py wiring:
python3 components/HCSR04.py --trig 17 --echo 27

# Current main.py wiring:
python3 components/HCSR04.py --trig 16 --echo 27
```

Numbers are BCM GPIO numbers, not header positions. Without arguments the test
uses `HCSR04_TRIG_PIN` and `HCSR04_ECHO_PIN` at the top of components/HCSR04.py.
The test repeats every 0.5 seconds until Ctrl+C, then releases its GPIO pins.
Use `--interval 0.2` to change the test interval (minimum 0.065 seconds).

The reader uses a short 10-microsecond trigger and enforces at least 65 ms between
triggers. Echo edges are captured with lgpio kernel event timestamps, not Python
polling timestamps. Distance uses the difference between those nanosecond edge
timestamps, even when the Python callbacks are delivered late. `read_distance()` returns meters or None; `last_error` explains a failed
reading, and `last_pulse` holds the most recent completed echo pulse in seconds.
`test_continuously()` prints distances and diagnostics after `setup_pins()`.
Comp Test also prints the reason for invalid echoes.

The working task1.py uses Python rising/falling-edge polling, BCM 17/27, and
rejects pulses above 25 ms. The component now uses timestamped edge events instead. Those are distinct from the standalone
component's and main.py's pin settings. task3.py tests the accelerometer.
Run the continuous test standalone first. It prints `lgpio kernel edge timestamps`
to confirm you are running the updated code. Expected round-trip pulse widths
are approximately 292 microseconds at 5 cm and 4665 microseconds at 80 cm.
No distance offset or multiplier has been added. The physical wiring, target,
and sensor still determine whether the received echo is valid. Test a flat target at 5–20 cm before testing near the HC-SR04's approximately
2 cm minimum range. Standard 5 V HC-SR04 Echo outputs need a divider/level shifter
before reaching a Pi GPIO input.


The HC-SR04 driver opens its own lgpio handle and detects the header controller
by its `pinctrl-rp1`/`pinctrl-bcm` label, rather than assuming gpiochip0 or gpiochip4.
An explicitly set `RPI_LGPIO_CHIP` overrides this choice. It disables echo debounce,
registers both edges before triggering, and closes only its own handle during
cleanup. This requires `lgpio`, already a dependency of the Pi's `rpi-lgpio` setup;
it is also listed explicitly in requirements-pi.txt. Demo uses an in-memory lgpio
endpoint and never opens a real controller.


AW9523 `AttributeError: module 'board' has no attribute 'I2C'`: the helper supports both `board.I2C()` and `busio.I2C(board.SCL, board.SDA)`. Update `components/drivers/AW9523B.py` on the Pi. If the imported module also lacks SCL/SDA, inspect it with `python3 -c "import board; print(board.__file__); print('SCL:', hasattr(board, 'SCL'), 'SDA:', hasattr(board, 'SDA'))"`. Rename a project-local `board.py` if it shadows Blinka, or correct the Python environment so `import board` comes from `adafruit-blinka`. Do not install the unrelated package named `board`. See [Adafruit's Blinka setup](https://learn.adafruit.com/circuitpython-on-raspberrypi-linux/installing-circuitpython-on-raspberry-pi).


Direct Adafruit #3350 RGB button test: `python3 -m components.RGB` selects white while released and magenta while pressed. Ctrl+C stops the test and switches the LEDs off. Edit `RGB_IDLE_COLOR` and `RGB_PRESSED_COLOR` in `components/RGB.py` to change both the standalone test and shortcut defaults. Defaults are AW9523 0x58 channels R=1, G=2, B=3, switch=4. Connect the common LED anode to 3.3 V and its color cathodes directly to channels 1/2/3. The two switch contacts are separate from the LED: connect one to GND and the other to channel 4, with a 10 kΩ pull-up from channel 4 to 3.3 V. The AW9523 has no internal pulls. See [button pin functions](https://www.adafruit.com/product/3350) and [external pull-up example](https://learn.adafruit.com/adafruit-aw9523-gpio-expander-and-led-driver/python-circuitpython).


After `light = RGBLight(); light.setup_pins()`, call `light.update_button()` regularly in your main loop. The shared defaults are white released and magenta pressed; pass `idle_color` and `pressed_color` to choose other colors. It returns `True` while held and immediately selects the idle color on the next update after release. Call it regularly (the standalone test polls every 10 ms); it does not sleep or start a background thread. Repeated calls with an unchanged color do not rewrite the LED outputs, and unwanted color channels switch off before the new ones turn on. You can also call `set_color("red")`, `is_pressed()`, `off()`, and `close()` directly. Always call `close()` in `finally`.


Comp Test reads its initial pin assignments from the component modules at page load, using `/api/test/defaults.js`. There is no separate JavaScript pin map to keep in sync. Its RGB test calls `components.RGB.main()` with the selected pins, polarity, and colors, using the same `RGBLight.update_button()` method and 10 ms polling as the standalone script; choose released and pressed colors in the menu, or disable button color changes to test a fixed color. All desktop shortcuts and the All Apps menu dispatch through `tools/pi_launcher.py`, and each component uses the shared `components/pins.py` interface with expander address fixed at 0x58. RGB and valve channels overlap in the current standalone configurations: use the component tests separately, and assign distinct channels before integrating both into main.py.


Comp Test entry points: valve → `components.servo_motor.main(pin, duration)`; DC → `components.DC_motor.main(pin, freq, dc, duration)`; stepper → `components.stepper_motor.main(pins, sleep_pin, steps, direction, duration)`; distance → `components.HCSR04.main(trig, echo)`; RGB → `components.RGB.main(red, green, blue, button, active_high, idle_color, pressed_color)`; accelerometer → `components.LIS3DH.main(address)`; digital I/O → `components.pins.main(pin, mode, duration)`. These entry points remain callable with no arguments from the terminal. A stepper duration sets the delay per step; it does not replace the coil sequence with constant HIGH.


RGB color mixing: direct common-anode RGB connections on three expander channels (`RGB_ACTIVE_HIGH = False`) automatically use the AW9523's 8-bit LED current dimming. `light.set_color("orange")`, `"purple"`, `"pink"`, `"lime"`, and `"warm_white"` are available alongside red/green/blue/yellow/cyan/magenta/white/off. Use `light.set_rgb(255, 70, 0)` for independent 0–255 channel levels. This is hardware current control rather than software PWM over I2C. Only the selected LED channel mode bits change; button and motor/valve pins retain digital GPIO mode. LED full scale uses the chip's quarter-current range (~9.3 mA/channel); that range setting is shared by any other LED-mode channels on the same chip. Native GPIO or active-HIGH driver wiring keeps the existing digital 0/255 combinations and does not support intermediate levels through this method. Comp Test lists the same presets and still calls the RGB module's main().

To check mixed colors without editing the defaults, stop other hardware apps and run `python3 -c "from components.RGB import main; main(idle_color='orange', pressed_color='purple')"`. Stop with Ctrl+C. Color perception depends on the actual LED and supply: if two-channel mixes still show only one emitter, check the common-anode connection, shared ground, and individual channel wiring/voltage. Software tests verify register values but cannot verify emitted color. See [Adafruit's LED dimming description](https://learn.adafruit.com/adafruit-aw9523-gpio-expander-and-led-driver/overview).


RGB Comp Test settings show the red/green/blue/button pins first, then separate **Idle color** and **Pressed color** selection boxes. Wiring/polarity and fixed-color test options are collapsed below them. Choosing a color only updates the settings; Run Test passes them to `components.RGB.main()`, and Stop interrupts that loop and runs cleanup. All other components use their respective `main()` entry points with the selected settings as well.
