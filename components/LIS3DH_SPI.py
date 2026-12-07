"""LIS3DH on hardware SPI1; BCM21 clock, BCM20 MOSI, BCM19 MISO."""
if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

from math import isfinite
import time

CLOCK_PIN = 21
MOSI_PIN = 20
MISO_PIN = 19
CS_PIN = 23
BAUDRATE = 100_000
INTERVAL = 0.5


def validate_cs(cs):
    if type(cs) is not int or not 0 <= cs <= 27 or cs in (2, 3, 18, 19, 20, 21):
        raise ValueError("CS requires a free native BCM pin (default 23), outside I2C/SPI1 pins 2/3/18/19/20/21.")


class LIS3DH:
    def __init__(self):
        self.sensor = self.spi = self.cs = None

    def setup_pins(self, cs=CS_PIN):
        validate_cs(cs)
        # Lazy imports let the menus load without claiming hardware.
        import board
        import busio
        import digitalio
        import adafruit_lis3dh
        try:
            self.spi = busio.SPI(getattr(board, f"D{CLOCK_PIN}"),
                                 MOSI=getattr(board, f"D{MOSI_PIN}"),
                                 MISO=getattr(board, f"D{MISO_PIN}"))
            self.cs = digitalio.DigitalInOut(getattr(board, f"D{cs}"))
            self.cs.switch_to_output(value=True)
            self.sensor = adafruit_lis3dh.LIS3DH_SPI(self.spi, self.cs, baudrate=BAUDRATE)
            self.sensor.range = adafruit_lis3dh.RANGE_2_G
            self.sensor.data_rate = adafruit_lis3dh.DATARATE_100_HZ
            time.sleep(0.1)
        except BaseException:
            try:
                self.close()
            except Exception as error:
                print(f"Accelerometer cleanup failed: {error}", flush=True)
            raise

    def read_acceleration(self):
        """Return X/Y/Z in g, matching the project's original sensor interface."""
        if self.sensor is None:
            raise RuntimeError("Call setup_pins before reading acceleration.")
        return tuple(value / 9.806 for value in self.sensor.acceleration)

    def close(self):
        self.sensor = None
        error = None
        if self.cs is not None:
            try:
                self.cs.value = True
            except Exception as problem:
                error = problem
            try:
                self.cs.deinit()
            except Exception as problem:
                error = error or problem
            self.cs = None
        if self.spi is not None:
            try:
                self.spi.deinit()
            except Exception as problem:
                error = error or problem
            self.spi = None
        if error is not None:
            raise error




# Test

def main(cs=CS_PIN, interval=INTERVAL):
    if not isfinite(interval) or interval <= 0:
        raise ValueError("Reading interval must be positive and finite.")
    sensor = LIS3DH()
    try:
        sensor.setup_pins(cs=cs)
        while True:
            x, y, z = sensor.read_acceleration()
            print(f"X: {x:+.3f} g | Y: {y:+.3f} g | Z: {z:+.3f} g", flush=True)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        sensor.close()


if __name__ == "__main__":
    main()
