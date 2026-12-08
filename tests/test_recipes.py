"""Recipe/calibration parity and valve cleanup, without physical hardware."""
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import SETTINGS
from main_backend import calculate_recipe, check_settings, prepare_drink
from tools.demo_hardware import DemoExpander
from tests import valve_test


class RecipeTests(unittest.TestCase):
    def test_size_and_sweetness_are_independent_and_water_is_always_included(self):
        for size, water in SETTINGS.water_seconds.items():
            for beverage in ('water', 'syrup1', 'syrup2'):
                for sugar in (0, 25, 50, 75, 100):
                    with self.subTest(size=size, beverage=beverage, sugar=sugar):
                        recipe = calculate_recipe(SETTINGS, dict(beverage=beverage, size=size, sugar=sugar))
                        self.assertEqual(recipe['water'], water)
                        for syrup in ('syrup1', 'syrup2'):
                            expected = SETTINGS.syrup_seconds[syrup] * sugar / 100 if beverage == syrup else 0
                            self.assertEqual(recipe[syrup], expected)
                        self.assertEqual(set(recipe), {'water', 'syrup1', 'syrup2'})

    def test_new_wiring_has_no_conflicts(self):
        check_settings(SETTINGS)
        for pin in (19, 20, 21, 23):
            with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, 'conflict'):
                check_settings(replace(SETTINGS, sensor_trig=pin))

    def test_calibration_uses_same_recipe_and_explicit_selected_cup_duration(self):
        board = DemoExpander()
        observed = []
        def observe(seconds):
            observed.append((seconds, tuple(board.pins[n].value if n in board.pins else False for n in (SETTINGS.water_pin.number,SETTINGS.syrup1_pin.number,SETTINGS.syrup2_pin.number))))
        with patch('components.pins._board', return_value=board), patch('components.valve.sleep', side_effect=observe):
            valve_test.main(water_seconds=7.2, syrup1_seconds=2, syrup2_seconds=4,
                            beverage='syrup2', size='large', sweetness=25)
        self.assertEqual(observed, [(7.2, (True,False,False)), (1, (False,False,True))])
        self.assertEqual(set(board.pins), {SETTINGS.water_pin.number,SETTINGS.syrup2_pin.number})  # Unselected valve and motors were never set up.
        self.assertTrue(all(not pin.value for pin in board.pins.values()))

    def test_single_valve_mode_and_interrupt_close_all_three(self):
        for interrupted in (False, True):
            board = DemoExpander()
            with ExitStack() as stack:
                stack.enter_context(patch('components.pins._board', return_value=board))
                sleep = stack.enter_context(patch('components.valve.sleep', side_effect=KeyboardInterrupt if interrupted else None))
                if interrupted:
                    with self.assertRaises(KeyboardInterrupt):
                        valve_test.main(target='syrup1', sweetness=50, syrup1_seconds=3)
                else:
                    valve_test.main(target='syrup1', sweetness=50, syrup1_seconds=3)
                sleep.assert_called_once_with(1.5)
            self.assertEqual(set(board.pins), {SETTINGS.syrup1_pin.number})
            self.assertTrue(all(not pin.value for pin in board.pins.values()))

    def test_invalid_order_cannot_reach_hardware(self):
        for changes in ({'beverage':'sugar'}, {'sugar':True}, {'sugar':30}, {'size':'huge'}):
            order = dict(beverage='syrup1', size='small', sugar=50)
            order.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                calculate_recipe(SETTINGS, order)
        with self.assertRaises(ValueError):
            calculate_recipe(replace(SETTINGS, water_seconds={'small':float('nan')}),
                             dict(beverage='water', size='small', sugar=0))
