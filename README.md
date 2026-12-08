# Bob-omb Tea Maker

This project uses a Raspberry Pi to take an order, dispense a drink, and stir it. The customer uses a JScratch touchscreen menu. `main.py` controls the sequence and tells the website what to display.

The main sequence is inside `def main()`. Supporting calculations and hardware helpers live in `main_backend.py`.

## Folder layout

```text
final/
├── main.py                 # Real hardware order sequence
├── main_backend.py         # Calculations, setup, website lifecycle, cleanup
├── website.py              # Shared local website server
├── components/             # Sensor, valve, motor, RGB, and GPIO modules
│   └── drivers/            # AW9523B and LIS3DH low-level drivers
├── tools/                  # Desktop launcher and GPIO report utility
├── shortcuts/              # Copy these .desktop files to the Pi desktop
├── tests/                  # Demo, valve calibration, website tester, automated checks
├── docs/                   # Pin Connections.txt and circuit reference images
└── JScratch/               # Interface, animation, and results.txt
```

Run commands from this folder. Hardware imports use paths such as `from components.valve import SolenoidValve`. To run a component's built-in test, use its module name:

```sh
python3 -m components.valve
python3 -m components.HCSR04
python3 -m components.drivers.AW9523B --help
python3 tools/gpio_report.py --help
```

The sensor, valve, motor, and RGB tests operate real hardware. The RGB test runs until Ctrl+C.

After updating the Pi repository, replace the old desktop shortcuts with the files from `shortcuts/`; they now locate `tools/pi_launcher.py`. Keep the complete folder structure together. `main.py` and `website.py` remain at the root; the demo and manual valve test now live in `tests/`. Old Demo desktop shortcuts are redirected by the launcher.

## Independent website hardware tester

Open **All Apps → Website Test**, use `shortcuts/Website Test.desktop`, or run:

```sh
python3 tests/website_test.py
```

Choose one section and press **Run Test**:

| Test | What runs | Where it ends |
| --- | --- | --- |
| Beginning / ultrasonic | Real HC-SR04, idle screen and recognition | Intro after customer detection |
| Accelerometer | Real SPI1 LIS3DH with the live leveling screen | First in-range reading after the 3-second display time |
| Making | Water, selected syrup, then servo lift + DC stirring | Completion screen after hardware cleanup |
| Conveyor | Stepper cup movement only | Completion screen after the motor is released |
| Servo | MG996R to working angle, hold, return | Completion screen after returning to rest |

RGB is disabled for all five. Sensor tests never start valves/motors; making
skips both sensors, the conveyor, and physical button confirmation. The conveyor
test runs only the stepper; Servo runs only the lift. Making includes the servo
while the DC stirrer runs. Drink, cup size, and
sweetness can be selected for making. Pin assignments and durations come from
`main.py`. Each test ends without starting the next component. The website stays
open on that stage's result; **Back** returns to the test selector. On-screen
Begin/Order actions are blocked in this tester to prevent chaining stages.

**Stop** sends Ctrl+C to the isolated worker and waits for cleanup. **Details**
shows its errors. Closing the tester stops the worker too. The display uses the
actual JScratch canvas; tests reuse `main_backend.py` rather than duplicate the
hardware logic. Close other hardware apps before starting this tester.

The current ultrasonic assignments are **TRIG GPIO5, physical pin 29**, and
**ECHO GPIO6, physical pin 31**. GPIO22 is reserved by `piscreen`. Comp Test and the website tester use these `main.py`
settings. The unchanged standalone component can be run with explicit pins:
`python3 components/HCSR04.py --trig 5 --echo 6`.

The root keeps the application entry points: `main.py`, `main_backend.py`, and
`website.py`. Test apps are in `tests/`; launchers/helpers are in `tools/`;
wiring notes and reference images are in `docs/`. Keep the whole tree together
when copying the project to the Pi. Copy the updated shortcuts to its desktop.

## Start the program

Open a terminal in the `final` folder and run:

```bash
python3 main.py
```

`main.py` always uses real hardware and stops at the first error after attempting cleanup. It never switches to a simulation. The Pi needs its GPIO/I2C libraries installed, I2C enabled, and a desktop session with Chromium. Check pin assignments and calibrate dispensing times against the actual machine.

For the complete animated demo on a Mac or Pi, run the separate script:

```bash
python3 tests/demo.py
```

`tests/demo.py` calls `main.main()` directly and runs the same order sequence and component drivers. It replaces GPIO/I2C endpoints and supplies simulated distance readings, so it never operates real hardware. Settings come from `main.py`; calculations, progress, and cleanup come from `main_backend.py`. Progress is labeled **DEMO**, and completion says that no drink was dispensed. `main.py` keeps one sequential `def main()` with imports at the top. `tests/demo.py` is only a small launcher for that function.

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
Show live leveling for 3 seconds; wait for an in-range reading
        |
Flash RGB faster and wait for physical button press
        |
Dispense water and the selected syrup amount
        |
Move the cup on the conveyor
        |
Stir with the DC motor
        |
Return cup on conveyor (CCW)
        |
Show Order complete
        |
Return to idle snow and repeat
```

The website stays running throughout this sequence. It is not restarted between customers.

## Settings and the readable main loop

`main.py` contains an editable `SETTINGS` block and the complete order loop.
Each helper receives that whole object and reads the values it needs in
`main_backend.py`. Pins, durations, button timing, and stage colors are all
adjustable together at the top of `main.py`, without long argument lists:

```python
machine.wait_for_customer(SETTINGS)
order = machine.wait_for_order(SETTINGS)
recipe = calculate_recipe(SETTINGS, order)
machine.wait_for_level(SETTINGS)
machine.wait_for_prepare_press(SETTINGS)
with prepare_drink(SETTINGS, recipe, stirring=False, rgb=machine.rgb) as drink:
    drink.dispense_water(recipe["water"])
    drink.dispense_syrup1(recipe["syrup1"])
    drink.dispense_syrup2(recipe["syrup2"])

# All dispensing has finished; each used valve is already closed.
with prepare_conveyor(SETTINGS, rgb=machine.rgb) as motor:
    motor.move(steps=270, duration=7, direction="cw")
stir(SETTINGS, seconds=SETTINGS.stir_seconds,
     angle=SETTINGS.servo_stir_angle, rgb=machine.rgb)
with prepare_conveyor(SETTINGS, rgb=machine.rgb) as motor:
    motor.move(steps=270, duration=7, direction="ccw")
```

The sequence is: set up RGB → start website → detect customer → wait for Begin
Order → receive the selected drink → check leveling → wait for the physical RGB button → dispense
water and selected syrup → conveyor outward → DC stir → conveyor return → show completion → repeat.

`main_backend.py` handles calculations, website threading, customer detection,
progress, hardware setup, and cleanup. Dispense/stir helpers apply the configured
RGB color when a step runs and skip unused syrup automatically. Calibration
uses the same operations without claiming the RGB. Each nonzero valve step sets
up its valve, runs it, and closes it before the next step. Unused syrups are never
set up. The DC motor is set up only for stirring. The stepper is used separately to move
the cup after dispensing and before stirring, then returns it after stirring. Each motor is closed after its step. Zero-duration steps do not claim hardware. The ultrasonic sensor is
open only during customer detection; RGB remains available throughout the flow.
Partially initialized hardware is also cleaned up after Stop, Ctrl+C, or a fault.
Failures stop the machine and preserve the original error if cleanup also fails.
The demo calls this same main loop with simulated hardware endpoints.

There are exactly **three valves: water, syrup1, syrup2**. There is no separate
sugar valve. Every drink includes the selected cup's water duration. The `sugar`
order field controls the chosen syrup's percentage of its 100% opening time.
Cup size never multiplies syrup quantity. Water orders ignore sweetness.

Default calibration in `main.py`:

| Setting | Opening time |
| --- | --- |
| Small / medium / large water | 4 / 6 / 8 seconds |
| Syrup 1 / syrup 2 at 100% | 1 / 1 second |

For example, medium + syrup1 + 50% opens water for 6 seconds, then syrup1 for
0.5 seconds. Large + syrup1 + 50% opens water for 8 seconds, then syrup1 for the
same 0.5 seconds. At 0%, the syrup stays closed. These are starting times to
calibrate, not measured volumes. Flow depends on pressure and the actual valves.

## RGB indication and physical start confirmation

The RGB button uses expander channels R=1, G=2, B=3, switch=4. After the final
on-screen **Prepare Order** action, the machine waits for a fresh physical RGB
button press before opening any valve. The progress screen prompts the customer
to press the flashing RGB button. Holding it before this prompt does not start
a drink: release it, then press again. Confirmation uses 5 ms polling and a
20 ms stable press, adjustable in `main.py`.

| Phase | Default light |
| --- | --- |
| Website start, idle/customer recognition, intro | Red ↔ off, change every 1 second |
| Selecting drink options | Blue |
| Final Prepare Order selected; waiting for physical button | Red ↔ off, change every 0.5 seconds |
| Physical button accepted | Green; preparation starts |
| Water | Green |
| Syrup 1 / syrup 2 | Red / blue |
| Stirring | Blue |
| Completed drink | Green |

Flashing alternates red with off. Only individual
red, green, and blue channels are used. The RGB remains initialized across drinks;
shutdown/Ctrl+C turns it off. The same main thread handles the light and other
expander operations, so a background flashing thread cannot compete for I2C
access. RGB setup/read/write errors stop the machine and trigger cleanup.

Edit `startup_flash_seconds`, `prepare_flash_seconds`, RGB pin settings, and the
`*_color` fields in `SETTINGS` to adjust feedback. Keep the switch's external
10 kΩ pull-up from channel 4 to 3.3 V. Demo runs the same flow and simulates the
physical confirmation press without operating real hardware. The standalone
RGB component test keeps its existing immediate held/released color behavior.

## Live leveling before preparation

After the customer submits the drink options, `machine.wait_for_level(SETTINGS)`
opens the SPI accelerometer and shows a dedicated JScratch leveling screen.
It displays **Teamaker is Leveled** or **Teamaker is not leveled** above live
X/Y/Z values in g. The RGB is green for an in-range sample and red otherwise.

Editable settings in `main.py`:

```python
accelerometer_cs=23,
level_target=(0.0, 0.0, 1.0),
level_tolerance=0.15,
level_seconds=3.0,
level_interval=0.1,
```

X/Y must be between −0.15 and +0.15 g; Z must be between +0.85 and +1.15 g.
The +1 g target includes gravity with the board's Z axis pointing up. The
leveling screen runs for at least three seconds so the customer can see the
check. After that, the **first current reading** within tolerance confirms the
level. It does not require three consecutive seconds of level readings. If the
reading is out of range after three seconds, checking continues until a valid
reading arrives. Then SPI is closed, the physical RGB button starts flashing,
and the normal button confirmation step begins. No valves or motors are set up
until confirmation. Setup/read/cleanup errors stop the order instead of bypassing
the check. Demo simulates the same check without connecting to SPI hardware.

**Comp Test → Accelerometer** calls `components.LIS3DH_SPI.main(cs=...)` directly
and runs until Stop. X/Y/Z appear live in three cards on the settings page,
using the component's existing printed readings. Details retains the full log.
Stop sends SIGINT, so the component's own cleanup closes CS and SPI. There is no
second hardware-reading loop in Comp Test. `components/` is unchanged.

## Changing individual actions in main.py

The `drink` object keeps the settings and RGB feedback, so each action needs only
its amount. Calls run in order and can be moved or repeated:

| Call | Adjustable amount |
| --- | --- |
| `drink.move_cup_right(200)` | 200 full steps CW; omit the count for 1 |
| `drink.move_cup_left(200)` | 200 full steps CCW; omit the count for 1 |
| `drink.dispense_water(4)` | Open water for 4 seconds |
| `drink.dispense_syrup1(.5)` | Open syrup 1 for 0.5 seconds |
| `drink.dispense_syrup2(.5)` | Open syrup 2 for 0.5 seconds |
| `drink.stir(3, angle=45)` | Lift, stir for 3 seconds, return lift to rest |
| `drink.move_servo(30, seconds=2)` | Lift to 30°, hold 2 seconds, return to rest |
| `drink.run_dc_motor(2, duty=50)` | Run DC only for 2 seconds at 50% duty |
| `machine.rgb.show("green")` | Steady red, green, or blue |
| `machine.rgb.flash(.5)` | Red/off blink interval; session waits update the blink |

Omit a valve duration to use its recipe amount. Omit stir arguments to use
`SETTINGS`. Keep `recipe[...]` in the normal order sequence to honor the website's
cup size and sweetness. Literal durations are useful for custom sequences and
calibration. Zero valve/DC durations and zero conveyor steps skip hardware setup.
`stir()` holds the servo while DC runs; separate `move_servo()` calls return to
rest before the next action. Customer detection, leveling, and button waits remain
explicit `machine.wait_for_...` calls; their thresholds and timing come from `SETTINGS`.

Right maps to CW and left to CCW; actual belt direction depends on motor wiring.
The calibrated step delay is `conveyor_seconds / conveyor_steps`; a shorter move
uses fewer steps at the same rate. Main now returns by the same step count after
stirring. The DRV8825 handles the coil sequence internally; software sends STEP
pulses and DIR levels. ENABLE goes HIGH and SLEEP LOW after every move. Equal reverse counts give a nominal
return, not a measured home position: belt slip, missed steps, or movement while
unpowered require a home sensor for guaranteed positioning.

**Comp Test → Stepper / conveyor** already offers CW/CCW, step count, and timing.
The terminal round-trip test is `python3 tests/conveyor_test.py`. Edit `STEPS`,
`SECONDS`, `DIRECTION`, and `RETURN_STEPS` there; set `RETURN_STEPS = 0` for a
one-way test. `conveyor_direction` in `SETTINGS` selects the tester direction.
Main explicitly shows `direction="cw"` outward and `direction="ccw"` on return,
matching the standalone test’s current first direction. Change those literals
in the main sequence to change its directions. Main calls the
real `motor.move(steps, step_delay, direction)` method directly. The existing
`drink.move_cup_right/left` shortcuts remain available for custom sequences. Setup and cleanup
remain automatic for all actions, including Stop/Ctrl+C and failures.

## MG996R stirrer lift and valve naming

The old `components/servo_motor.py` solenoid module is now `components/valve.py`.
All application, tester, demo, and test imports use the new valve path.
`components/servo.py` is a separate positional MG996R driver, not valve control.
`components/pins.py` is unchanged.

Connect the servo's orange signal wire to **GPIO13 (physical pin 33)**. Power
its red wire from a suitable external **5–6 V supply**, and connect its brown
wire and supply ground to Pi ground. GPIO13 supplies only the control signal.
The manufacturer specifies 4.8–6.6 V operation and 1.4 A stall current; size the
supply for the mechanism's load. See [TowerPro's specifications](https://towerpro.com.tw/product/mg996r/).
Expander channel 13 is now unused; it is separate from native GPIO13. Servo control
requires a native Pi GPIO; the AW9523 digital outputs do not provide servo PWM.

Editable settings in `main.py`:

```python
servo_pin=13,
servo_rest_angle=0.0,
servo_stir_angle=-100.0,
servo_settle_seconds=0.5,
stir_seconds=3.0,
```

`drink.stir()` sets up the servo at rest, moves it to the working angle, and
allows it to settle before starting the DC motor. PWM remains active throughout
DC stirring. The DC motor is stopped and closed first; then the servo returns
to rest, settles, stops PWM, and releases GPIO. This cleanup is attempted on
Stop/Ctrl+C, partial setup failures, and DC errors as well. A zero stirring
duration skips both the servo and DC motor. No servo is created during valve
or conveyor operations. Adjust the working angle's sign for the mounted linkage.

The servo runs at 50 Hz, with logical zero at the lab's measured 7.5% duty.
The working command is now **−100°** in both `main.py` and `components/servo.py`;
rest remains 0°. Allowed commands are **−140° to +140°**. This is a software
command range, not verified mechanical travel. Measured lab calibration from
−83° to +75° is preserved; outside it, the nearest end segment is extrapolated.
PWM is bounded to 0.5–2.5 ms (2.5–12.5% duty), so commands near the extremes
saturate and do not necessarily move farther. These pulse bounds are not measured
safe limits for this particular unit. Verify clearance with the linkage detached
before using extended travel, and stop if the servo buzzes, stalls, or hits a stop. Zero degrees commands
a real position; zero PWM duty merely removes control pulses.

**Comp Test → MG996R servo** lets you select native GPIO, working angle, resting
angle, and hold duration. Use **±** on the keypad for negative angles. Run moves,
holds, returns to rest, and releases PWM; Stop also attempts the return. The
worker calls the component's own `main()`. **Website Test → MG996R servo** runs
just the servo with the normal website display and RGB disabled. Its Making
mode also exercises servo + DC stirring. Terminal commands:

```sh
python3 -m components.servo
python3 tests/servo_test.py
```

From other Python code, use `Servo.setup_pins()`, `move_to(angle)`, `set_angle(angle)`
(keeps holding), `run(angle, duration)` (returns afterward), `rest()`, and `close()`.
Always call `close()` in `finally`. The lab report is calibration evidence, not
an instruction to reuse its old GPIO17 wiring; this project uses your GPIO13.

## Conveyor movement and timing

The conveyor uses a **DRV8825 STEP/DIR driver**. Main moves CW after dispensing,
stirs, then returns CCW by the same count. The helper
only prepares hardware and feedback; the yielded object is the component
`StepperMotor`, and main directly calls its own `move()` method:

```python
with prepare_conveyor(SETTINGS, rgb=machine.rgb) as motor:
    motor.move(steps=270, duration=7, direction="cw")
stir(SETTINGS, seconds=SETTINGS.stir_seconds,
     angle=SETTINGS.servo_stir_angle, rgb=machine.rgb)
with prepare_conveyor(SETTINGS, rgb=machine.rgb) as motor:
    motor.move(steps=270, duration=7, direction="ccw")
```

The main conveyor/stirring block is outside `prepare_drink`: every dispense call
finishes and its valve closes before the first move. Its explicit 270-step,
7-second-per-leg commands are independent of drink, cup size, sweetness, and
tester calibration settings. `stir()` runs the servo/DC hardware independently
of the recipe. Dispensing failures stop the sequence before any conveyor move.
`duration=7` requests a 7-second pulse-delay budget; wake-up and I2C overhead add
to actual elapsed time while all 270 steps are retained.

The full-step sequence was checked against the linked
[Last Minute Engineers tutorial](https://lastminuteengineers.com/drv8825-stepper-motor-driver-arduino-tutorial/)
and the TI timing specifications. Keep the Pi control voltage at 3.3 V rather
than copying the tutorial's Arduino 5 V wiring. The tutorial's per-level delay
is half of this driver's `step_delay`: `step_delay=.004` means 2 ms HIGH plus
2 ms LOW. An explicit `duration` overrides that period with `duration / steps`.
Current main calibration is 270 full steps with a 7-second delay budget per leg,
CW outward and CCW return. Standalone defaults are 270 full steps, 7 seconds,
CW first; its selected direction is now honored before reversing for the return.
Edit `DEFAULT_STEPS`, `DEFAULT_DURATION`, and `DEFAULT_DIRECTION` near the top of
`components/stepper_motor.py`, then run `python3 components/stepper_motor.py`.
The standalone test reads as validate timing → setup → move in selected direction
→ pause 2 seconds → move in opposite direction → automatic cleanup. Its
`with StepperMotor()` block closes partial setup or completed movement, including
Ctrl+C and failures, while preserving an earlier operation error. The same
`main(...)` arguments still work from Comp Test. `StepperMotor.move()` also
defaults to `DEFAULT_STEPS` full steps. Movement is a finite round trip,
not the tutorial's endlessly repeating loop.

The component, Comp Test, Website Test, and terminal round-trip test all use the
same pulse driver. Before **every** movement (including the second order), it:

1. Sets ENABLE HIGH and STEP LOW, then writes the requested DIR level.
2. Raises SLEEP and waits 2 ms.
3. Reasserts DIR, waits 2 µs, and checks its input readback.
4. Sets ENABLE LOW, waits 2 µs, and checks DIR again before the first STEP pulse.

CW requires DIR HIGH; CCW requires DIR LOW. A mismatch raises a clear
`DIR verification failed` error before startup sends any pulses. During movement,
DIR is checked before every STEP rising edge and once after the final pulse. A
change aborts the move, reports how many steps were sent, and attempts
disable/sleep cleanup; it does not reverse or automatically retry the move. Readback failures also stop the move. These checks read
the native GPIO or expander pin input level; they do not measure the voltage at
the far end of a disconnected DIR wire or the motor's actual rotation. The requested direction stays fixed
throughout the pulse train. Each additional read uses I2C on the expander, so
actual movement takes longer than the nominal duration and timing can vary.
Overlapping `move()` calls on the same motor instance are rejected before they
can change outputs. This lock cannot prevent another process or external wiring
from changing a signal; run only one hardware app at a time.

STEP high/low intervals remain at least 2 µs (DRV8825 requires 1.9 µs); periods
below 4 µs are rejected. Cleanup attempts every output after Stop/Ctrl+C, I/O
errors, or partial setup failure. `components/pins.py` is unchanged.

### DRV8825 wiring (AW9523 at 0x58, powered at 3.3 V)

| DRV8825 connection | Connect to |
| --- | --- |
| STEP | `expander(10)` |
| DIR | `expander(0)` |
| EN / ENABLE / nENBL | `expander(8)`; LOW runs, HIGH disables |
| SLP / SLEEP / nSLEEP | `expander(9)`; HIGH awake, LOW asleep |
| RST / RESET / nRESET | Pi 3.3 V; keep HIGH, not floating |
| M0/M1/M2 or MODE0/1/2 | GND for full-step mode |
| GND (logic and motor) | Common Pi/expander/motor-supply ground |
| VMOT | External motor-supply positive, within carrier ratings (8.2–45 V for Pololu) |
| A1/A2 (or 1A/1B) | The two wires of one motor winding |
| B1/B2 (or 2A/2B) | The two wires of the other motor winding |
| FAULT | Leave unconnected for this code |

Expander channel 13 is free. These are expander channel numbers, not physical Pi
header positions. Connect by the labels on your carrier, not assumed board
orientation. The motor windings connect only to driver outputs. Set the driver's
current limit to the motor rating using the instructions for your carrier;
sense-resistor values vary between boards, so VREF calibration is board-specific.
Place at least a 47 µF electrolytic capacitor across VMOT/GND near a Pololu-style
carrier, rated for the supply voltage with margin. Turn off motor power before
connecting or disconnecting windings. Do not connect VMOT to Pi 3.3 V/5 V.
The DRV8825 accepts 3.3 V logic and needs no external logic VDD connection; FAULT
is an output, not an A4988-style VDD input. See [Pololu's DRV8825 wiring/current
limit guide](https://www.pololu.com/product/2133/) and the
[TI DRV8825 datasheet](https://www.ti.com/lit/ds/symlink/drv8825.pdf).

The explicit settings in `main.py` are `stepper_step`, `stepper_dir`,
`stepper_enable`, and `stepper_sleep`. `stepper_pins` was removed. Travel/speed:


```python
conveyor_steps=200,
conveyor_seconds=3.0,
conveyor_direction="cw",  # cw or ccw
```

**Movement unit: one full step = one STEP rising-edge pulse.** Keep M0/M1/M2
LOW. Counts are whole numbers; fractional steps are rejected instead of rounded.
The smallest command is one full step in either direction:

```python
drink.move_cup_right()     # Exactly 1 full step CW.
drink.move_cup_left()      # Exactly 1 full step CCW.
drink.move_cup_right(20)   # Exactly 20 full steps CW.
drink.move_cup_left(20)    # Exactly 20 full steps CCW.
```

A 1.8° motor moves nominally 1.8° per full step and takes 200 full steps per
revolution; use your motor's actual step angle. Cup travel per full step depends
on gearing and pulley size and must be measured. This is a command count, not
position feedback. Cleanup releases the motor between calls, so external load,
backlash, or belt slip can move it; equal forward/reverse counts cannot guarantee
an exact physical return. No microstep mode or automatic homing is enabled.

Full steps set the amount of travel. Seconds divided by full steps sets the requested
pulse period; I2C/driver overhead and wake-up add to actual elapsed time. Keep the step
count fixed when finding a suitable speed; increase/decrease steps to change
travel distance. The physical travel per step depends on the motor, gearing,
and belt/pulley dimensions. With MODE0/1/2 LOW, a 1.8° motor uses 200 pulses per
revolution. Changing microstep straps changes travel per pulse and requires
recalibrating counts. No position sensor or automatic homing is implied.

Use **Comp Test → Stepper / conveyor** to edit full steps (1–100000), test
seconds (0.1–99), direction, and GPIO/expander assignments. It runs the real
`components.stepper_motor.main(...)`. **Details** reports actual elapsed time,
including overhead; **Stop** interrupts movement and releases the motor. Copy
the chosen settings into `main.py`. **Website Test → Conveyor stepper** uses
those settings to test the conveyor alone with the website display, RGB off.

For a terminal test, edit the settings in `tests/conveyor_test.py` and run:

```sh
python3 tests/conveyor_test.py
```

## Manual valve calibration

Open **All Apps → Comp Test → Valve calibration**. Select the three driver pins,
then choose the target, drink flavor, cup size, and sweetness. Tap the opening
times to edit them. Water time is the duration for the selected cup, used directly;
syrup times represent 100% sweetness. Changing cup size loads its time from
`main.py`. Complete drink runs water followed by the selected syrup. Water only,
Syrup 1 only, and Syrup 2 only allow isolated valve measurements. Motors stay off.

Valve opening times accept decimals and values longer than 99 seconds (for
example, 120 or 300.5). There is no fixed application maximum; negative and
nonfinite values are rejected. Main settings and terminal valve tests already
use the same nonnegative-duration model. Valve outputs still return LOW when
the requested wait completes, on Stop/Ctrl+C, or after a handled failure.

Run starts one test; Stop interrupts it and attempts cleanup. All three valves
stay LOW while the settings menu is open and after the test. Timing edits stay
in the test session; copy the calibrated values into `main.py` when satisfied.

For terminal testing, edit the clearly labeled settings at the top of
`tests/valve_test.py`, then run `python3 tests/valve_test.py`. It uses the same recipe and
valve methods as the main program. Ctrl+C closes the valves.

## Updated connections

These follow the supplied wiring photo, with new ultrasonic and SPI pins.
Use BCM numbers in code; physical header positions are listed separately.

| Signal | BCM GPIO / expander | Physical Pi pin |
| --- | --- | --- |
| AW9523 SDA / SCL | GPIO2 / GPIO3 | 3 / 5 |
| RGB R/G/B/button | expander 1/2/3/4 | — |
| Water / syrup1 / syrup2 | expander 5/6/7 | — |
| DRV8825 STEP / DIR / ENABLE | expander 10 / 0 / 8 | — |
| DRV8825 SLEEP | expander 9 | — |
| DRV8825 RESET | 3.3 V | 1 or 17 |
| DC driver PWM | GPIO4 | 7 |
| HC-SR04 trigger / echo | GPIO5 / GPIO6 | 29 / 31 |
| LIS3DH SCK / SCL | GPIO21 | 40 |
| LIS3DH SDI / SDA / MOSI | GPIO20 | 38 |
| LIS3DH SDO / MISO | GPIO19 | 35 |
| LIS3DH CS | GPIO23 | 16 |

AW9523 remains at **0x58**, powered at 3.3 V with shared ground. Only valve
channels 5–7 are used; the photo's fourth valve on channel 8 is omitted. Motors
and valves require their external drivers and supplies. HC-SR04 uses 5 V VCC;
level-shift/divide its echo to 3.3 V before GPIO27. Direct RGB common anode goes
to 3.3 V, and the switch needs its external 10 kΩ pull-up. Stepper signals over
the expander work digitally but I2C traffic adds time to each step; motor timing
is approximate. Standalone component defaults and Comp Test use this layout.

## LIS3DH hardware SPI1 setup

`components/LIS3DH_SPI.py` is the accelerometer implementation. Comp Test uses
its actual `main(cs=23)` loop. The old `components/LIS3DH.py` entry point forwards
to this implementation too. The drink loop uses this same driver during its leveling check.
Other code can import `LIS3DH` from `components.LIS3DH_SPI`.

1. Power off and move the sensor's SDA/SCL connections away from I2C GPIO2/3.
   Wire the four SPI signals in the table. VIN → 3.3 V and GND → shared ground.
   SDO is now MISO, not an address-select strap. CS goes to GPIO23, not 3.3 V.
   Leave interrupt pins unconnected unless you implement an interrupt feature.
2. In the Pi's existing `/boot/firmware/config.txt`, add `dtoverlay=spi1-1cs`
   once. Keep the touchscreen's SPI0 configuration. Reboot.
3. Check `ls -l /dev/spidev1.0`. The default SPI1 overlay also reserves GPIO18
   for kernel CE0; leave it unconnected to the LIS3DH. This driver uses GPIO23
   as the sensor's manual chip select. GPIO19/20/21 are fixed SPI1 signals;
   they cannot be replaced with arbitrary GPIOs for hardware SPI.
4. In the Pi-created virtual environment, run
   `python3 -m pip install -r requirements-pi.txt`.
5. Run `python3 -m components.LIS3DH_SPI`, or choose Accelerometer in Comp Test.
   X/Y/Z print in g until Ctrl+C/Stop. A stationary sensor normally measures
   about 1 g in magnitude. SPI uses no I2C address or address scan.

The driver uses Blinka `busio.SPI` on SPI1, Adafruit's `LIS3DH_SPI` driver at
100 kHz, ±2 g range, and 100 Hz sampling. Setup verifies the chip identity through
the Adafruit driver. Both CS and the bus are released after partial setup failures.
No software SPI fallback is used. See [Adafruit's driver](https://github.com/adafruit/Adafruit_CircuitPython_LIS3DH),
[Blinka's Pi 5 SPI mapping](https://github.com/adafruit/Adafruit_Blinka/blob/main/src/adafruit_blinka/microcontroller/bcm2712/pin.py),
and [Raspberry Pi overlay options](https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README).

## Common questions

**Why does the screen stay idle?**

On the Pi, check whether the sensor is returning valid readings. After the first drink, a reading greater than 0.65 meters is required before another approach can trigger the intro. In `tests/demo.py`, arrival is simulated after the idle pause.

**Why does pressing Begin Order matter?**

It signals the main loop that the customer is ready. The code waits for this signal before allowing selection and submission.

**Why does a valve not open?**

First check its duration. The unselected syrup and 0% sugar are intentionally skipped. Check which script you launched: `tests/demo.py` never operates hardware. Hardware mode still requires the correct expander address, channels, drivers, and connections.

**Why does the progress bar move without hardware on my Mac?**

`tests/demo.py` runs main.py and its component drivers on either Mac or Pi using simulated GPIO/I2C. The screen updates follow the same order sequence without activating physical components.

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

Keep `tools/pi_launcher.py` in the repository and copy `shortcuts/Run Tea Maker.desktop` to the Pi desktop. This shortcut starts `main.py` without a terminal window. Hardware shortcuts first prefer a working Python environment containing rpi-lgpio, lgpio, Blinka, busio, the AW9523 and LIS3DH libraries, digitalio, and smbus2; if none contains the full set, they prefer an expander-capable environment and then a GPIO-capable one. Install all packages in `requirements-pi.txt` in that environment to run every component. Menu/demo/website shortcuts do not require hardware imports. The chosen interpreter is recorded in each app log; if GPIO is unavailable, `main.py` raises an error. Use the separate demo shortcut to simulate the machine. Both Wayland and X11 desktop sessions are supported. Chromium and a logged-in graphical desktop are still required.

If the shortcut displays a startup error, the traceback is saved in `~/.cache/bob-omb-tea/main.log`. Browser output is saved separately in `~/.cache/tea-maker-browser.log`. These logs identify errors unrelated to GPIO, such as a port already being used or a missing browser.

A hardware fault after dispensing starts stops that order and shows an error. It does not replay the partially dispensed order as a successful demo.


The small **×** in the top-right corner is always visible. Press it with a mouse or touch to stop the program immediately. During an order, the program runs its cleanup to switch off valves and motors, then closes its browser window. It also works when running `website.py` alone.


### Test the water valve on expander channel 5

Close the tea-maker app first, then run this from the repository folder on the Pi:

```sh
python3 -m components.valve
```

The standalone test opens expander channel 5 for `DURATION` seconds (currently 5), then returns LOW, cleans up, and exits. Edit `SOLENOID_PIN` and `DURATION` in `components/valve.py`, or use Comp Test to choose a pin and duration. GPIO19/20/21 are reserved for SPI1 in the current wiring.

The normal `main.py` sends its three valve signals to expander channels 5–7; the standalone valve test defaults to channel 5. A DEMO label means the main program is not operating hardware.

Use the GPIO as the control input of the valve driver/relay, with a suitable external valve supply and the grounding required by the driver. Do not power the solenoid coil directly from a Pi GPIO. A conventional three-wire hobby servo requires position pulses and will not be controlled correctly by this solenoid HIGH/LOW driver.


### Open error logs from the Pi desktop

Copy `shortcuts/Open Error Logs.desktop` to the Pi desktop. Right-click it and select **Allow Launching** or **Make Executable** if prompted. Double-click it to open the cached logs in a new Pi-targeted browser viewer without a terminal. It can be used while the tea maker is still running; keep tools/ inside the project.

Open `main.log` for the tea-maker shortcut's errors, `website.log` for the website-only shortcut, or `demo.log` for the demo shortcut. The newest run is at the bottom. If the folder is empty, run one of those shortcuts first. Chromium's separate log is `~/.cache/tea-maker-browser.log`.


### Stop on the first hardware error

`main.py` runs the hardware sequence in order, with the website on a separate thread to keep it responsive. It always stops and raises the first hardware error, attempts cleanup, and closes its browser. No `--strict` setting is needed. Demo flags and automatic fallback have been removed from `main.py`. Successful website requests are omitted from the log; HTTP errors are still logged.

`GPIO busy` during sensor setup means a requested GPIO could not be claimed. With the current settings, the trigger is BCM5 and the echo is BCM6. The error now names the exact BCM GPIO and input/output mode. Close other hardware programs and tests, and run `gpioinfo` on the Pi to inspect claimed lines and their consumers. If a touchscreen or other enabled kernel driver uses the pin, choose a genuinely unused GPIO and change both the wiring and the corresponding setting. Do not forcibly release a pin belonging to another device.


### Separate demo desktop shortcut

Copy `shortcuts/Run Demo.desktop` to the Pi desktop and allow launching if prompted. Keep `tests/demo.py` and `tools/pi_launcher.py` in the repository. The shortcut finds the repository in the same home/Documents locations as the other shortcuts and starts the full simulated order cycle without a terminal. It writes errors to `~/.cache/bob-omb-tea/demo.log`.

Use `shortcuts/Run Tea Maker.desktop` for real hardware, `shortcuts/Run Demo.desktop` for simulation, and `shortcuts/Run Website Only.desktop` for the website by itself. Close one before opening another; they share the same port and launcher lock. The × button stops either full program and the website-only script.


### Component feedback and shared demo logic

The explicit sequence remains in `main.py`; named component setup and operations live in `main_backend.py`. Repeated error handling is in `tools/component_feedback.py`. Each `components.setup(...)` and `components.run(...)` call has its own `try/except` inside that helper, so a failure is identified immediately. For example:

```python
with ComponentFeedback() as components:
    valve = components.setup("Water valve", SolenoidValve, pin=settings.water_pin)
    components.run("Water valve", valve.run, duration=seconds)
# The valve is closed here, including if setup/run raised an error.
```

Routine setup/start/finished/closed messages are omitted. The log retains errors such as `Water valve setup failed: ...` or `Conveyor stepper operation failed: ...`. The sensor has its own named `try/except` in `main_backend.py`. Errors retain their original traceback, stop preparation, and attempt cleanup of every active component in that step. Cleanup errors also prevent reporting an order as complete.

`tests/demo.py` uses Python's standard-library `unittest.mock.patch` only to replace hardware endpoints and sensor readings. It then calls the real `main.main()`. Edit timings and order behavior in `main.py` once; demo runs those changes automatically. The real valve, motor, sensor setup, and cleanup code are exercised. Demo cannot prove wiring, available GPIO ownership, flow rate, or motor movement.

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
3. **BCM** means a native Pi GPIO number (0–27), not a physical header position. Each pin has **Pi GPIO** and **Expander** buttons. Choose **Expander**, then tap its channel number to enter 0–15. The expander address is fixed at **0x58**; no address selection is needed. Ultrasonic signals require native GPIO. LIS3DH uses hardware SPI1 on BCM19/20/21, with CS BCM23; enable the SPI1 overlay as described above.
4. Adjust pins, motor duty/frequency, step count/direction, RGB colors/button, or digital input/output mode. Valve and water/syrup calibration durations accept any finite nonnegative number of seconds, with no fixed maximum; 0 keeps the valve off. Motor, stepper, servo, and digital output timed tests retain their existing duration limits. RGB, distance, acceleration, and digital input loops run until Stop.
5. Press **Run Test**. **Details** shows readings, tracebacks, and cleanup messages. **Stop** interrupts the test and attempts output shutdown; **×** stops an active test and closes the tester.

The solenoid test works for water, syrup 1, or syrup 2: choose that valve's actual signal pin. DC PWM requires a native GPIO; expander DC control accepts only 0% or 100%. The tester rejects duplicate pins and native BCM 2/3 assignments that would conflict with an expander used in the same test. Other processes, enabled peripherals, and touchscreen wiring can still reserve a GPIO.

These are real component tests, with no automatic demo fallback. Use proper motor/valve drivers and external power; GPIO cannot power a coil directly. Existing GPIO/I²C libraries must be installed. Sensor values and electrical faults are shown on screen; a completed software test does not prove mechanical operation.

Tester startup errors: `~/.cache/bob-omb-tea/component_test.log`. Last test output: `~/.cache/bob-omb-tea/component_test-last.log`. Both are in the folder opened by **Open Error Logs**.

To open it manually from the repository root:

```sh
python3 tools/component_test.py
```

The menu is `tools/component-test.html` / `tools/component-test.js`, and the worker/controller is `tools/component_test.py`. The worker passes the selected GPIO/expander assignments and test options to each component module’s own `main()` function. There are no separate hardware loops in the tester. Stop sends SIGINT (the terminal Ctrl+C equivalent) to that worker, and the component’s cleanup path closes its hardware before the settings menu reclaims inactive outputs. Setup failures also run component cleanup.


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

- `main.py` checks duplicate pins and conflicts with I2C BCM2/3 before hardware setup, keeps its readable sequential loop, and stops on real hardware errors. A failed website startup is detected before sensor setup. A nonzero Chromium exit is reported instead of leaving an invisible server waiting for orders.
- DC motor cleanup stops and destroys PWM before releasing its GPIO. This matters because [rpi-lgpio's PWM destructor also calls stop](https://rpi-lgpio.readthedocs.io/en/latest/_modules/RPi/GPIO.html). Partially initialized PWM and repeated close are handled.
- Stepper shutdown attempts every pin even when one write/close fails. Invalid step counts, delays, direction, and duplicate STEP/DIR/ENABLE/SLEEP pins are rejected. Its standalone defaults now match main.py.
- HC-SR04 requires two distinct native BCM GPIO pins. Its standalone trigger default matches main.py (BCM5). ECHO is claimed as an input with a pull-down for an idle LOW state; it is never driven LOW as an output. Setup releases only this sensor's previous claims, clears stale timing state, holds TRIG LOW for 100 ms, and waits up to 120 ms for an old HIGH echo to end. Each reading also establishes a LOW trigger interval before its HIGH pulse. A sensor-held HIGH still reports busy/stuck. The echo must be level shifted; readings under Linux are approximate. The configured 10-second no-valid-echo timeout can also expire if the sensor simply sees no reflector in range, so position/calibrate it for the intended idle environment.
- RGB setup rejects duplicate signals, retains partial setup for cleanup, and handles active-low expander shutdown. Verify the real LED/driver polarity and external button pull-up.
- The legacy low-level I2C driver remains for reference; application entry points now use LIS3DH_SPI.py hardware SPI1.
- AW9523B uses the official `adafruit_aw9523` API through Blinka, one cached board per address, push-pull GPIO outputs, and preloaded LOW output latches. The library exposes digital channels 0–15; it does not provide Pi-style PWM or internal pull resistors. See the [official API](https://docs.circuitpython.org/projects/aw9523/en/latest/api.html).
- Demo still runs main.py and real component drivers using simulated hardware endpoints. Desktop shortcuts and the component tester use the same module layout. `tools/` stays inside the repository; only `shortcuts/` should be moved to the desktop.

### Physical items that code cannot establish

The current main sequence uses HC-SR04, three valves, the DC motor, and the DRV8825 STEP/DIR driver. RGB/button now provides the live order indication and physical start confirmation. LIS3DH supplies the leveling check before physical start confirmation. MCP3008 has no driver in this project. Existing circuit images may show older pin assignments; use the current constants and updated `docs/Pin Connections.txt`.

The conveyor code now requires a DRV8825-compatible STEP/DIR interface; it no longer drives DRV8833 coil inputs. Set motor current limiting and full-step straps as described in the conveyor wiring section. Expander I2C overhead limits speed and timing accuracy; use native GPIO or a hardware pulse generator for faster, more consistent motion.

The IRL640's [datasheet](https://www.vishay.com/docs/91305/irl640.pdf) specifies on-resistance at 4 V and 5 V gate drive, not at 3.3 V. An adequate gate driver or a switching device verified for the available logic level is needed for dependable motor operation. The valve drivers likewise must accept the expander's actual output voltage and provide coil power/flyback protection. No software test proves these electrical conditions.

The display model and its kernel overlay must be Pi-5-compatible and must not reserve the chosen sensor/motor GPIO. A pin reported busy must be diagnosed with `gpioinfo` or the GPIO report; it is not forcibly reassigned by this project.


### GPIO underneath the 26-pin touchscreen connector

The supplied PCB photo shows a blue 3.5inch RPi Display marked 480×320 and XPT2046. It visually matches the LCDWIKI MPI3501-style SPI display, but no unique SKU/revision is visible. Identification from that photo remains an inference. The linked Notion page could not be accessed. For the [LCDWIKI MPI3501 interface](https://lcdwiki.com/3.5inch_RPi_Display), the manufacturer lists physical pins 3, 5, 7, 8, 10, 12, 13, 15, and 16 as not connected to the display. This is not a universal pinout for every 3.5-inch screen.

With the present main.py, physical 3/5 are already the shared I2C bus, and physical 7/13/15 are already used by the stepper or sensor. The remaining candidates are physical **8 (BCM14), 10 (BCM15), 12 (BCM18), and 16 (BCM23)**, provided the actual display matches that interface and no other peripheral/overlay claims them. UART functionality on BCM14/15 must not be active when they are used as ordinary GPIO. Access to physically covered pins requires an appropriate breakout or stacking header.

Do not confuse physical pin 16 (BCM23) with `SENSOR_TRIG_PIN = 16`, which means BCM16 / physical pin 36. The full conditional list is saved in `docs/Pin Connections.txt`.

Native digital I/O tests now explicitly set the inactive output level before cleanup. RGB shutdown passes its configured inactive polarity, including active-low expander channels. These paths have dedicated regression checks in addition to the existing shared-main/demo and component tests.


### All apps on the small Pi screen — no folder scrolling

Open `shortcuts/00 All Apps.desktop` (shown as **00 All Apps**). This opens a fullscreen seven-button menu sized for 480×320: **Tea Maker**, **Demo**, **Comp Test**, **Website Test**, **Website Only**, **Error Logs**, and **GPIO Report**. All seven fit without scrolling. The menu closes before opening your choice. Reopen **00 All Apps** to choose something else. Close a running hardware app before starting another.

Move/copy the entire `shortcuts/` folder to the Pi desktop if desired, but leave `tools/` inside the project. Refresh the desktop shortcuts from this updated folder. The 00 prefix places the menu first when the file manager sorts by name, so you only need to reach that one icon. Allow launching / make executable with the file manager if prompted.

Comp Test now explicitly requests a headerless Chromium app window using its own browser profile, separate from the ordering website. On the Pi it also uses kiosk mode and the same touchscreen targeting as website.py. On Mac it requests a maximized app window. Ordinary website.py/main.py/tests/demo.py browser launch behavior is unchanged.

Comp Test settings and results also have **↑ / ↓** buttons for mouse/touch scrolling without a wheel. The component-choice menu is condensed to fit the small screen. App-menu diagnostics use the same Pi-targeted browser viewer; no terminal window is opened.

The menu uses `tools/app_menu.py` and `tools/app-menu.html` on local port 8018, with its own browser profile and launcher lock. Machine/tester apps retain their shared lock on port 8000. GPIO Report writes `~/.cache/bob-omb-tea/gpio_report.log` and opens the Pi-targeted browser log viewer.


### New windows on the Pi touchscreen only

Every app shortcut requests a new browser window. Wayland/labwc placement now requires an enabled panel matching `website.OUTPUT` (normally `SPI-1`) or an SPI/DSI/DPI output. The launcher does not fall back to an HDMI monitor if no panel is detected. `wlr-randr` must be installed and the labwc rule reload must succeed.

Under X11, `xrandr` locates the panel and `wmctrl` moves the newly created matching browser window to its coordinates before applying fullscreen. These tools are required for X11 placement. If the output has a different name, update `OUTPUT` in website.py to the actual touchscreen name. No global monitor layout/primary-display setting is changed.

Error Logs and GPIO Report now open in a dedicated browser viewer on the same Pi panel, rather than the desktop's default file manager/editor. This applies both to **All Apps** and **Open Error Logs.desktop**. The viewer has log selection, refresh, ↑/↓, Latest, and a read-only GPIO report button. It uses port 8019 and a separate browser profile/lock, so it can display errors while a hardware app is active.

### Component duration and Cancel

Comp Test valve durations have **no fixed maximum**: enter a finite value of **0 or more seconds**, including decimals, for a single valve or water/syrup calibration. Zero keeps the valve off. DC motor, servo, stepper, and digital output timed tests retain their existing 0.1–99 second limits. Continuous RGB/sensor/digital input main loops have no duration field and run until Stop. **Stop** interrupts the current test while keeping the tester open. **Cancel** (also available as **Cancel & close** in Details) interrupts a running test, attempts component shutdown, and closes the tester browser. The header × performs the same Cancel action.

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
driver/display). The corner FPS display has been removed from the website;
`?stats=1` no longer enables it.

### Continuous ultrasonic sensor test

Close Tea Maker and other component tests first so only one process owns the
sensor pins. From the project folder, run the wiring configuration you use:

```bash
# Working lab task1.py wiring:
python3 components/HCSR04.py --trig 17 --echo 27

# Current main.py wiring:
python3 components/HCSR04.py --trig 5 --echo 6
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


Direct Adafruit #3350 RGB button test: `python3 -m components.RGB` selects green while released and blue while pressed. Ctrl+C stops the test and switches the LEDs off. Edit `RGB_IDLE_COLOR` and `RGB_PRESSED_COLOR` in `components/RGB.py` to change both the standalone test and shortcut defaults. Defaults are AW9523 0x58 channels R=1, G=2, B=3, switch=4. Connect the common LED anode to 3.3 V and its color cathodes directly to channels 1/2/3. The two switch contacts are separate from the LED: connect one to GND and the other to channel 4, with a 10 kΩ pull-up from channel 4 to 3.3 V. The AW9523 has no internal pulls. See [button pin functions](https://www.adafruit.com/product/3350) and [external pull-up example](https://learn.adafruit.com/adafruit-aw9523-gpio-expander-and-led-driver/python-circuitpython).


After `light = RGBLight(); light.setup_pins()`, call `light.update_button()` regularly in your main loop. The shared defaults are green released and blue pressed; pass `idle_color` and `pressed_color` to choose other colors. It returns `True` while held and immediately selects the idle color on the next update after release. Call it regularly (the standalone test polls every 5 ms); it does not sleep or start a background thread. Repeated calls with an unchanged color do not rewrite the LED outputs, and unwanted color channels switch off before the new ones turn on. You can also call `set_color("red")`, `is_pressed()`, `off()`, and `close()` directly. Always call `close()` in `finally`.


Comp Test reads its initial pin assignments from the component modules at page load, using `/api/test/defaults.js`. There is no separate JavaScript pin map to keep in sync. Its RGB test calls `components.RGB.main()` with the selected pins, polarity, and colors, using the same `RGBLight.update_button()` method and 5 ms polling as the standalone script; choose released and pressed colors in the menu, or disable button color changes to test a fixed color. All desktop shortcuts and the All Apps menu dispatch through `tools/pi_launcher.py`, and each component uses the shared `components/pins.py` interface with expander address fixed at 0x58. RGB uses channels 1–4 and the three valves use 5–7, so those assignments do not overlap.


Comp Test entry points: valve → `components.valve.main(pin, duration)`; DC → `components.DC_motor.main(pin, freq, dc, duration)`; stepper → `components.stepper_motor.main(step_pin, dir_pin, enable_pin, sleep_pin, steps, direction, duration)`; distance → `components.HCSR04.main(trig, echo)`; RGB → `components.RGB.main(red, green, blue, button, active_high, idle_color, pressed_color)`; accelerometer → `components.LIS3DH_SPI.main(cs)`; digital I/O → `components.pins.main(pin, mode, duration)`. These entry points remain callable with no arguments from the terminal. A stepper duration sets the requested STEP pulse period; it does not hold STEP constantly HIGH.


## Touchscreen diagnostics

On the Pi, run this read-only check from the project folder:

```bash
sudo python3 tests/touchscreen_test.py --seconds 15 | tee touchscreen-diagnostic.txt
```

Press, release, and drag on the screen during the timed window. The script
checks SPI pin modes, ADS7846 enable state, relevant boot settings/kernel logs,
open input processes, interrupt counts, and raw touch events. It finds the
current event number automatically and changes no GPIO, driver, or input-grab
settings. An open desktop process is normal; its presence alone does not prove
an exclusive input grab. Missing diagnostic commands are reported.

To isolate hardware, power off the Pi and external supplies, disconnect other
components, reseat the screen, boot, and repeat the command. Compare the reports.
Physical contacts, supply voltage, and controller/panel damage require checks
on the Pi; locally passing tests cannot establish these conditions.
