# Tests written with assistance from OpenAI ChatGPT (Codex).
import ast
import json
import importlib.util
from pathlib import Path
from queue import Queue
import sys
import types
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import website
spec = importlib.util.spec_from_file_location('tea_main', ROOT / 'main.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class OneOrder(Queue):
    def get(self, *args, **kwargs):
        if getattr(self, 'used', False): raise KeyboardInterrupt
        result = super().get(*args, **kwargs)
        self.used = True
        return result


class MainTests(unittest.TestCase):
    def run_sequence(self, demo, fail=False, selected_order=None, sensor_error=None, setup_error=None, missing_echo=False, interrupt=False):
        stages, events, devices = [], [], []
        begin_callbacks = []
        order = selected_order or {'beverage':'syrup2','sugar':50,'size':'large'}
        saved_order = Mock()
        saved_order.read_text.return_value = json.dumps(order)
        def start_site(on_order, stop_event, on_begin):
            begin_callbacks.append(on_begin)
            on_order(order)
            stop_event.wait(3)
        def report(stage, *args, **kwargs):
            stages.append(stage)
            if kwargs.get("section") == "intro":
                begin_callbacks[0]()
        class Device:
            def __init__(self):
                self.index = len(devices); devices.append(self)
            def setup_pins(self, **kwargs):
                if setup_error: raise setup_error
            def run(self, **kwargs):
                events.append(('valve',self.index,kwargs['duration']))
                if interrupt: raise KeyboardInterrupt
                if fail: raise OSError('Valve fault')
            def start(self, **kwargs): events.append(('dc','start'))
            def move(self, **kwargs): events.append(('stepper',kwargs['steps']))
            def stop(self): events.append(('dc','stop'))
            def close(self): events.append(('close',self.index))
        class Sensor:
            def setup_pins(self, **kwargs):
                if sensor_error: raise sensor_error
            def read_distance(self):
                if missing_echo: return None
                self.count = getattr(self, "count", 0) + 1
                return 0.8 if self.count == 1 else 0.1
            def close(self): pass
        modules = {name:types.SimpleNamespace(**{cls:Device}) for name,cls in
                   [('servo_motor','SolenoidValve'),('DC_motor','DCMotor'),('stepper_motor','StepperMotor')]}
        modules['HCSR04'] = types.SimpleNamespace(HCSR04=Sensor)
        modules['pins'] = types.SimpleNamespace(expander=lambda x:x)
        with patch.dict(sys.modules,modules), patch.multiple(app, HCSR04=Sensor, SolenoidValve=Device, DCMotor=Device, StepperMotor=Device, expander=lambda x:x), patch.object(app,'Queue',OneOrder), patch.object(app,'RESULTS',saved_order), \
             patch.object(app,'website_start',side_effect=start_site), \
             patch.object(app,'update_progress',side_effect=report), \
             patch('sys.platform','linux'), patch('sys.argv',['main.py','--demo'] if demo else ['main.py']), \
             patch('time.monotonic', side_effect=range(0,1000,11)), \
             patch('time.sleep') as sleep:
            with self.assertRaises(KeyboardInterrupt): app.main()
        saved_order.read_text.assert_called_once_with(encoding="utf-8")
        self.assertEqual(len(begin_callbacks), 1, "Website must start only once")
        return stages,events,sleep

    def test_missing_gpio_still_completes_demo_order(self):
        stages, events, _ = self.run_sequence(False, sensor_error=ModuleNotFoundError("RPi.GPIO"))
        self.assertIn("complete", stages)
        self.assertFalse(events, "No actuators should be initialized in demo mode")

    def test_sensor_runtime_error_still_completes_demo_order(self):
        stages, events, _ = self.run_sequence(False, sensor_error=RuntimeError("Cannot determine SOC peripheral base address"))
        self.assertIn("complete", stages)
        self.assertFalse(events)

    def test_disconnected_sensor_falls_back_after_timeout(self):
        stages, events, _ = self.run_sequence(False, missing_echo=True)
        self.assertIn("complete", stages)
        self.assertFalse(events)

    def test_missing_i2c_closes_partial_setup_then_simulates(self):
        stages, events, _ = self.run_sequence(False, setup_error=OSError("I2C board unavailable"))
        self.assertIn("complete", stages)
        self.assertEqual(events, [("close", 0)])

    def test_main_has_no_helpers(self):
        tree = ast.parse((ROOT/'main.py').read_text())
        self.assertEqual([n.name for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)],['main'])


    def test_demo_sequence_and_timings(self):
        stages,events,sleep = self.run_sequence(True)
        self.assertEqual(stages,['idle','idle','ready','ready','queued','water','syrup2','sugar','stirring','complete','idle','ready','ready'])
        self.assertEqual([c.args[0] for c in sleep.call_args_list],[3,8,2,1,3,6,3])
        self.assertFalse(events)

    def test_hardware_order_and_cleanup(self):
        stages,events,_ = self.run_sequence(False)
        self.assertEqual(events[:6],[('valve',0,8),('valve',2,2),('valve',3,1),
                                     ('dc','start'),('stepper',200),('dc','stop')])
        self.assertEqual(events[-6:],[('close',i) for i in [5,4,3,2,1,0]])
        self.assertIn('complete', stages)

    def test_plain_water_skips_both_syrups_and_zero_sugar(self):
        stages, events, _ = self.run_sequence(False, selected_order={"beverage":"water","sugar":0,"size":"small"})
        self.assertEqual([event for event in events if event[0] == "valve"], [("valve",0,4)])
        self.assertNotIn("sugar", stages)

    def test_syrup1_uses_its_own_valve(self):
        _, events, _ = self.run_sequence(False, selected_order={"beverage":"syrup1","sugar":25,"size":"medium"})
        self.assertEqual([event for event in events if event[0] == "valve"],
                         [("valve",0,6),("valve",1,1.5),("valve",3,0.375)])

    def test_quit_during_dispensing_closes_all_devices(self):
        stages, events, _ = self.run_sequence(False, interrupt=True)
        self.assertNotIn('complete', stages)
        self.assertEqual(events[-6:], [('close', i) for i in [5,4,3,2,1,0]])

    def test_fault_closes_all_devices(self):
        stages,events,_ = self.run_sequence(False,True)
        self.assertIn('error', stages)
        self.assertEqual(events[-6:],[('close',i) for i in [5,4,3,2,1,0]])


if __name__ == '__main__': unittest.main()
