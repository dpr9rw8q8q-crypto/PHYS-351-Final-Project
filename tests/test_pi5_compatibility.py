"""Pi 5 regressions: backend selection, pin conflicts, I2C-only LIS3DH, PWM lifetime."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from components import pins
from components.DC_motor import DCMotor
from components.stepper_motor import StepperMotor


class Pi5Tests(unittest.TestCase):
    def test_pi5_rejects_original_rpi_gpio_before_claiming_pins(self):
        gpio=Mock(spec=['setmode','BCM'])
        parent=types.ModuleType('RPi');parent.GPIO=gpio
        with patch.dict(sys.modules,{'RPi':parent,'RPi.GPIO':gpio}), \
             patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value='Raspberry Pi 5 Model B'):
            with self.assertRaisesRegex(RuntimeError,'requires rpi-lgpio'):pins.pi_gpio()
        gpio.setmode.assert_not_called()

    def test_pi5_accepts_lgpio_compatible_module(self):
        gpio=Mock(spec=['setmode','BCM','lgpio'])
        parent=types.ModuleType('RPi');parent.GPIO=gpio
        with patch.dict(sys.modules,{'RPi':parent,'RPi.GPIO':gpio}), \
             patch.object(Path,'exists',return_value=True), \
             patch.object(Path,'read_text',return_value='Raspberry Pi 5 Model B'):
            self.assertIs(pins.pi_gpio(),gpio)
        gpio.setmode.assert_called_once_with(gpio.BCM)

    def test_preflight_rejects_duplicate_or_i2c_pins(self):
        with self.assertRaisesRegex(ValueError,'Pin conflict'):pins.check_pin_assignments(sensor=16,motor=(4,16))
        with self.assertRaisesRegex(ValueError,'reserved for I2C'):pins.check_pin_assignments(sensor=2,water=pins.expander(0))
        with self.assertRaises(ValueError):pins.check_pin_assignments(water=40)
        pins.check_pin_assignments(sensor=16,motor=(4,22,13,19,26),water=pins.expander(0))

    def test_pwm_destructor_runs_before_gpio_cleanup(self):
        events=[]
        class PWM:
            def start(self,dc):pass
            def ChangeDutyCycle(self,dc):events.append('zero')
            def stop(self):events.append('stop')
            def __del__(self):events.append('destructor')
        gpio=Mock(LOW=0)
        gpio.PWM.side_effect=lambda *args:PWM()
        gpio.cleanup.side_effect=lambda *args:events.append('cleanup')
        with patch('components.DC_motor.pi_gpio',return_value=gpio):
            motor=DCMotor();motor.setup_pins(12);motor.close();motor.close()
        self.assertLess(events.index('destructor'),events.index('cleanup'))
        gpio.cleanup.assert_called_once_with(12)

    def test_failed_pwm_setup_releases_only_claimed_pin(self):
        gpio=Mock(LOW=0)
        gpio.PWM.side_effect=RuntimeError('PWM unavailable')
        with patch('components.DC_motor.pi_gpio',return_value=gpio):
            motor=DCMotor()
            with self.assertRaises(RuntimeError):motor.setup_pins(12)
            motor.close()
        gpio.cleanup.assert_called_once_with(12)
        gpio.setup.side_effect=OSError('GPIO busy')
        gpio.cleanup.reset_mock()
        with patch('components.DC_motor.pi_gpio',return_value=gpio):
            motor=DCMotor()
            with self.assertRaises(OSError):motor.setup_pins(12)
            motor.close()
        gpio.cleanup.assert_not_called()

    def test_stepper_close_attempts_every_pin_when_sleep_write_fails(self):
        stepper=StepperMotor()
        outputs=[Mock() for _ in range(4)]
        stepper.pins=dict(zip(('step','direction','enable','sleep'),outputs))
        stepper.pins['sleep'].write.side_effect=OSError('GPIO fault')
        with self.assertRaises(OSError):stepper.close()
        for name,pin in zip(('step','direction','enable','sleep'),outputs):
            pin.close.assert_called_once_with(value=name=='enable')

    def lis_module(self,bus):
        spec=importlib.util.spec_from_file_location('components.drivers.lis_pi5_test',ROOT/'components/drivers/LIS3DHMOD.py')
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'smbus2':types.SimpleNamespace(SMBus=lambda channel:bus)}):spec.loader.exec_module(module)
        return module

    def test_accelerometer_closes_i2c_bus_when_no_device_found(self):
        bus=Mock();bus.read_byte_data.return_value=0
        module=self.lis_module(bus)
        with self.assertRaisesRegex(Exception,'No LIS3DH'):module.LIS3DH()
        bus.close.assert_called_once()

    def test_accelerometer_positive_and_negative_g_without_gpio_import(self):
        registers={0x0f:0x33,0x28:0x80,0x29:0x3e}
        bus=Mock()
        bus.read_byte_data.side_effect=lambda address,register:registers.get(register,0)
        bus.write_byte_data.side_effect=lambda address,register,value:registers.__setitem__(register,value)
        module=self.lis_module(bus)
        sensor=module.LIS3DH()
        self.assertAlmostEqual(sensor.getX(),1)
        registers[0x29]=0xc1
        self.assertAlmostEqual(sensor.getX(),-1)
        sensor.close();bus.close.assert_called_once()
        self.assertNotIn('GPIO',vars(module))

    def test_failed_accelerometer_interrupt_registration_releases_pin(self):
        bus=Mock();module=self.lis_module(bus)
        sensor=object.__new__(module.LIS3DH)
        sensor.bus=bus
        gpio=Mock();gpio.add_event_detect.side_effect=RuntimeError('Callback unavailable')
        with patch('components.pins.pi_gpio',return_value=gpio):
            with self.assertRaises(RuntimeError):sensor.setInterrupt(lambda channel:None)
        gpio.cleanup.assert_called_once_with(sensor.INT_IO)
        sensor.close();bus.close.assert_called_once()

    def test_direct_gpio_output_is_switched_low_before_release(self):
        events=[]
        gpio=Mock(OUT=0)
        gpio.output.side_effect=lambda pin,value:events.append(('output',pin,value))
        gpio.cleanup.side_effect=lambda pin:events.append(('cleanup',pin))
        with patch('components.pins.pi_gpio',return_value=gpio):
            output=pins.Pin(21,output=True)
            output.write(True)
            output.close()
        self.assertEqual(events,[('output',21,1),('output',21,0),('cleanup',21)])

    def test_active_low_rgb_expander_remains_high_after_close(self):
        from components.RGB import RGBLight
        from tools.demo_hardware import DemoExpander
        board=DemoExpander()
        with patch('components.pins._board',return_value=board):
            rgb=RGBLight()
            rgb.setup_pins(red=pins.expander(4),green=pins.expander(5),blue=pins.expander(6),
                           active_high=False,button=None)
            rgb.set_color('white')
            self.assertTrue(all(not pin.value for pin in board.pins.values()))
            rgb.close()
        self.assertTrue(all(pin.value for pin in board.pins.values()))
