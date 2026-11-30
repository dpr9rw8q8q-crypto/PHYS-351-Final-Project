# Code written with assistance from OpenAI ChatGPT (Codex).
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pins
from servo_motor import SolenoidValve
from DC_motor import DCMotor


class ShutdownTests(TestCase):
    def test_pwm_is_stopped_and_gpio_low_on_normal_close(self):
        for kind in (SolenoidValve, DCMotor):
            device = kind()
            device.pin = 23
            device.digital = None
            device.pwm = Mock()
            gpio = Mock(LOW=0)
            with patch.object(sys.modules[kind.__module__], 'pi_gpio', return_value=gpio):
                device.close()
            device.pwm.ChangeDutyCycle.assert_called_once_with(0)
            device.pwm.stop.assert_called_once_with()
            gpio.output.assert_called_once_with(23,0)
            gpio.cleanup.assert_called_once_with(23)

    def test_pwm_stop_still_happens_when_zero_duty_fails(self):
        for kind in (SolenoidValve, DCMotor):
            device = kind()
            device.pin = 23
            device.digital = None
            device.pwm = Mock()
            device.pwm.ChangeDutyCycle.side_effect = OSError('PWM fault')
            gpio = Mock(LOW=0)
            with patch.object(sys.modules[kind.__module__], 'pi_gpio', return_value=gpio):
                with self.assertRaises(OSError): device.close()
            device.pwm.stop.assert_called_once_with()
            gpio.output.assert_called_once_with(23,0)
            gpio.cleanup.assert_called_once_with(23)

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
