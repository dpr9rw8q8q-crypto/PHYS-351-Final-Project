"""Explicit amounts in the editable sequence still use real cleanup paths."""
import unittest
from unittest.mock import Mock, patch
from dataclasses import replace
import main
import main_backend as backend


class ComponentActionTests(unittest.TestCase):
    def drink(self, **settings):
        return backend.Drink(replace(main.SETTINGS, **settings),
                             dict(water=4,syrup1=0,syrup2=0), progress=False)

    def test_valve_amounts_override_recipe_and_repeated_actions_close_each_time(self):
        valve = Mock()
        with patch.object(backend, 'SolenoidValve', return_value=valve):
            drink = self.drink()
            drink.dispense_water(1.25)
            drink.dispense_syrup1(.5)
            drink.dispense_syrup2(.75)
            drink.dispense_water(.25)
        self.assertEqual([c.kwargs['duration'] for c in valve.run.call_args_list], [1.25,.5,.75,.25])
        self.assertEqual(valve.close.call_count, 4)
        self.assertAlmostEqual(drink.elapsed, 2.75)

    def test_custom_stir_duration_angle_and_stop_before_servo_return(self):
        lift, motor = Mock(), Mock()
        events = []
        motor.close.side_effect = lambda: events.append('motor stopped')
        lift.close.side_effect = lambda: events.append('servo returned')
        with patch.object(backend, 'Servo', return_value=lift), \
             patch.object(backend, 'DCMotor', return_value=motor):
            self.drink(stir_seconds=0).stir(1.2, angle=30)
        lift.move_to.assert_called_once_with(angle=30)
        motor.run.assert_called_once_with(freq=main.SETTINGS.dc_frequency, dc=main.SETTINGS.dc_duty, duration=1.2)
        self.assertEqual(events, ['motor stopped', 'servo returned'])

    def test_standalone_servo_and_dc_amounts_and_interrupt_cleanup(self):
        lift, motor = Mock(), Mock()
        with patch.object(backend, 'Servo', return_value=lift), \
             patch.object(backend, 'DCMotor', return_value=motor):
            drink = self.drink()
            drink.move_servo(30, 2)
            lift.run.assert_called_once_with(angle=30, duration=2)
            lift.close.assert_called_once()
            motor.run.side_effect = KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                drink.run_dc_motor(1.5, duty=25)
        motor.run.assert_called_once_with(freq=main.SETTINGS.dc_frequency, dc=25, duration=1.5)
        motor.close.assert_called_once()

    def test_bad_amounts_fail_before_claiming_hardware(self):
        drink = self.drink()
        with patch.object(backend, 'SolenoidValve') as valve, \
             patch.object(backend, 'Servo') as servo, patch.object(backend, 'DCMotor') as dc:
            for seconds in (-1, True, float('nan'), float('inf')):
                for action in (drink.dispense_water, drink.stir, drink.run_dc_motor):
                    with self.subTest(action=action, seconds=seconds), self.assertRaises(ValueError):
                        action(seconds)
                with self.assertRaises(ValueError):
                    drink.move_servo(30, seconds)
            with self.assertRaises(ValueError): drink.move_servo(141)
            with self.assertRaises(ValueError): drink.run_dc_motor(1, duty=101)
        valve.assert_not_called()
        servo.assert_not_called()
        dc.assert_not_called()
