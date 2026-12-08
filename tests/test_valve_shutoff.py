"""Check the actual valve driver and expander Pin adapter at duration boundaries."""
import unittest
from unittest.mock import Mock, patch
from time import monotonic
import main
import main_backend as backend
from components.valve import SolenoidValve
from main import SETTINGS
from main_backend import valve_pins
from tools.demo_hardware import DemoExpander, DemoPin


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

    def test_main_waits_full_valve_durations_then_closes_before_conveyor_setup(self):
        # Use real sleep and real valve/Pin code; only hardware endpoints are fake.
        recipe = dict(water=.03,syrup1=.04,syrup2=.05)
        events = []
        class TimedPin(DemoPin):
            def __init__(self,number):
                self.number = number
                super().__init__()
            @property
            def value(self):
                return self.level
            @value.setter
            def value(self,level):
                self.level = bool(level)
                events.append((self.number,self.level,monotonic()))
        class TimedBoard(DemoExpander):
            def get_pin(self,number):
                if number not in self.pins:
                    self.pins[number] = TimedPin(number)
                return self.pins[number]
        board = TimedBoard()
        machine,motor = Mock(),Mock()
        machine.wait_for_order.return_value = dict(beverage='syrup2',size='small',sugar=100)
        machine.show_complete.side_effect = KeyboardInterrupt
        setup_times = []
        def setup(**kwargs):
            now = monotonic()
            setup_times.append(now)
            for liquid,pin in valve_pins(SETTINGS).items():
                transitions = [event for event in events if event[0]==pin.number]
                opened = next(event[2] for event in transitions if event[1])
                closed = next(event[2] for event in transitions if not event[1] and event[2]>opened)
                self.assertGreaterEqual(closed-opened,recipe[liquid]-.001)
                self.assertLessEqual(closed,now)
                self.assertFalse(board.get_pin(pin.number).value)
        motor.setup_pins.side_effect = setup
        with patch.object(main,'Session') as session,patch.object(main,'stir'), \
             patch.object(main,'calculate_recipe',return_value=recipe), \
             patch('components.pins._board',return_value=board), \
             patch.object(backend,'StepperMotor',return_value=motor), \
             patch.object(backend,'update_progress'),patch.object(backend,'update_stage'):
            session.return_value.__enter__.return_value = machine
            session.return_value.__exit__.return_value = False
            with self.assertRaises(KeyboardInterrupt):
                main.main()
        self.assertEqual(len(setup_times),2)
        self.assertEqual(motor.move.call_count,2)
