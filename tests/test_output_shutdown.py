# Code written with assistance from OpenAI ChatGPT (Codex).
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from components import pins
from components.servo_motor import SolenoidValve
from components.DC_motor import DCMotor


class ShutdownTests(TestCase):
    def test_pwm_is_stopped_and_gpio_low_on_normal_close(self):
        for kind in (DCMotor,):
            device = kind()
            device.pin = 23
            device.digital = None
            pwm = device.pwm = Mock()
            gpio = Mock(LOW=0)
            device.gpio = gpio
            device.claimed = True
            with patch.object(sys.modules[kind.__module__], 'pi_gpio', return_value=gpio):
                device.close()
            pwm.ChangeDutyCycle.assert_called_once_with(0)
            pwm.stop.assert_called_once_with()
            gpio.output.assert_called_once_with(23,0)
            gpio.cleanup.assert_called_once_with(23)

    def test_pwm_stop_still_happens_when_zero_duty_fails(self):
        for kind in (DCMotor,):
            device = kind()
            device.pin = 23
            device.digital = None
            pwm = device.pwm = Mock()
            device.pwm.ChangeDutyCycle.side_effect = OSError('PWM fault')
            gpio = Mock(LOW=0)
            device.gpio = gpio
            device.claimed = True
            with patch.object(sys.modules[kind.__module__], 'pi_gpio', return_value=gpio):
                with self.assertRaises(OSError): device.close()
            pwm.stop.assert_called_once_with()
            gpio.output.assert_called_once_with(23,0)
            gpio.cleanup.assert_called_once_with(23)

    def test_valve_native_gpio_uses_high_low_without_pwm(self):
        gpio = Mock(LOW=0, OUT=1)
        with patch.object(pins, 'pi_gpio', return_value=gpio), patch('components.servo_motor.sleep') as sleep:
            valve = SolenoidValve()
            valve.setup_pins(pin=23)
            valve.run(duration=2)
            valve.close()
        gpio.setup.assert_called_once_with(23, gpio.OUT, initial=0)
        self.assertEqual([call.args for call in gpio.output.call_args_list],
                         [(23, 1), (23, 0), (23, 0), (23, 0)])
        gpio.PWM.assert_not_called()
        gpio.cleanup.assert_called_once_with(23)
        sleep.assert_called_once_with(2)

    def test_valve_supports_bcm21_and_other_header_gpio(self):
        for number in range(28):
            with self.subTest(bcm=number):
                gpio = Mock(LOW=0, OUT=1)
                with patch.object(pins, 'pi_gpio', return_value=gpio), patch('components.servo_motor.sleep'):
                    valve = SolenoidValve()
                    valve.setup_pins(pin=number)
                    valve.run(duration=1)
                    valve.close()
                gpio.setup.assert_called_once_with(number, gpio.OUT, initial=0)
                self.assertEqual([call.args for call in gpio.output.call_args_list],
                                 [(number, 1), (number, 0), (number, 0), (number, 0)])
                gpio.PWM.assert_not_called()

    def test_valve_interrupt_always_sets_low(self):
        valve = SolenoidValve()
        valve.digital = Mock()
        with patch('components.servo_motor.sleep', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                valve.run(duration=5)
        self.assertEqual([call.args for call in valve.digital.write.call_args_list], [(True,), (False,)])

    def test_zero_duration_never_opens_valve(self):
        valve = SolenoidValve()
        valve.digital = Mock()
        with patch('components.servo_motor.sleep') as sleep:
            valve.run(duration=0)
        valve.digital.write.assert_called_once_with(False)
        sleep.assert_not_called()

    def test_backend_busy_error_is_wrapped_without_releasing_someone_elses_pin(self):
        # lgpio.error is not an OSError or RuntimeError.
        class BackendError(Exception): pass
        gpio = Mock()
        gpio.setup.side_effect = BackendError('GPIO busy')
        with patch.object(pins, 'pi_gpio', return_value=gpio):
            with self.assertRaisesRegex(RuntimeError, 'BCM GPIO 17 as output.*GPIO busy') as raised:
                pins.Pin(17, output=True)
        self.assertIsInstance(raised.exception.__cause__, BackendError)
        gpio.cleanup.assert_not_called()

    def test_expander_output_latch_is_low_before_enabling_and_after_close(self):
        events = []
        class DigitalPin:
            @property
            def value(self): return False
            @value.setter
            def value(self, value): events.append(('value',value))
            def switch_to_output(self,value): events.append(('output',value))
            def switch_to_input(self): events.append(('input',))
        board = SimpleNamespace(get_pin=lambda number:DigitalPin())
        with patch.object(pins,'_board',return_value=board):
            output = pins.Pin(pins.expander(0),output=True)
            output.write(True)
            output.close()
        self.assertEqual(events,[('value',False),('output',False),('value',True),('value',False)])


if __name__ == '__main__': main()
