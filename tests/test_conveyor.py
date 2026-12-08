"""Conveyor travel settings, per-move cleanup, and calibration defaults."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
import main_backend as backend
from tests import website_test
from tools import component_test


class ConveyorTests(unittest.TestCase):
    def test_move_uses_steps_duration_direction_and_closes_motor(self):
        settings=replace(main.SETTINGS,conveyor_steps=400,conveyor_seconds=6,conveyor_direction='ccw')
        motor,rgb=Mock(),Mock()
        with patch.object(backend,'StepperMotor',return_value=motor),patch.object(backend,'update_progress'):
            backend.move_cup(settings,rgb=rgb)
        motor.setup_pins.assert_called_once_with(step_pin=settings.stepper_step,dir_pin=settings.stepper_dir,
                                                 enable_pin=settings.stepper_enable,sleep_pin=settings.stepper_sleep)
        motor.move.assert_called_once_with(steps=400,step_delay=.015,direction='ccw')
        motor.close.assert_called_once()
        rgb.show.assert_called_once_with(settings.conveyor_color)

    def test_interrupt_and_failed_setup_release_partial_motor(self):
        for operation,error in [('setup_pins',OSError('GPIO busy')),('move',KeyboardInterrupt())]:
            motor=Mock();getattr(motor,operation).side_effect=error
            with self.subTest(operation=operation),patch.object(backend,'StepperMotor',return_value=motor), \
                 patch.object(backend,'update_progress'):
                with self.assertRaises(RuntimeError if operation=='setup_pins' else KeyboardInterrupt):
                    backend.move_cup(main.SETTINGS)
            motor.close.assert_called_once()

    def test_invalid_motion_is_rejected_before_setup(self):
        for changes in ({'conveyor_steps':0},{'conveyor_seconds':0},{'conveyor_seconds':float('nan')},
                        {'conveyor_direction':'invalid'},{'conveyor_steps':True}):
            with self.subTest(changes=changes),patch.object(backend,'StepperMotor') as motor:
                with self.assertRaises(ValueError):backend.move_cup(replace(main.SETTINGS,**changes))
                motor.assert_not_called()

    def test_comp_test_defaults_follow_main_conveyor_calibration(self):
        settings=replace(main.SETTINGS,conveyor_steps=2400,conveyor_seconds=8.5,conveyor_direction='ccw')
        with patch.object(main,'SETTINGS',settings):data=component_test.component_defaults()['stepper']
        self.assertEqual(data['steps'],2400)
        self.assertEqual(data['seconds'],8.5)
        self.assertEqual(data['direction'],'ccw')
        component_test.validate(data)
        module=Mock(__name__='components.stepper_motor')
        with patch.object(component_test,'import_module',return_value=module):
            component_test.run_test(component_test.validate(data))
        self.assertEqual(module.main.call_args.kwargs['steps'],2400)
        self.assertEqual(module.main.call_args.kwargs['duration'],8.5)
        self.assertEqual(module.main.call_args.kwargs['direction'],'ccw')

    def test_website_conveyor_stage_does_not_run_sensors_valves_or_stirring(self):
        with patch.object(website_test.backend,'move_cup') as move, \
             patch.object(website_test.backend,'prepare_drink') as drink, \
             patch.object(website_test,'TestSession') as session, \
             patch.object(website_test.backend,'update_progress'):
            website_test.run_stage(website_test.validate_test({'section':'conveyor'}))
        move.assert_called_once_with(main.SETTINGS)
        drink.assert_not_called()
        session.assert_not_called()

    def test_custom_distances_send_pulses_both_directions_and_disable_after_each_move(self):
        from tools.demo_hardware import DemoExpander
        board = DemoExpander()
        pulses = []
        step = main.SETTINGS.stepper_step.number
        direction = main.SETTINGS.stepper_dir.number
        enable = main.SETTINGS.stepper_enable.number
        sleep_pin = main.SETTINGS.stepper_sleep.number
        def observe(delay):
            if delay in (.002,.000002):  # Wake-up and ENABLE setup.
                return
            self.assertAlmostEqual(delay, main.SETTINGS.conveyor_seconds/main.SETTINGS.conveyor_steps/2)
            if board.get_pin(step).value:
                pulses.append(board.get_pin(direction).value)
            self.assertFalse(board.get_pin(enable).value)
            self.assertTrue(board.get_pin(sleep_pin).value)
        drink = backend.Drink(main.SETTINGS, dict(water=0,syrup1=0,syrup2=0), progress=False)
        with patch('components.pins._board', return_value=board), \
             patch('components.stepper_motor.sleep', side_effect=observe):
            drink.move_cup_right(3)
            self.assertTrue(board.get_pin(enable).value)
            self.assertTrue(all(not board.get_pin(n).value for n in (step,direction,sleep_pin)))
            drink.move_cup_left(3)
        self.assertEqual(pulses, [True,True,True,False,False,False])
        self.assertTrue(board.get_pin(enable).value)
        self.assertTrue(all(not board.get_pin(n).value for n in (step,direction,sleep_pin)))

    def test_invalid_and_zero_custom_steps_never_claim_hardware(self):
        drink = backend.Drink(main.SETTINGS, {}, progress=False)
        with patch.object(backend, 'StepperMotor') as motor:
            for steps in (-1, True, 2.5, float('nan')):
                with self.subTest(steps=steps), self.assertRaises(ValueError):
                    drink.move_cup_left(steps)
            drink.move_cup_right(0)
        motor.assert_not_called()

    def test_reverse_failure_closes_motor_and_stops_order(self):
        motor = Mock()
        motor.move.side_effect = KeyboardInterrupt
        drink = backend.Drink(main.SETTINGS, {}, progress=False)
        with patch.object(backend, 'StepperMotor', return_value=motor):
            with self.assertRaises(KeyboardInterrupt):
                drink.move_cup_left(15)
        motor.move.assert_called_once()
        self.assertEqual(motor.move.call_args.kwargs['steps'], 15)
        self.assertEqual(motor.move.call_args.kwargs['direction'], 'ccw')
        self.assertAlmostEqual(motor.move.call_args.kwargs['step_delay'], main.SETTINGS.conveyor_seconds/main.SETTINGS.conveyor_steps)
        motor.close.assert_called_once()

    def test_omitting_distance_moves_exactly_one_full_step_at_calibrated_speed(self):
        motor = Mock()
        drink = backend.Drink(main.SETTINGS, {}, progress=False)
        with patch.object(backend,'StepperMotor',return_value=motor):
            drink.move_cup_right()
            drink.move_cup_left()
        self.assertEqual([call.kwargs['steps'] for call in motor.move.call_args_list],[1,1])
        self.assertEqual([call.kwargs['direction'] for call in motor.move.call_args_list],['cw','ccw'])
        for call in motor.move.call_args_list:
            self.assertAlmostEqual(call.kwargs['step_delay'],main.SETTINGS.conveyor_seconds/main.SETTINGS.conveyor_steps)
        self.assertEqual(motor.close.call_count,2)
