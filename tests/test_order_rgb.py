"""RGB order indication, physical confirmation, and explicit main settings."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
import main_backend as backend
from tools.demo_hardware import DemoExpander


class Clock:
    def __init__(self): self.now = 0
    def monotonic(self): return self.now
    def sleep(self, seconds): self.now += seconds


class OrderRGBTests(unittest.TestCase):
    def test_flashing_alternates_red_and_off_at_both_rates(self):
        board = DemoExpander()
        clock = Clock()
        with patch('components.pins._board', return_value=board), patch.object(backend.time, 'monotonic', clock.monotonic):
            rgb = backend.OrderLight()
            rgb.setup()
            for interval in (1, .5):
                clock.now = 0
                rgb.flash(interval)
                for moment, expected in ((0,'red'),(interval*.99,'red'),(interval,None),(interval*2,'red')):
                    clock.now = moment
                    rgb.update()
                    self.assertEqual(rgb.light._color, expected)
                    # Common anode: LOW lights red; all HIGH switches the ring off.
                    self.assertEqual(sum(not board.get_pin(n).value for n in (1,2,3)), 1 if expected else 0)
            rgb.show('green')
            clock.now += 100
            rgb.update()
            self.assertEqual(rgb.light._color, 'green')
            rgb.close()
        self.assertTrue(all(board.get_pin(n).value for n in (1,2,3)))

    def test_held_and_bouncing_button_do_not_start_until_fresh_stable_press(self):
        clock = Clock()
        device = Mock()
        # Held on arrival, then released, bouncing, released, finally held steadily.
        device.is_pressed.side_effect = [True,True,False,True,False,True,True,True,True,True]
        check = Mock()
        with patch.object(backend, 'RGBLight', return_value=device), \
             patch.object(backend.time, 'monotonic', clock.monotonic), \
             patch.object(backend.time, 'sleep', clock.sleep):
            rgb = backend.OrderLight()
            rgb.flash(.5)
            rgb.wait_for_press(check, poll_seconds=.01, debounce_seconds=.025)
        self.assertGreaterEqual(device.is_pressed.call_count, 9)
        self.assertEqual(check.call_count, device.is_pressed.call_count)

    def test_website_failure_aborts_confirmation_and_closes_rgb(self):
        device = Mock()
        device.is_pressed.return_value = False
        with patch.object(backend, 'RGBLight', return_value=device), patch.object(backend, 'update_progress'):
            with self.assertRaisesRegex(RuntimeError, 'Website stopped'):
                with backend.Session(main.SETTINGS) as session:
                    session.setup_rgb(main.SETTINGS)
                    session.wait_for_prepare_press(main.SETTINGS)
        device.close.assert_called_once()

    def test_rgb_setup_failure_is_cleaned_up_before_website_start(self):
        device = Mock()
        device.setup_pins.side_effect = OSError('I2C fault')
        with patch.object(backend, 'RGBLight', return_value=device), patch.object(backend, 'website_start') as website, \
             patch.object(backend, 'update_progress'):
            with self.assertRaisesRegex(OSError, 'I2C fault'):
                with backend.Session(main.SETTINGS) as session:
                    session.setup_rgb(main.SETTINGS)
        device.close.assert_called_once()
        website.assert_not_called()

    def test_main_passes_adjustable_settings_and_confirms_before_hardware(self):
        settings = replace(main.SETTINGS, water_seconds={'small':7,'medium':8,'large':9},
                           syrup_seconds={'syrup1':2,'syrup2':3}, dc_duty=35,
                           startup_flash_seconds=1.2, prepare_flash_seconds=.4)
        events = []
        session = Mock()
        session.wait_for_order.return_value = dict(beverage='syrup1', size='medium', sugar=25)
        session.wait_for_level.side_effect = lambda settings:events.append('leveled')
        session.wait_for_prepare_press.side_effect = lambda settings:events.append('confirmed')
        session.show_complete.side_effect = KeyboardInterrupt
        drink = Mock()
        drink.dispense_water.side_effect = lambda seconds:events.append('water')
        drink.dispense_syrup1.side_effect = lambda seconds:events.append('syrup1')
        drink.dispense_syrup2.side_effect = lambda seconds:events.append('syrup2')
        motor = Mock()
        motor.move.side_effect = lambda **kwargs:events.append('conveyor '+kwargs['direction'])
        drink.stir.side_effect = lambda seconds, **kwargs:events.append('stir')
        @contextmanager
        def prepare(received_settings, recipe, *, rgb):
            self.assertEqual(events, ['leveled','confirmed'])
            self.assertIs(received_settings, settings)
            self.assertIs(rgb, session.rgb)
            self.assertEqual(recipe, {'water':8,'syrup1':.5,'syrup2':0})
            self.assertEqual(received_settings.dc_duty,35)
            yield drink
        @contextmanager
        def conveyor(received_settings, *, rgb):
            self.assertIs(received_settings, settings)
            self.assertIs(rgb, session.rgb)
            yield motor
        with patch.object(main, 'SETTINGS', settings), patch.object(main, 'Session') as cls, \
             patch.object(main, 'prepare_drink', side_effect=prepare), \
             patch.object(main, 'prepare_conveyor', side_effect=conveyor):
            cls.return_value.__enter__.return_value = session
            cls.return_value.__exit__.return_value = False
            with self.assertRaises(KeyboardInterrupt): main.main()
        session.wait_for_level.assert_called_once_with(settings)
        self.assertEqual(motor.move.call_count,2)
        return_direction = 'ccw' if settings.conveyor_direction=='cw' else 'cw'
        self.assertEqual([call.kwargs for call in motor.move.call_args_list],[
            dict(steps=settings.conveyor_steps,step_delay=settings.conveyor_seconds/settings.conveyor_steps,direction=direction)
            for direction in (settings.conveyor_direction,return_direction)])
        drink.stir.assert_called_once_with(settings.stir_seconds, angle=settings.servo_stir_angle)
        drink.dispense_water.assert_called_once_with(8)
        drink.dispense_syrup1.assert_called_once_with(.5)
        drink.dispense_syrup2.assert_called_once_with(0)
        session.start_website.assert_called_once_with(settings)
        session.setup_rgb.assert_called_once_with(settings)
        session.wait_for_prepare_press.assert_called_once_with(settings)
        self.assertEqual(events, ['leveled','confirmed','water','syrup1','syrup2','conveyor '+settings.conveyor_direction,'stir','conveyor '+return_direction])
        session.wait_for_customer.assert_called_once_with(settings)
        session.wait_for_begin.assert_called_once_with(settings)
        session.wait_for_order.assert_called_once_with(settings)
        session.show_complete.assert_called_once_with(settings)

    def test_drink_colors_follow_active_steps_and_skip_unused_syrup(self):
        events = []
        rgb = Mock()
        rgb.show.side_effect = lambda color: events.append(('color', color))
        valve = Mock()
        valve.setup_pins.side_effect = lambda **kwargs: events.append(('setup', 'valve'))
        valve.run.side_effect = lambda **kwargs: events.append(('run', 'valve'))
        valve.close.side_effect = lambda: events.append(('close', 'valve'))
        dc, stepper, lift = Mock(), Mock(), Mock()
        lift.move_to.side_effect = lambda **kwargs: events.append(('servo', kwargs['angle']))
        lift.close.side_effect = lambda: events.append(('servo', 'rest/close'))
        dc.run.side_effect = lambda **kwargs: events.append(('run', 'DC stirrer'))
        stepper.move.side_effect = lambda **kwargs: events.append(('run', 'Stepper stirrer'))
        dc.close.side_effect = lambda: events.append(('close', 'DC stirrer'))
        stepper.close.side_effect = lambda: events.append(('close', 'Stepper stirrer'))
        drink = backend.Drink(main.SETTINGS, {'water':4, 'syrup1':0, 'syrup2':.5},
                              progress=False, rgb=rgb)
        with patch.object(backend, 'SolenoidValve', return_value=valve), \
             patch.object(backend, 'DCMotor', return_value=dc), \
             patch.object(backend, 'StepperMotor', return_value=stepper), \
             patch.object(backend, 'Servo', return_value=lift):
            for liquid in ('water', 'syrup1', 'syrup2'):
                drink.dispense(liquid)
            drink.stir()
        self.assertEqual(events, [
            ('color', main.SETTINGS.water_color), ('setup', 'valve'), ('run', 'valve'), ('close', 'valve'),
            ('color', main.SETTINGS.syrup2_color), ('setup', 'valve'), ('run', 'valve'), ('close', 'valve'),
            ('color', main.SETTINGS.stir_color), ('servo',main.SETTINGS.servo_stir_angle), ('run', 'DC stirrer'),
            ('close', 'DC stirrer'), ('servo','rest/close'),
        ])

    def test_rgb_pin_conflicts_rejected_before_hardware(self):
        with self.assertRaisesRegex(ValueError, 'conflict'):
            backend.check_settings(replace(main.SETTINGS, water_pin=main.SETTINGS.rgb_red))
