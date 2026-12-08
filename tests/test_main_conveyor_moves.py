"""Main calls the real driver method, honors direction, and closes each move."""
from dataclasses import replace
import unittest
from unittest.mock import Mock, patch
import main
import main_backend as backend


class DirectConveyorTests(unittest.TestCase):
    def test_main_fixed_movements_are_separate_from_recipe_and_tester_settings(self):
        for beverage,size,sugar,direction in (('water','small',0,'cw'),
                                             ('syrup1','medium',25,'ccw'),
                                             ('syrup2','large',100,'cw')):
            settings = replace(main.SETTINGS,conveyor_steps=123,conveyor_seconds=4.92,
                               conveyor_direction=direction)
            machine, drink, motor = Mock(), Mock(), Mock()
            machine.wait_for_order.return_value = dict(beverage=beverage,size=size,sugar=sugar)
            machine.show_complete.side_effect = KeyboardInterrupt
            events = []
            drink.dispense_water.side_effect = lambda seconds:events.append(('dispense water',))
            drink.dispense_syrup1.side_effect = lambda seconds:events.append(('dispense syrup1',))
            drink.dispense_syrup2.side_effect = lambda seconds:events.append(('dispense syrup2',))
            motor.move.side_effect = lambda **kwargs:events.append(('move',kwargs))
            motor.close.side_effect = lambda:events.append(('close',))
            def stir(*args,**kwargs):
                self.assertFalse(drink_scope['active'])
                events.append(('stir',))
            drink_scope = dict(active=False)
            prepare_scope = Mock()
            def entered():
                drink_scope['active'] = True
                return drink
            def exited(*args):
                drink_scope['active'] = False
                events.append(('valves closed',))
            prepare_scope.__enter__ = Mock(side_effect=entered)
            prepare_scope.__exit__ = Mock(side_effect=exited)
            with self.subTest(beverage=beverage,direction=direction),patch.object(main,'SETTINGS',settings), \
                 patch.object(main,'Session') as session,patch.object(main,'prepare_drink') as prepare, \
                 patch.object(backend,'StepperMotor',return_value=motor),patch.object(main,'stir',side_effect=stir), \
                 patch.object(backend,'update_progress'):
                session.return_value.__enter__.return_value = machine
                session.return_value.__exit__.return_value = False
                prepare.return_value = prepare_scope
                with self.assertRaises(KeyboardInterrupt):
                    main.main()
            self.assertEqual(events,[
                ('dispense water',),('dispense syrup1',),('dispense syrup2',),('valves closed',),
                ('move',dict(steps=270,duration=7,direction='cw')),('close',),
                ('stir',),
                ('move',dict(steps=270,duration=7,direction='ccw')),('close',)])
            prepare.assert_called_once()
            self.assertFalse(prepare.call_args.kwargs['stirring'])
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

    def test_failed_dispensing_never_starts_conveyor_or_stirrer(self):
        machine, drink = Mock(), Mock()
        machine.wait_for_order.return_value = dict(beverage='syrup2',size='large',sugar=100)
        drink.dispense_syrup2.side_effect = OSError('valve failed')
        with patch.object(main,'Session') as session,patch.object(main,'prepare_drink') as prepare, \
             patch.object(backend,'StepperMotor') as motor,patch.object(main,'stir') as stir:
            session.return_value.__enter__.return_value = machine
            session.return_value.__exit__.return_value = False
            prepare.return_value.__enter__.return_value = drink
            prepare.return_value.__exit__.return_value = False
            with self.assertRaisesRegex(OSError,'valve failed'):
                main.main()
        motor.assert_not_called()
        stir.assert_not_called()
        machine.show_complete.assert_not_called()

    def test_two_orders_repeat_cw_ccw_with_real_driver_and_expander_pin_state(self):
        from tools.demo_hardware import DemoExpander
        board = DemoExpander()
        machine = Mock()
        light = backend.OrderLight()
        machine.rgb = light
        machine.setup_rgb.side_effect = lambda settings:light.setup(
            red=settings.rgb_red,green=settings.rgb_green,blue=settings.rgb_blue,
            button=settings.rgb_button,active_high=settings.rgb_active_high)
        orders = iter((dict(beverage='syrup1',size='small',sugar=25),
                       dict(beverage='syrup2',size='large',sugar=100)))
        def order(settings):
            light.show(settings.ordering_color)
            return next(orders)
        machine.wait_for_order.side_effect = order
        machine.wait_for_customer.side_effect = lambda settings:light.flash(settings.startup_flash_seconds)
        machine.wait_for_prepare_press.side_effect = lambda settings:light.show('green')
        machine.show_complete.side_effect = [None,KeyboardInterrupt]
        pulses = []
        def step_wait(seconds):
            if board.get_pin(main.SETTINGS.stepper_step.number).value:
                pulses.append(board.get_pin(main.SETTINGS.stepper_dir.number).value)
                self.assertFalse(board.get_pin(main.SETTINGS.stepper_enable.number).value)
                self.assertTrue(board.get_pin(main.SETTINGS.stepper_sleep.number).value)
                self.assertTrue(all(not board.get_pin(pin.number).value
                                    for pin in backend.valve_pins(main.SETTINGS).values()))
        with patch.object(main,'Session') as session,patch.object(main,'stir'), \
             patch('components.pins._board',return_value=board), \
             patch('components.stepper_motor.sleep',side_effect=step_wait), \
             patch('components.valve.sleep'),patch.object(backend,'update_progress'), \
             patch.object(backend,'update_stage'):
            session.return_value.__enter__.return_value = machine
            session.return_value.__exit__.return_value = False
            try:
                with self.assertRaises(KeyboardInterrupt):
                    main.main()
            finally:
                light.close()
        self.assertEqual(pulses,[True]*270+[False]*270+[True]*270+[False]*270)
        self.assertEqual(machine.wait_for_order.call_count,2)
        self.assertTrue(board.get_pin(main.SETTINGS.stepper_enable.number).value)
        self.assertFalse(board.get_pin(main.SETTINGS.stepper_sleep.number).value)
