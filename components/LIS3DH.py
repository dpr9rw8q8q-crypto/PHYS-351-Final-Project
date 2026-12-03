# Allow direct execution as well as package imports (python3 -m ...).
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

import time

# Accelerometer address on I2C.
ADDRESS = 0x18
INTERVAL = 0.5

# Check I2C bus: i2cdetect -y 1

class LIS3DH:
    def __init__(self):
        self.sensor = None

    def setup_pins(self, address=ADDRESS):
        # I2C uses the Pi's SDA and SCL pins.
        from .drivers.LIS3DHMOD import LIS3DH as LIS3DHDriver
        self.sensor = LIS3DHDriver(address=address)
        self.sensor.setDataRate(self.sensor.DATARATE_100HZ)
        time.sleep(0.1)

    def read_acceleration(self):
        """Return X, Y, and Z acceleration in g."""
        return self.sensor.getX(), self.sensor.getY(), self.sensor.getZ()

    def close(self):
        if self.sensor is not None:
            self.sensor.close()
            self.sensor = None


# Test

def main(address=ADDRESS, interval=INTERVAL):
    sensor = LIS3DH()
    try:
        sensor.setup_pins(address=address)
        while True:
            x, y, z = sensor.read_acceleration()
            print(f"X: {x:+.3f} g | Y: {y:+.3f} g | Z: {z:+.3f} g")
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        sensor.close()


if __name__ == "__main__":
    main()
