"""DRV8825 pulse edges, wake timing, polarity, and partial/error cleanup."""
import unittest
from unittest.mock import MagicMock, Mock, patch
from components import stepper_motor as driver
from components.pins import expander
from main import SETTINGS

STEP = driver.STEPPER_STEP_PIN.number
DIR = driver.STEPPER_DIR_PIN.number
ENABLE = driver.STEPPER_ENABLE_PIN.number
SLEEP = driver.STEPPER_SLEEP_PIN.number


class DRV8825Tests(unittest.TestCase):
    def setup_motor(self, events):
        outputs = {}
        def pin(assignment, *, output, initial):
            number = assignment.number
            device = Mock()
            device.level = initial
            events.append(('initial', number, initial))
            def write(value):
                device.level = value
                events.append(('write', number, value))
            device.write.side_effect = write
            def read():
                events.append(('read',number,device.level))
                return device.level
            device.read.side_effect = read
            outputs[number] = device
            return device
        motor = driver.StepperMotor()
        with patch.object(driver, 'Pin', side_effect=pin):
            motor.setup_pins()
        return motor, outputs

    def test_exact_pulse_count_direction_wake_and_disable_for_both_directions(self):
        for direction in ('cw','ccw'):
            events = []
            motor, outputs = self.setup_motor(events)
            self.assertEqual(events[0], ('initial',ENABLE,True))  # Disable before other signals.
            def sleep(seconds):
                events.append(('sleep',seconds))
                self.assertTrue(outputs[SLEEP].level)
                if outputs[ENABLE].level:
                    self.assertFalse(outputs[STEP].level)
                self.assertEqual(outputs[DIR].level, direction=='cw')
            with patch.object(driver,'sleep',side_effect=sleep):
                motor.move(steps=3,step_delay=.01,direction=direction)
            rises = [i for i,event in enumerate(events) if event==('write',STEP,True)]
            self.assertEqual(len(rises),3)
            self.assertLess(events.index(('sleep',driver.WAKE_SECONDS)),rises[0])
            read_positions = [i for i,event in enumerate(events) if event[0]=='read']
            self.assertEqual(len(read_positions),3+len(rises))
            self.assertTrue(all(i<rises[0] for i in read_positions[:3]))
            for index in rises:
                self.assertEqual(events[index-1],('read',DIR,direction=='cw'))
            for index in rises:
                self.assertEqual(events[index:index+4], [('write',STEP,True),('sleep',.005),
                                                        ('write',STEP,False),('sleep',.005)])
            self.assertEqual(events[-4:], [('write',ENABLE,True),('write',STEP,False),
                                           ('write',SLEEP,False),('write',DIR,False)])
            motor.close()
            for number, output in outputs.items():
                output.close.assert_called_once_with(value=number==ENABLE)

    def test_interrupted_high_pulse_still_disables_and_lowers_step(self):
        events = []
        motor, outputs = self.setup_motor(events)
        with patch.object(driver,'sleep',side_effect=[None,None,None,KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                motor.move(steps=10)
        self.assertTrue(outputs[ENABLE].level)
        self.assertFalse(outputs[STEP].level)
        self.assertFalse(outputs[SLEEP].level)
        motor.close()

    def test_minimum_pulse_width_and_bad_periods(self):
        motor, outputs = self.setup_motor([])
        for period in (0,-1,True,float('nan'),float('inf'),.000003):
            with self.subTest(period=period),self.assertRaises(ValueError):
                motor.move(step_delay=period)
        with patch.object(driver,'sleep') as sleep:
            motor.move(steps=1,step_delay=.000004)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [.002,.000002,.000002,.000002,.000002])
        motor.close()

    def test_duplicate_signals_rejected_before_claim_and_partial_setup_is_closed(self):
        with patch.object(driver,'Pin') as pin:
            with self.assertRaisesRegex(ValueError,'conflict'):
                driver.main(step_pin=expander(10),dir_pin=expander(10))
            pin.assert_not_called()
        enable = Mock()
        with patch.object(driver,'Pin',side_effect=[enable,OSError('unplugged')]):
            with self.assertRaisesRegex(OSError,'unplugged'):
                driver.main()
        enable.write.assert_called_with(True)
        enable.close.assert_called_once_with(value=True)

    def test_comp_test_idle_and_back_keep_expander_enable_high(self):
        from tools import component_test
        from tools.demo_hardware import DemoExpander
        board = DemoExpander()
        manager = component_test.TestManager()
        with patch('components.pins._board',return_value=board):
            manager.prepare(component_test.component_defaults()['stepper'])
            self.assertTrue(board.get_pin(SETTINGS.stepper_enable.number).value)
            self.assertTrue(all(not board.get_pin(n).value for n in (SETTINGS.stepper_step.number,SETTINGS.stepper_dir.number,SETTINGS.stepper_sleep.number)))
            self.assertIn('ENABLE HIGH',manager.status()['status'])
            manager.release()
        self.assertTrue(board.get_pin(SETTINGS.stepper_enable.number).value)
        self.assertTrue(all(not board.get_pin(n).value for n in (SETTINGS.stepper_step.number,SETTINGS.stepper_dir.number,SETTINGS.stepper_sleep.number)))

    def test_one_full_step_is_one_rising_edge_in_either_direction(self):
        for direction in ('cw','ccw'):
            for count in (1,17):
                events = []
                motor, outputs = self.setup_motor(events)
                with patch.object(driver,'sleep'):
                    motor.move(steps=count,step_delay=.01,direction=direction)
                self.assertEqual(events.count(('write',STEP,True)),count)
                self.assertEqual(events.count(('write',STEP,False)),count+2)  # Preflight and Stop also ensure LOW.
                self.assertIn(('write',DIR,direction=='cw'),events)
                motor.close()

    def test_tutorial_full_revolution_sequence_and_high_low_delays(self):
        for direction, period in (('cw',.004),('ccw',.002)):
            events = []
            motor, outputs = self.setup_motor(events)
            with patch.object(driver,'sleep') as sleep:
                motor.move(steps=200,step_delay=period,direction=direction)
            self.assertEqual(events.count(('write',STEP,True)),200)
            self.assertEqual(sleep.call_args_list[0].args,(driver.WAKE_SECONDS,))
            self.assertEqual(len(sleep.call_args_list),403)
            self.assertTrue(all(call.args==(period/2,) for call in sleep.call_args_list[3:]))
            self.assertIn(('write',DIR,direction=='cw'),events)
            motor.close()

    def test_invalid_main_command_never_claims_outputs(self):
        for settings in (dict(steps=1.5),dict(direction='bad'),
                         dict(duration=None,step_delay=.000003),dict(duration=float('nan'))):
            with self.subTest(settings=settings),patch.object(driver,'Pin') as pin:
                with self.assertRaises(ValueError):
                    driver.main(**settings)
                pin.assert_not_called()

    def test_original_motion_error_survives_stop_and_close_failures(self):
        events = []
        motor, outputs = self.setup_motor(events)
        def fail_disable(value):
            if value:
                raise OSError('disable failed')
        def pulse_error(seconds):
            if seconds in (driver.WAKE_SECONDS,driver.DIRECTION_SETUP_SECONDS):
                return
            outputs[ENABLE].write.side_effect = fail_disable
            raise OSError('original pulse failure')
        with patch.object(driver,'sleep',side_effect=pulse_error), \
             patch.object(driver,'StepperMotor',return_value=motor), \
             patch.object(motor,'setup_pins'):
            with self.assertRaisesRegex(OSError,'original pulse failure'):
                driver.main(steps=1)
        self.assertFalse(motor.pins)
        for number, output in outputs.items():
            output.close.assert_called_once_with(value=number==ENABLE)

    def test_default_move_and_standalone_round_trip_use_component_settings(self):
        events = []
        motor, outputs = self.setup_motor(events)
        with patch.object(driver,'sleep'):
            motor.move()
        self.assertEqual(events.count(('write',STEP,True)),driver.DEFAULT_STEPS)
        motor.close()
        mock_motor = MagicMock()
        mock_motor.__enter__.return_value = mock_motor
        with patch.object(driver,'StepperMotor',return_value=mock_motor),patch.object(driver,'sleep'):
            driver.main()
        self.assertEqual([call.kwargs for call in mock_motor.move.call_args_list],[
            dict(steps=driver.DEFAULT_STEPS,step_delay=driver.DEFAULT_DURATION/driver.DEFAULT_STEPS,direction=direction)
            for direction in (driver.DEFAULT_DIRECTION,'ccw' if driver.DEFAULT_DIRECTION=='cw' else 'cw')])
        mock_motor.__exit__.assert_called_once_with(None,None,None)

    def test_standalone_round_trip_honors_selected_first_direction(self):
        for direction in ('cw','ccw'):
            motor = MagicMock()
            motor.__enter__.return_value = motor
            with patch.object(driver,'StepperMotor',return_value=motor),patch.object(driver,'sleep'):
                driver.main(steps=19,duration=1.9,direction=direction)
            calls = motor.move.call_args_list
            self.assertEqual([call.kwargs['direction'] for call in calls],
                             [direction,'ccw' if direction=='cw' else 'cw'])
            for call in calls:
                self.assertEqual(call.kwargs['steps'],19)
                self.assertAlmostEqual(call.kwargs['step_delay'],.1)
            motor.__exit__.assert_called_once_with(None,None,None)

    def test_move_duration_uses_same_period_conversion_for_both_directions(self):
        for direction in ('cw','ccw'):
            events = []
            motor, outputs = self.setup_motor(events)
            with patch.object(driver,'sleep') as sleep:
                motor.move(steps=5,duration=1,direction=direction)
            self.assertEqual(events.count(('write',STEP,True)),5)
            pulse_waits = [call.args[0] for call in sleep.call_args_list if call.args[0] not in (driver.WAKE_SECONDS,driver.DIRECTION_SETUP_SECONDS)]
            self.assertEqual(pulse_waits,[.1]*10)
            motor.close()

    def test_wrong_direction_readback_before_or_after_enable_aborts_without_steps(self):
        cases = (('cw',[False]),('ccw',[True]),
                 ('cw',[True,False]),('ccw',[False,True]))
        for direction,readings in cases:
            with self.subTest(direction=direction,readings=readings):
                events = []
                motor, outputs = self.setup_motor(events)
                outputs[DIR].read.side_effect = readings
                with patch.object(driver,'sleep'):
                    with self.assertRaisesRegex(RuntimeError,'DIR verification failed'):
                        motor.move(steps=270,duration=7,direction=direction)
                self.assertNotIn(('write',STEP,True),events)
                self.assertTrue(outputs[ENABLE].level)
                self.assertFalse(outputs[STEP].level)
                self.assertFalse(outputs[SLEEP].level)
                motor.close()
                for number,output in outputs.items():
                    output.close.assert_called_once_with(value=number==ENABLE)

    def test_direction_is_reasserted_after_wake_before_first_step(self):
        for direction in ('cw','ccw'):
            events = []
            motor, outputs = self.setup_motor(events)
            expected = direction=='cw'
            def sleep(seconds):
                if seconds==driver.WAKE_SECONDS:
                    # Simulate DIR being changed during wake-up.
                    outputs[DIR].level = not expected
            with patch.object(driver,'sleep',side_effect=sleep):
                motor.move(steps=1,step_delay=.01,direction=direction)
            first_step = events.index(('write',STEP,True))
            self.assertEqual(events[:first_step].count(('write',DIR,expected)),2)
            self.assertEqual([event for event in events[:first_step] if event[0]=='read'],
                             [('read',DIR,expected)]*3)
            motor.close()

    def test_failed_direction_read_aborts_and_preserves_original_io_error(self):
        events = []
        motor, outputs = self.setup_motor(events)
        outputs[DIR].read.side_effect = OSError('DIR read failed')
        with patch.object(driver,'sleep'):
            with self.assertRaisesRegex(OSError,'DIR read failed'):
                motor.move(steps=1)
        self.assertNotIn(('write',STEP,True),events)
        self.assertTrue(outputs[ENABLE].level)
        self.assertFalse(outputs[SLEEP].level)
        motor.close()

    def test_direction_change_during_or_at_end_of_move_aborts_without_wrong_direction_pulse(self):
        for direction in ('cw','ccw'):
            for completed in (2,3):
                with self.subTest(direction=direction,completed=completed):
                    events = []
                    motor, outputs = self.setup_motor(events)
                    waits = 0
                    def sleep(seconds):
                        nonlocal waits
                        if seconds==.005:
                            waits += 1
                            if waits==2*completed:
                                outputs[DIR].level = direction!='cw'
                    with patch.object(driver,'sleep',side_effect=sleep):
                        with self.assertRaisesRegex(RuntimeError,f'Aborted after {completed} steps'):
                            motor.move(steps=3,step_delay=.01,direction=direction)
                    self.assertEqual(events.count(('write',STEP,True)),completed)
                    self.assertTrue(outputs[ENABLE].level)
                    self.assertFalse(outputs[STEP].level)
                    self.assertFalse(outputs[SLEEP].level)
                    self.assertFalse(motor._move_lock.locked())
                    # Recovery is a new explicit request, not an automatic retry.
                    with patch.object(driver,'sleep'):
                        motor.move(steps=1,step_delay=.01,direction=direction)
                    motor.close()

    def test_overlapping_move_cannot_change_active_direction(self):
        from threading import Event, Thread
        for direction in ('cw','ccw'):
            events = []
            motor, outputs = self.setup_motor(events)
            entered, release = Event(), Event()
            errors = []
            def sleep(seconds):
                if seconds==driver.WAKE_SECONDS:
                    entered.set()
                    if not release.wait(timeout=2):
                        raise RuntimeError('test timed out')
            def move():
                try:
                    motor.move(steps=3,step_delay=.01,direction=direction)
                except BaseException as error:
                    errors.append(error)
            with patch.object(driver,'sleep',side_effect=sleep):
                thread = Thread(target=move)
                thread.start()
                try:
                    self.assertTrue(entered.wait(timeout=1))
                    before = list(events)
                    with self.assertRaisesRegex(RuntimeError,'already in progress'):
                        motor.move(steps=3,direction='ccw' if direction=='cw' else 'cw')
                    self.assertEqual(events,before)
                    self.assertEqual(outputs[DIR].level,direction=='cw')
                finally:
                    release.set()
                    thread.join(timeout=2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors,[])
            self.assertEqual(events.count(('write',STEP,True)),3)
            self.assertFalse(motor._move_lock.locked())
            motor.close()
