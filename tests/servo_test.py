"""MG996R position test using the main program's adjustable lift settings."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from main import SETTINGS
from components.servo import main as servo_main


def main():
    servo_main(pin=SETTINGS.servo_pin, angle=SETTINGS.servo_stir_angle,
               duration=SETTINGS.stir_seconds, rest_angle=SETTINGS.servo_rest_angle,
               settle_seconds=SETTINGS.servo_settle_seconds)


if __name__ == '__main__':
    main()
