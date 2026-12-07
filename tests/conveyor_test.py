"""Manual conveyor calibration; use Comp Test for on-screen timing controls."""
import sys
from pathlib import Path
from dataclasses import replace
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from main import SETTINGS
from main_backend import move_cup

# Copy successful values into the conveyor settings in main.py.
STEPS = SETTINGS.conveyor_steps
SECONDS = SETTINGS.conveyor_seconds
DIRECTION = SETTINGS.conveyor_direction


def main(steps=STEPS, seconds=SECONDS, direction=DIRECTION):
    settings = replace(SETTINGS, conveyor_steps=steps, conveyor_seconds=seconds,
                       conveyor_direction=direction)
    started = time.monotonic()
    move_cup(settings, progress=False)
    print(f'{steps} steps {direction}: {time.monotonic()-started:.2f} s elapsed, including driver overhead.')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Conveyor test stopped; cleanup attempted.')
