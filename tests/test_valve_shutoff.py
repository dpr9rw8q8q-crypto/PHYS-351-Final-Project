"""Check the actual valve driver and expander Pin adapter at duration boundaries."""
import unittest
from unittest.mock import patch
from components.valve import SolenoidValve
from main import SETTINGS
from main_backend import valve_pins
from tools.demo_hardware import DemoExpander


class ValveShutoffTests(unittest.TestCase):
    def test_every_valve_returns_low_before_run_returns_without_waiting_for_close(self):
        assignments = valve_pins(SETTINGS)
        board = DemoExpander()
        for name, assignment in assignments.items():
            with self.subTest(valve=name),patch('components.pins._board',return_value=board):
                valve = SolenoidValve()
                valve.setup_pins(assignment)
                try:
                    self.assertFalse(board.get_pin(assignment.number).value)
                    for duration in (.25,1.5):
                        def during_wait(seconds):
                            self.assertEqual(seconds,duration)
                            self.assertTrue(board.get_pin(assignment.number).value)
                            self.assertTrue(all(not board.get_pin(other.number).value
                                                for other in assignments.values() if other!=assignment))
                        with patch('components.valve.sleep',side_effect=during_wait) as wait:
                            valve.run(duration)
                        wait.assert_called_once_with(duration)
                        # This assertion deliberately occurs BEFORE close().
                        self.assertFalse(board.get_pin(assignment.number).value)
                finally:
                    valve.close()
        self.assertTrue(all(not board.get_pin(pin.number).value for pin in assignments.values()))

    def test_each_expander_valve_returns_low_on_interrupt_and_wait_error(self):
        for name, assignment in valve_pins(SETTINGS).items():
            for error in (KeyboardInterrupt,OSError):
                with self.subTest(valve=name,error=error):
                    board = DemoExpander()
                    def interrupted_wait(seconds):
                        self.assertTrue(board.get_pin(assignment.number).value)
                        raise error('simulated wait failure')
                    with patch('components.pins._board',return_value=board), \
                         patch('components.valve.sleep',side_effect=interrupted_wait):
                        valve = SolenoidValve()
                        valve.setup_pins(assignment)
                        try:
                            with self.assertRaises(error):
                                valve.run(.25)
                            self.assertFalse(board.get_pin(assignment.number).value)
                        finally:
                            valve.close()
                        self.assertFalse(board.get_pin(assignment.number).value)
