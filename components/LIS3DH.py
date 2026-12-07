"""Compatibility entry point: accelerometer tests now use hardware SPI1."""
if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "components"

from .LIS3DH_SPI import LIS3DH, main

if __name__ == "__main__":
    main()
