"""Simulated echo timing: no GPIO is claimed by these tests."""
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from components import HCSR04 as module


class Clock:
    def __init__(self):
        self.now = 1.0
        self.sleeps = []

    def counter(self):
        self.now += .000001
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class DistanceTests(unittest.TestCase):
    def sensor(self, clock, pulse=.000120, mode='normal'):
        sensor = module.HCSR04()
        sensor.trig = Mock()
        def input_level(pin):
            if mode == 'stuck': return True
            if mode == 'missing' or sensor.last_trigger is None: return False
            elapsed = clock.now-sensor.last_trigger
            return .000200 <= elapsed < .000200+pulse
        sensor.echo = Mock(assignment=27, gpio=Mock(input=input_level))
        return sensor

    def test_close_two_cm_echo_is_returned_and_trigger_returns_low(self):
        clock = Clock();sensor = self.sensor(clock)
        with patch.object(module.time, 'perf_counter', clock.counter), patch.object(module.time, 'sleep', clock.sleep):
            meters = sensor.read_distance()
        self.assertAlmostEqual(meters, .02058, delta=.001)
        self.assertEqual(sensor.last_error, '')
        self.assertEqual([c.args[0] for c in sensor.trig.write.call_args_list], [True, False])

    def test_invalid_echoes_have_distinct_reasons(self):
        for mode,pulse,reason in [('stuck',.001,'already HIGH'),('missing',.001,'never rose'),
                                  ('normal',.1,'stayed HIGH'),('normal',.030,'too long')]:
            with self.subTest(mode=mode,pulse=pulse):
                clock = Clock();sensor = self.sensor(clock,pulse,mode)
                with patch.object(module.time,'perf_counter',clock.counter), patch.object(module.time,'sleep',clock.sleep):
                    self.assertIsNone(sensor.read_distance())
                self.assertIn(reason,sensor.last_error)

    def test_repeat_readings_wait_between_triggers(self):
        clock=Clock();sensor=self.sensor(clock)
        with patch.object(module.time,'perf_counter',clock.counter),patch.object(module.time,'sleep',clock.sleep):
            sensor.read_distance();first=sensor.last_trigger
            sensor.read_distance()
        self.assertGreaterEqual(sensor.last_trigger-first,module.MIN_INTERVAL)
        self.assertTrue(clock.sleeps)

    def test_continuous_mode_reports_failure_and_repeats(self):
        sensor=module.HCSR04();sensor.last_error='Echo never rose'
        output=io.StringIO()
        with patch.object(sensor,'read_distance',return_value=None) as read, \
             patch.object(module.time,'sleep',side_effect=[None,KeyboardInterrupt]),contextlib.redirect_stdout(output):
            with self.assertRaises(KeyboardInterrupt):sensor.test_continuously()
        self.assertEqual(read.call_count,2)
        self.assertIn('Echo never rose',output.getvalue())

    def test_cli_always_cleans_up_on_interrupt(self):
        with patch.object(module,'HCSR04') as cls, patch.object(sys,'argv',['HCSR04.py','--trig','17','--echo','27']),contextlib.redirect_stdout(io.StringIO()):
            cls.return_value.test_continuously.side_effect=KeyboardInterrupt
            module.main()
        cls.return_value.setup_pins.assert_called_once_with(trig=17,echo=27)
        cls.return_value.close.assert_called_once()

    def test_continuous_interval_must_not_be_too_short(self):
        for interval in [0,.01,float('nan')]:
            with self.assertRaises(ValueError):module.HCSR04().test_continuously(interval)
