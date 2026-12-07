"""Manual valve calibration. Also called by Comp Test → Valve calibration."""
# Support both python3 tests/valve_test.py and python3 -m tests.valve_test.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dataclasses import replace
from main import SETTINGS
from main_backend import calculate_recipe, prepare_drink

# Edit and run python3 valve_test.py, or select these values in Comp Test.
BEVERAGE = "syrup1"         # water, syrup1, syrup2
CUP_SIZE = "small"          # small, medium, large: water amount only
SWEETNESS = 50              # 0, 25, 50, 75, 100: syrup amount only
TARGET = "drink"           # drink, water, syrup1, syrup2 (individual valve tests)
WATER_SECONDS = SETTINGS.water_seconds[CUP_SIZE]
SYRUP1_SECONDS = SETTINGS.syrup_seconds["syrup1"]  # At 100% sweetness
SYRUP2_SECONDS = SETTINGS.syrup_seconds["syrup2"]


def main(water=SETTINGS.water_pin, syrup1=SETTINGS.syrup1_pin, syrup2=SETTINGS.syrup2_pin,
         water_seconds=None, syrup1_seconds=SYRUP1_SECONDS, syrup2_seconds=SYRUP2_SECONDS,
         beverage=BEVERAGE, size=CUP_SIZE, sweetness=SWEETNESS, target=TARGET):
    """Run one timed test; Stop/Ctrl+C closes all three valves. Motors stay off.

    water_seconds is the opening time for the selected cup size. No multiplier
    is applied. Syrup seconds represent 100%, scaled only by sweetness.
    """
    if target not in ("drink", "water", "syrup1", "syrup2"):
        raise ValueError("Choose drink, water, syrup1, or syrup2 as the test target.")
    water_times = dict(SETTINGS.water_seconds)
    if water_seconds is not None:
        water_times[size] = water_seconds
    settings = replace(SETTINGS, water_pin=water, syrup1_pin=syrup1, syrup2_pin=syrup2,
                       water_seconds=water_times,
                       syrup_seconds={"syrup1": syrup1_seconds, "syrup2": syrup2_seconds})
    order = {"beverage": beverage if target == "drink" else target, "size": size, "sugar": sweetness}
    recipe = calculate_recipe(settings, order)
    if target != "drink":
        recipe = {name: seconds if name == target else 0 for name, seconds in recipe.items()}
    print("Valve test (seconds):", recipe, flush=True)
    with prepare_drink(settings, recipe, stirring=False, progress=False) as drink:
        drink.dispense("water")
        drink.dispense("syrup1")
        drink.dispense("syrup2")
    print("Test complete. All valves closed. Copy calibrated times into main.py.", flush=True)


if __name__ == "__main__":
    try:
        main(water_seconds=WATER_SECONDS)
    except KeyboardInterrupt:
        print("\nValve test stopped; cleanup attempted.")
