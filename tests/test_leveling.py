"""Leveling gate, screen duration, live progress, and SPI cleanup."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
import main_backend as backend
import website


class Clock:
    def __init__(self): self.now = 0
    def monotonic(self): return self.now
    def sleep(self, seconds): self.now += seconds


class LevelingTests(unittest.TestCase):
    def run_leveling(self, readings, *, read_error=None):
        sensor, clock, updates = Mock(), Clock(), []
        sensor.read_acceleration.side_effect = read_error or iter(readings)
        settings = replace(main.SETTINGS, level_interval=1)
        with patch.object(backend, 'LIS3DH', return_value=sensor), \
             patch.object(backend, 'RGBLight'), \
             patch.object(backend, 'update_progress', side_effect=lambda *args, **kwargs:updates.append((args,kwargs))), \
             patch.object(backend.time, 'monotonic', clock.monotonic), \
             patch.object(backend.time, 'sleep', clock.sleep):
            session = backend.Session(settings)
            session.check_website = Mock()
            if read_error:
                with self.assertRaisesRegex(RuntimeError, 'Accelerometer operation failed'):
                    session.wait_for_level(settings)
            else:
                session.wait_for_level(settings)
        sensor.setup_pins.assert_called_once_with(cs=settings.accelerometer_cs)
        sensor.close.assert_called_once_with()
        return clock, sensor, updates

    def test_good_readings_still_show_leveling_for_three_seconds(self):
        clock, sensor, updates = self.run_leveling([(0,0,1)]*4)
        self.assertEqual(clock.now, 3)
        self.assertEqual(sensor.read_acceleration.call_count,4)
        self.assertEqual(updates[-1][1]['leveling']['elapsed_seconds'],3)
        self.assertEqual(updates[-1][0][1],'Teamaker is Leveled')

    def test_first_correct_reading_after_three_seconds_passes_without_stable_hold(self):
        readings=[(0,0,1),(0,0,1),(.4,0,1),(.4,0,1),(.4,0,1),(0,0,1)]
        clock, sensor, updates = self.run_leveling(readings)
        self.assertEqual(clock.now,5)
        self.assertEqual(sensor.read_acceleration.call_count,6)
        self.assertEqual(updates[-2][0][1],'Teamaker is not leveled')
        self.assertEqual(updates[-1][0][1],'Teamaker is Leveled')
        self.assertEqual(updates[-1][1]['leveling']['elapsed_seconds'],5)

    def test_axis_tolerance_is_inclusive_and_not_just_gravity_magnitude(self):
        _,_,updates=self.run_leveling([(.15,-.15,.85)]*4)
        self.assertTrue(updates[-1][1]['leveling']['leveled'])
        _,_,updates=self.run_leveling([(1,0,0),(.151,0,1),(0,0,1.151),(0,0,1)])
        samples=[kwargs['leveling'] for args,kwargs in updates][1:]
        self.assertEqual([s['leveled'] for s in samples],[False,False,False,True])

    def test_read_fault_closes_spi_instead_of_confirming_leveling(self):
        self.run_leveling([],read_error=OSError('SPI disconnected'))

    def test_invalid_reading_closes_spi(self):
        sensor=Mock()
        sensor.read_acceleration.return_value=(0,float('nan'),1)
        with patch.object(backend,'LIS3DH',return_value=sensor), patch.object(backend,'RGBLight'), \
             patch.object(backend,'update_progress'):
            session=backend.Session(main.SETTINGS)
            session.check_website=Mock()
            with self.assertRaisesRegex(ValueError,'invalid X/Y/Z'):
                session.wait_for_level(main.SETTINGS)
        sensor.close.assert_called_once()

    def test_live_payload_resets_after_leaving_leveling(self):
        data=dict(x=.1,y=-.02,z=1.02,leveled=True,elapsed_seconds=3,required_seconds=3)
        with patch.dict(website.PROGRESS,website.PROGRESS.copy(),clear=True):
            website.update_progress('leveling','Teamaker is Leveled',leveling=data)
            self.assertEqual(website.get_progress()['leveling'],data)
            website.update_progress('queued','Press the flashing RGB button')
            self.assertIsNone(website.get_progress()['leveling'])
