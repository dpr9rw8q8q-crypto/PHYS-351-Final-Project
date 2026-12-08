"""Manual conveyor calibration; use Comp Test for on-screen timing controls."""
import sys
from pathlib import Path
from dataclasses import replace
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from main import SETTINGS
from main_backend import Drink

# Distance units: one integer full step = one STEP pulse, in either direction.
# M0/M1/M2 stay LOW. Copy successful counts/timing into main.py.
STEPS = SETTINGS.conveyor_steps
SECONDS = SETTINGS.conveyor_seconds
DIRECTION = SETTINGS.conveyor_direction
RETURN_STEPS = STEPS  # Set to 0 to test only the outward movement.


def main(steps=STEPS, seconds=SECONDS, direction=DIRECTION, return_steps=RETURN_STEPS):
    settings = replace(SETTINGS, conveyor_steps=steps, conveyor_seconds=seconds,
                       conveyor_direction=direction)
    started = time.monotonic()
    drink = Drink(settings, dict(water=0, syrup1=0, syrup2=0), progress=False)
    outward = drink.move_cup_right if direction == 'cw' else drink.move_cup_left
    backward = drink.move_cup_left if direction == 'cw' else drink.move_cup_right
    outward(steps)
    backward(return_steps)
    print(f'{steps} full steps {direction}, {return_steps} full steps back: {time.monotonic()-started:.2f} s elapsed, including driver overhead.')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Conveyor test stopped; cleanup attempted.')
