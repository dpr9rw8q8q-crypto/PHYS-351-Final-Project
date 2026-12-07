"""Comp Test displays the real accelerometer main() output without another loop."""
from pathlib import Path
import json
import subprocess
import time
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools import component_test as tester


class LiveAccelerometerTests(unittest.TestCase):
    def test_status_uses_latest_complete_sample_while_component_is_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            log=Path(tmp)/'test.log'
            log.write_text('X: +0.123 g | Y: -0.456 g | Z: +0.999 g\nX: +0.010 g | Y: +0.020 g | Z: +1.030 g\nX: +0.0')
            manager=tester.TestManager(log)
            manager.selection=tester.validate(tester.component_defaults()['acceleration'])
            manager.process=Mock()
            manager.process.poll.return_value=None
            state=manager.status()
            self.assertTrue(state['running'])
            self.assertEqual(state['acceleration'],dict(x=.01,y=.02,z=1.03))
            manager.stop()
            manager.process.send_signal.assert_called_once_with(tester.signal.SIGINT)

    def test_no_reading_is_reported_before_first_complete_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            log=Path(tmp)/'test.log';log.write_text('Starting sensor…\n')
            manager=tester.TestManager(log)
            manager.selection=tester.validate(tester.component_defaults()['acceleration'])
            manager.process=Mock();manager.process.poll.return_value=None
            self.assertIsNone(manager.status()['acceleration'])

    def test_real_component_main_runs_until_stop_and_cleans_up(self):
        script = """
import json,sys
from unittest.mock import patch
from components import LIS3DH_SPI
from tools import component_test as tester
class Sensor:
    def setup_pins(self, **kwargs): pass
    def read_acceleration(self): return .01, -.02, 1.03
    def close(self): print('SPI_CLOSED',flush=True)
with patch.object(LIS3DH_SPI,'LIS3DH',Sensor):
    tester.run_test(tester.validate(json.loads(sys.argv[1])))
"""
        data=tester.component_defaults()['acceleration']
        with tempfile.TemporaryDirectory() as tmp:
            log=Path(tmp)/'worker.log'
            with log.open('w') as output:
                process=subprocess.Popen([sys.executable,'-u','-c',script,json.dumps(data)],
                                         cwd=tester.ROOT,stdout=output,stderr=subprocess.STDOUT)
            manager=tester.TestManager(log);manager.process=process
            try:
                deadline=time.monotonic()+5
                while 'X: +0.010 g' not in log.read_text() and time.monotonic()<deadline:
                    time.sleep(.01)
                self.assertIn('X: +0.010 g | Y: -0.020 g | Z: +1.030 g',log.read_text())
                self.assertIsNone(process.poll())
                manager.stop()
                self.assertEqual(process.wait(timeout=5),0)
                self.assertIn('SPI_CLOSED',log.read_text())
            finally:
                if process.poll() is None:
                    process.kill();process.wait(timeout=5)
