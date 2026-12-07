"""Hardware SPI routing, g conversion, and partial setup/shutdown failures."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from components import LIS3DH_SPI as module
from tools import component_test


class SPITests(unittest.TestCase):
    def dependencies(self):
        board = SimpleNamespace(D21=21, D20=20, D19=19, D23=23)
        spi, cs = Mock(), Mock()
        driver = Mock(acceleration=(9.806, -19.612, 0))
        library = SimpleNamespace(LIS3DH_SPI=Mock(return_value=driver), RANGE_2_G=0, DATARATE_100_HZ=5)
        busio = SimpleNamespace(SPI=Mock(return_value=spi))
        modules = {'board':board, 'busio':busio, 'digitalio':SimpleNamespace(DigitalInOut=Mock(return_value=cs)),
                   'adafruit_lis3dh':library}
        return modules, spi, cs, library, busio

    def test_spi1_is_hardware_and_units_match_existing_interface(self):
        modules, spi, cs, library, busio = self.dependencies()
        with patch.dict(sys.modules, modules), patch.object(module.time, 'sleep'):
            sensor = module.LIS3DH()
            sensor.setup_pins()
            busio.SPI.assert_called_once_with(21, MOSI=20, MISO=19)
            cs.switch_to_output.assert_called_once_with(value=True)
            library.LIS3DH_SPI.assert_called_once_with(spi, cs, baudrate=100_000)
            self.assertEqual(sensor.read_acceleration(), (1, -2, 0))
            sensor.close()
            sensor.close()
        cs.deinit.assert_called_once()
        spi.deinit.assert_called_once()

    def test_missing_sensor_releases_bus_and_chip_select(self):
        modules, spi, cs, library, _ = self.dependencies()
        library.LIS3DH_SPI.side_effect = RuntimeError('Failed to find LIS3DH!')
        with patch.dict(sys.modules, modules), self.assertRaisesRegex(RuntimeError, 'Failed to find'):
            module.LIS3DH().setup_pins()
        self.assertTrue(cs.value)
        cs.deinit.assert_called_once()
        spi.deinit.assert_called_once()

    def test_bus_cleanup_attempted_even_if_chip_select_cleanup_fails(self):
        modules, spi, cs, _, _ = self.dependencies()
        with patch.dict(sys.modules, modules), patch.object(module.time, 'sleep'):
            sensor = module.LIS3DH()
            sensor.setup_pins()
            cs.deinit.side_effect = OSError('GPIO fault')
            with self.assertRaisesRegex(OSError, 'GPIO fault'):
                sensor.close()
        spi.deinit.assert_called_once()

    def test_menu_does_not_drive_spi_signals_and_rejects_expander_cs(self):
        data = component_test.component_defaults()['acceleration']
        self.assertEqual(component_test.output_assignments(component_test.validate(data)), [])
        self.assertEqual(component_test.COMPONENT_MODULES['acceleration'], 'components.LIS3DH_SPI')
        for pin in (18, 19, 20, 21):
            data['pins']['cs']['number'] = pin
            with self.assertRaises(ValueError):
                component_test.validate(data)
        data['pins']['cs'].update(type='expander', number=15)
        with self.assertRaisesRegex(ValueError, 'native BCM'):
            component_test.validate(data)
