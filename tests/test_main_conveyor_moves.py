"""Main calls the real driver method, honors direction, and closes each move."""
from dataclasses import replace
import unittest
from unittest.mock import Mock, patch
import main
import main_backend as backend


class DirectConveyorTests(unittest.TestCase):
    def test_main_moves_configured_direction_then_opposite_around_stirring(self):
        for direction in ('cw','ccw'):
            settings = replace(main.SETTINGS,conveyor_steps=123,conveyor_seconds=4.92,
                               conveyor_direction=direction)
            machine, drink, motor = Mock(), Mock(), Mock()
            machine.wait_for_order.return_value = dict(beverage='water',size='small',sugar=0)
            machine.show_complete.side_effect = KeyboardInterrupt
            events = []
            motor.move.side_effect = lambda **kwargs:events.append(('move',kwargs))
            motor.close.side_effect = lambda:events.append(('close',))
            drink.stir.side_effect = lambda *args,**kwargs:events.append(('stir',))
            with self.subTest(direction=direction),patch.object(main,'SETTINGS',settings), \
                 patch.object(main,'Session') as session,patch.object(main,'prepare_drink') as prepare, \
                 patch.object(backend,'StepperMotor',return_value=motor), \
                 patch.object(backend,'update_progress'):
                session.return_value.__enter__.return_value = machine
                session.return_value.__exit__.return_value = False
                prepare.return_value.__enter__.return_value = drink
                with self.assertRaises(KeyboardInterrupt):
                    main.main()
            reverse = 'ccw' if direction=='cw' else 'cw'
            self.assertEqual(events,[
                ('move',dict(steps=123,step_delay=.04,direction=direction)),('close',),
                ('stir',),
                ('move',dict(steps=123,step_delay=.04,direction=reverse)),('close',)])
            self.assertEqual(motor.setup_pins.call_count,2)
            for call in motor.setup_pins.call_args_list:
                self.assertEqual(call.kwargs,dict(step_pin=settings.stepper_step,dir_pin=settings.stepper_dir,
                                                 enable_pin=settings.stepper_enable,sleep_pin=settings.stepper_sleep))
            drink.move_cup_right.assert_not_called()
            drink.move_cup_left.assert_not_called()

    def test_context_yields_driver_and_preserves_error_when_cleanup_also_fails(self):
        motor = Mock()
        motor.move.side_effect = OSError('step write failed')
        motor.close.side_effect = OSError('cleanup failed')
        with patch.object(backend,'StepperMotor',return_value=motor):
            with self.assertRaisesRegex(RuntimeError,'Conveyor stepper operation failed: step write failed'):
                with backend.prepare_conveyor(main.SETTINGS,progress=False) as actual_motor:
                    self.assertIs(actual_motor,motor)
                    actual_motor.move(steps=1,direction='ccw')
        motor.close.assert_called_once()
