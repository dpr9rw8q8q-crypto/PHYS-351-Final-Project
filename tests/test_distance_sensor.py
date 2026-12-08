"""Kernel-edge timing regressions. No physical GPIO or sensor is used."""
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from components import HCSR04 as module
from tools.demo_hardware import DemoGPIO, DemoLGPIO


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
    def configure(self, clock):
        backend = DemoLGPIO(DemoGPIO())
        sensor = module.HCSR04()
        with patch.object(module, 'import_module', return_value=backend), \
             patch.object(module, 'open_header_chip', return_value=0), \
             patch.object(module.time, 'sleep', clock.sleep):
            sensor.setup_pins(trig=17, echo=27)
        self.addCleanup(sensor.close)
        return sensor, backend

    def inject_pulse(self, sensor, backend, clock, duration, delay=.02):
        original = backend.gpio_write
        def write(chip, pin, level):
            previous = backend.gpio.levels[pin]
            original(chip, pin, level)
            if previous and not level:
                # Both notifications are delivered late, but carry the real edge times.
                clock.now += delay
                tick = 8_000_000_000
                sensor._on_echo(chip, sensor.echo, 1, tick)
                clock.now += delay
                sensor._on_echo(chip, sensor.echo, 0, tick+round(duration*1_000_000_000))
        backend.gpio_write = write

    def test_echo_has_pull_down_but_is_never_driven_and_stuck_high_is_not_hidden(self):
        class LegacyLGPIO(DemoLGPIO):
            SET_PULL_DOWN = None
            SET_BIAS_PULL_DOWN = 64
        for backend_type in (DemoLGPIO,LegacyLGPIO):
            backend = backend_type(DemoGPIO())
            sensor = module.HCSR04()
            with self.subTest(backend=backend_type.__name__), \
                 patch.object(module,'import_module',return_value=backend), \
                 patch.object(module,'open_header_chip',return_value=0), \
                 patch.object(module.time,'sleep'), \
                 patch.object(backend,'gpio_claim_alert',wraps=backend.gpio_claim_alert) as alert, \
                 patch.object(backend,'gpio_claim_output',wraps=backend.gpio_claim_output) as output, \
                 patch.object(backend,'gpio_write',wraps=backend.gpio_write) as write:
                try:
                    sensor.setup_pins(trig=5,echo=6)
                    output.assert_called_once_with(0,5,0)
                    alert.assert_called_once_with(0,6,backend.BOTH_EDGES,lFlags=64)
                    write.assert_not_called()
                    backend.gpio.levels[6] = 1  # A real sensor can override the weak pull-down.
                    self.assertIsNone(sensor.read_distance())
                    self.assertIn('already HIGH',sensor.last_error)
                    write.assert_not_called()  # Do not try to force a stuck echo LOW.
                finally:
                    sensor.close()
                self.assertTrue(all(call.args[1]==5 for call in write.call_args_list))

    def test_setup_restarts_our_pins_and_clears_old_measurement_state(self):
        clock = Clock()
        sensor, backend = self.configure(clock)
        backend.gpio.levels[12] = 1  # Another component must remain untouched.
        sensor.last_error = 'old error'
        sensor.last_pulse = .02
        sensor.last_trigger = 42
        sensor._armed = True
        sensor._rise_tick, sensor._fall_tick = 100, 200
        sensor._complete.set()
        with patch.object(module.time,'sleep',clock.sleep), \
             patch.object(module,'import_module',return_value=backend), \
             patch.object(module,'open_header_chip',return_value=0), \
             patch.object(backend,'gpiochip_close',wraps=backend.gpiochip_close) as close:
            sensor.setup_pins(trig=5,echo=6)
        close.assert_called_once_with(0)
        self.assertEqual(backend.gpio.levels,{12:1,5:0,6:0})
        self.assertEqual(sensor.last_error,'')
        self.assertIsNone(sensor.last_pulse)
        self.assertIsNone(sensor.last_trigger)
        self.assertIsNone(sensor._rise_tick)
        self.assertIsNone(sensor._fall_tick)
        self.assertFalse(sensor._armed)
        self.assertFalse(sensor._complete.is_set())
        self.assertIn(module.STARTUP_SETTLE,clock.sleeps)

    def test_startup_waits_for_an_old_echo_to_fall_without_driving_echo(self):
        clock = Clock()
        backend = DemoLGPIO(DemoGPIO())
        sensor = module.HCSR04()
        with patch.object(module,'import_module',return_value=backend), \
             patch.object(module,'open_header_chip',return_value=0), \
             patch.object(module.time,'sleep',clock.sleep), \
             patch.object(module.time,'perf_counter',clock.counter), \
             patch.object(backend,'gpio_read',side_effect=[1,1,0]), \
             patch.object(backend,'gpio_write',wraps=backend.gpio_write) as write:
            sensor.setup_pins(trig=5,echo=6)
            write.assert_not_called()  # TRIG is claimed LOW; ECHO stays an input.
            self.assertEqual(clock.sleeps,[module.STARTUP_SETTLE,.001,.001])
            sensor.close()
            write.assert_called_once_with(0,5,0)

    def test_startup_stuck_echo_is_bounded_and_releases_partial_setup(self):
        backend = DemoLGPIO(DemoGPIO())
        sensor = module.HCSR04()
        with patch.object(module,'import_module',return_value=backend), \
             patch.object(module,'open_header_chip',return_value=0), \
             patch.object(module.time,'sleep'), \
             patch.object(module,'STARTUP_ECHO_TIMEOUT',0), \
             patch.object(backend,'gpio_read',return_value=1):
            with self.assertRaisesRegex(RuntimeError,'ECHO stayed HIGH during startup'):
                sensor.setup_pins(trig=5,echo=6)
        self.assertFalse(backend.gpio.levels)
        self.assertIsNone(sensor.chip)
        self.assertIsNone(sensor.callback)

    def test_every_read_has_clean_low_high_low_trigger_and_preserves_echo_timing(self):
        clock = Clock()
        sensor, backend = self.configure(clock)
        self.inject_pulse(sensor,backend,clock,.001)
        with patch.object(module.time,'perf_counter',clock.counter), \
             patch.object(module.time,'sleep',clock.sleep), \
             patch.object(backend,'gpio_write',wraps=backend.gpio_write) as write:
            self.assertAlmostEqual(sensor.read_distance(),module.SOUND_SPEED*.001/2)
        self.assertEqual([call.args for call in write.call_args_list],[(0,17,0),(0,17,1),(0,17,0)])
        self.assertIn(module.TRIGGER_LOW,clock.sleeps)

    def test_actual_pulse_distance_survives_late_python_callbacks(self):
        for meters in (.02, .05, .2, .5, .8, 2):
            with self.subTest(meters=meters):
                clock=Clock();sensor,backend=self.configure(clock)
                self.inject_pulse(sensor,backend,clock,2*meters/module.SOUND_SPEED)
                with patch.object(module.time,'perf_counter',clock.counter),patch.object(module.time,'sleep',clock.sleep):
                    result=sensor.read_distance()
                self.assertAlmostEqual(result,meters,places=6)
                self.assertAlmostEqual(sensor.last_pulse,2*meters/module.SOUND_SPEED,places=8)
                self.assertEqual(backend.gpio.levels[17],0)

    def test_missing_rise_fall_and_stuck_high_are_distinguished(self):
        for mode,reason in [('missing','never rose'),('rise','never fell'),('stuck','already HIGH')]:
            with self.subTest(mode=mode):
                clock=Clock();sensor,backend=self.configure(clock)
                if mode=='stuck':backend.gpio.levels[27]=1
                if mode=='rise':
                    original=backend.gpio_write
                    def write(chip,pin,level):
                        original(chip,pin,level)
                        if level:sensor._on_echo(chip,27,1,1_000_000_000)
                    backend.gpio_write=write
                with patch.object(module,'CALLBACK_TIMEOUT',0),patch.object(module.time,'perf_counter',clock.counter):
                    self.assertIsNone(sensor.read_distance())
                self.assertIn(reason,sensor.last_error)

    def test_invalid_pulse_durations_are_rejected(self):
        for pulse in (0,-.001,.030):
            clock=Clock();sensor,backend=self.configure(clock)
            self.inject_pulse(sensor,backend,clock,pulse)
            with patch.object(module.time,'perf_counter',clock.counter):
                self.assertIsNone(sensor.read_distance())
            self.assertIn('invalid or too long',sensor.last_error)

    def test_ignores_fall_before_rise_duplicate_rise_and_unrelated_pin(self):
        sensor=module.HCSR04();sensor.echo=27;sensor._armed=True
        sensor._on_echo(0,27,0,1)
        sensor._on_echo(0,22,1,2)
        self.assertIsNone(sensor._rise_tick)
        sensor._on_echo(0,27,1,100)
        sensor._on_echo(0,27,1,200)
        sensor._on_echo(0,27,0,300)
        sensor._on_echo(0,27,0,400)
        self.assertEqual((sensor._rise_tick,sensor._fall_tick),(100,300))
        self.assertTrue(sensor._complete.is_set())

    def test_repeat_readings_wait_between_triggers(self):
        clock=Clock();sensor,backend=self.configure(clock)
        self.inject_pulse(sensor,backend,clock,.001,delay=0)
        with patch.object(module.time,'perf_counter',clock.counter),patch.object(module.time,'sleep',clock.sleep):
            sensor.read_distance();first=sensor.last_trigger
            sensor.read_distance()
        self.assertGreaterEqual(sensor.last_trigger-first,module.MIN_INTERVAL)

    def test_close_cancels_callback_and_only_releases_our_claims(self):
        clock=Clock();sensor,backend=self.configure(clock)
        backend.gpio.levels[12]=1  # Another component's output.
        sensor.close();sensor.close()
        self.assertEqual(backend.gpio.levels,{12:1})
        self.assertIsNone(backend.on_edge)

    def test_setup_failure_cleans_up_claimed_trigger(self):
        backend=DemoLGPIO(DemoGPIO());sensor=module.HCSR04()
        with patch.object(module,'import_module',return_value=backend), \
             patch.object(module,'open_header_chip',return_value=0), \
             patch.object(backend,'gpio_claim_alert',side_effect=RuntimeError('GPIO busy')):
            with self.assertRaisesRegex(RuntimeError,'GPIO busy'):sensor.setup_pins()
        self.assertFalse(backend.gpio.levels)
        self.assertIsNone(sensor.chip)

    def test_continuous_mode_reports_failure_and_repeats(self):
        sensor=module.HCSR04();sensor.last_error='Echo never rose'
        output=io.StringIO()
        with patch.object(sensor,'read_distance',return_value=None) as read, \
             patch.object(module.time,'sleep',side_effect=[None,KeyboardInterrupt]),contextlib.redirect_stdout(output):
            with self.assertRaises(KeyboardInterrupt):sensor.test_continuously()
        self.assertEqual(read.call_count,2)
        self.assertIn('lgpio kernel edge timestamps',output.getvalue())

    def test_cli_always_cleans_up_on_interrupt(self):
        with patch.object(module,'HCSR04') as cls, patch.object(sys,'argv',['HCSR04.py','--trig','17','--echo','27']),contextlib.redirect_stdout(io.StringIO()):
            cls.return_value.test_continuously.side_effect=KeyboardInterrupt
            module.main(trig=17,echo=27)
        cls.return_value.setup_pins.assert_called_once_with(trig=17,echo=27)
        cls.return_value.close.assert_called_once()

    def test_continuous_interval_must_not_be_too_short(self):
        for interval in [0,.01,float('nan')]:
            with self.assertRaises(ValueError):module.HCSR04().test_continuously(interval)

    def test_detects_header_by_label_not_fixed_chip_number(self):
        backend=Mock();backend.gpiochip_open.side_effect=[10,20]
        backend.gpio_get_chip_info.side_effect=[[0,32,'gpiochip0','gpio-brcmstb'],[0,54,'gpiochip4','pinctrl-rp1']]
        with patch.dict(module.os.environ,{},clear=True),patch.object(module.Path,'glob',return_value=[Path('/dev/gpiochip0'),Path('/dev/gpiochip4')]):
            self.assertEqual(module.open_header_chip(backend),20)
        backend.gpiochip_close.assert_called_once_with(10)

    def test_demo_still_uses_the_driver_without_real_gpio(self):
        from tests import demo
        def controller():
            sensor=module.HCSR04()
            try:
                sensor.setup_pins(trig=16,echo=27)
                self.assertEqual(sensor.read_distance(),.8)
            finally:sensor.close()
        with patch.object(demo.controller,'main',side_effect=controller),patch.object(module.time,'sleep'),contextlib.redirect_stdout(io.StringIO()):
            demo.main()
