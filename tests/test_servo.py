"""MG996R calibration, holding, reverse-to-rest, and DC/servo cleanup order."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from components import servo
from components.pins import expander
from tools.demo_hardware import DemoGPIO, DemoPWM
import main
import main_backend as backend


class RecordingGPIO(DemoGPIO):
    def __init__(self):
        super().__init__()
        self.pwms={}
        self.events=[]
    def PWM(self,pin,frequency):
        owner=self
        class PWM(DemoPWM):
            def ChangeDutyCycle(self,duty):
                owner.events.append(('duty',pin,duty))
                super().ChangeDutyCycle(duty)
            def stop(self):
                owner.events.append(('stop',pin))
                super().stop()
        pwm=PWM(pin,frequency)
        self.pwms[pin]=pwm
        return pwm
    def cleanup(self,pin):
        self.events.append(('cleanup',pin))
        super().cleanup(pin)


class ServoTests(unittest.TestCase):
    def test_calibration_uses_lab_zero_and_measured_points(self):
        for angle,duty in servo.CALIBRATION:
            self.assertAlmostEqual(servo.angle_to_duty(angle),duty)
        self.assertAlmostEqual(servo.angle_to_duty(45),10+8*1.3/38)
        for angle in (-141,141,float('nan'),float('inf'),True,'45'):
            with self.subTest(angle=angle),self.assertRaises(ValueError):servo.angle_to_duty(angle)

    def test_extended_command_limits_defaults_and_pwm_bounds(self):
        from tools import component_test
        self.assertEqual((servo.MIN_ANGLE,servo.MAX_ANGLE),(-140,140))
        self.assertEqual(servo.ANGLE,-100)
        self.assertEqual(main.SETTINGS.servo_stir_angle,-100)
        self.assertEqual(main.SETTINGS.servo_rest_angle,0)
        self.assertAlmostEqual(servo.angle_to_duty(-100),3.2-17*(5.35-3.2)/53)
        self.assertEqual(servo.angle_to_duty(-140),2.5)
        self.assertEqual(servo.angle_to_duty(140),12.5)
        duties = [servo.angle_to_duty(angle) for angle in range(-140,141)]
        self.assertEqual(duties,sorted(duties))
        self.assertTrue(all(2.5<=duty<=12.5 for duty in duties))
        defaults = component_test.component_defaults()['servo']
        self.assertEqual((defaults['angle_min'],defaults['angle_max']),(-140,140))
        self.assertEqual(defaults['angle'],-100)
        for angle in (-140,-100,140):
            self.assertEqual(component_test.validate(dict(defaults,angle=angle))['angle'],angle)
        with self.assertRaises(ValueError):
            component_test.validate(dict(defaults,angle=-141))

    def test_default_minus_100_hold_returns_to_rest_and_releases_gpio(self):
        gpio = RecordingGPIO()
        with patch.object(servo,'pi_gpio',return_value=gpio),patch.object(servo,'sleep'):
            servo.main()
        duties = [event[2] for event in gpio.events if event[:2]==('duty',13)]
        self.assertEqual(duties,[7.5,servo.angle_to_duty(-100),7.5])
        self.assertFalse(gpio.levels)

    def test_hold_duration_keeps_pwm_active_then_returns_to_zero(self):
        gpio=RecordingGPIO()
        def sleep(seconds):
            if seconds==2:
                self.assertAlmostEqual(gpio.pwms[13].duty,servo.angle_to_duty(45))
                self.assertNotIn(('stop',13),gpio.events)
        with patch.object(servo,'pi_gpio',return_value=gpio),patch.object(servo,'sleep',side_effect=sleep):
            servo.main(pin=13,angle=45,duration=2,settle_seconds=.1)
        duties=[e[2] for e in gpio.events if e[:2]==('duty',13)]
        self.assertEqual(duties,[7.5,servo.angle_to_duty(45),7.5])
        self.assertEqual(gpio.events[-2:],[('stop',13),('cleanup',13)])
        self.assertFalse(gpio.levels)

    def test_servo_rejects_expander_before_claiming_gpio(self):
        with patch.object(servo,'pi_gpio') as gpio,self.assertRaisesRegex(ValueError,'native Pi BCM'):
            servo.Servo().setup_pins(pin=expander(13))
        gpio.assert_not_called()

    def test_interrupted_hold_still_returns_to_rest_and_releases_pwm(self):
        gpio=RecordingGPIO()
        def sleep(seconds):
            if seconds==3:raise KeyboardInterrupt
        with patch.object(servo,'pi_gpio',return_value=gpio),patch.object(servo,'sleep',side_effect=sleep):
            servo.main(pin=13,angle=45,duration=3,settle_seconds=.1)
        self.assertEqual([e[2] for e in gpio.events if e[:2]==('duty',13)],
                         [7.5,servo.angle_to_duty(45),7.5])
        self.assertFalse(gpio.levels)

    def test_pwm_creation_failure_releases_claimed_pin(self):
        gpio=Mock(LOW=0,OUT=1);gpio.PWM.side_effect=OSError('PWM unavailable')
        with patch.object(servo,'pi_gpio',return_value=gpio):
            with self.assertRaisesRegex(OSError,'PWM unavailable'):servo.main()
        gpio.cleanup.assert_called_once_with(13)

    def test_return_failure_still_stops_pwm_and_cleans_up(self):
        gpio=Mock(LOW=0,OUT=1)
        with patch.object(servo,'pi_gpio',return_value=gpio),patch.object(servo,'sleep'):
            device=servo.Servo();device.setup_pins();device.set_angle(45)
            gpio.PWM.return_value.ChangeDutyCycle.side_effect=OSError('Servo disconnected')
            with self.assertRaisesRegex(OSError,'Servo disconnected'):device.close()
        gpio.PWM.return_value.stop.assert_called_once()
        gpio.cleanup.assert_called_once_with(13)

    def test_stir_holds_servo_until_dc_has_stopped_even_on_interrupt(self):
        for interrupted in (False,True):
            gpio=RecordingGPIO()
            def stir_sleep(seconds):
                self.assertEqual(seconds,main.SETTINGS.stir_seconds)
                self.assertAlmostEqual(gpio.pwms[13].duty,servo.angle_to_duty(main.SETTINGS.servo_stir_angle))
                self.assertGreater(gpio.pwms[4].duty,0)
                if interrupted:raise KeyboardInterrupt
            with self.subTest(interrupted=interrupted),patch.object(servo,'pi_gpio',return_value=gpio), \
                 patch.object(servo,'sleep'),patch('components.DC_motor.pi_gpio',return_value=gpio), \
                 patch('components.DC_motor.sleep',side_effect=stir_sleep):
                drink=backend.Drink(main.SETTINGS,dict(water=0,syrup1=0,syrup2=0),progress=False)
                if interrupted:
                    with self.assertRaises(KeyboardInterrupt):drink.stir()
                else:drink.stir()
            stop_dc=next(i for i,e in enumerate(gpio.events) if e==('stop',4))
            rest=max(i for i,e in enumerate(gpio.events) if e==('duty',13,7.5))
            self.assertLess(stop_dc,rest)
            self.assertFalse(gpio.levels)

    def test_website_servo_test_runs_only_the_servo(self):
        from tests import website_test
        device=Mock()
        with patch.object(website_test.backend,'Servo',return_value=device), \
             patch.object(website_test.backend,'DCMotor') as dc, \
             patch.object(website_test,'TestSession') as session, \
             patch.object(website_test.backend,'update_progress'):
            website_test.run_stage({'section':'servo'})
        device.run.assert_called_once_with(angle=main.SETTINGS.servo_stir_angle,duration=main.SETTINGS.stir_seconds)
        device.close.assert_called_once()
        dc.assert_not_called()
        session.assert_not_called()
