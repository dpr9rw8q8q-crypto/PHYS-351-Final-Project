"""Validate touchscreen settings and exercise real drivers without hardware."""
from contextlib import ExitStack
import json
from pathlib import Path
import signal
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools import component_test as tester
from tools.demo_hardware import DemoGPIO, DemoExpander, DemoLGPIO


def settings(kind, source='gpio'):
    defaults={'valve':[21],'dc':[12],'stepper':[4,22,13,19,26], 'distance':[16,27],
              'rgb':[6,16,20], 'acceleration':[], 'io':[0]}
    return {'component':kind,'seconds':1,'pins':{name:{'type':source,'number':number,'address':88}
        for name,number in zip(tester.PIN_FIELDS[kind],defaults[kind])}}


class ComponentTesterTests(unittest.TestCase):
    def test_bad_pin_duration_duplicate_and_expander_pwm_rejected(self):
        cases=[]
        d=settings('valve');d['pins']['pin']['number']=40;cases.append(d)
        d=settings('valve');d['seconds']=float('nan');cases.append(d)
        d=settings('valve');d['seconds']=100;cases.append(d)
        d=settings('distance');d['pins']['echo']=d['pins']['trig'].copy();cases.append(d)
        d=settings('distance','expander');cases.append(d)
        d=settings('dc','expander');cases.append(d)
        cases.append({'component':[]})
        for data in cases:
            with self.subTest(data=data),self.assertRaises(ValueError):tester.validate(data)

    def test_duration_accepts_99_seconds(self):
        data=settings('valve');data['seconds']=99
        self.assertEqual(tester.validate(data)['seconds'],99)

    def test_expander_address_and_i2c_conflict(self):
        d=settings('stepper')
        d['pins']['a1']={'type':'expander','number':0,'address':90}
        d['pins']['a2']['number']=2
        with self.assertRaisesRegex(ValueError,'reserved for I2C'):tester.validate(d)
        d['pins']['a2']['number']=22
        self.assertEqual(tester.validate(d)['pins']['a1']['address'],90)

    def test_all_component_workers_use_drivers_and_close_outputs(self):
        acceleration=Mock()
        acceleration.read_acceleration.return_value=(1,2,3)
        for kind in tester.COMPONENTS:
            with self.subTest(component=kind),ExitStack() as stack:
                gpio,board=DemoGPIO(),DemoExpander()
                stack.enter_context(patch('components.pins.pi_gpio',return_value=gpio))
                stack.enter_context(patch('components.DC_motor.pi_gpio',return_value=gpio))
                stack.enter_context(patch('components.pins._board',return_value=board))
                stack.enter_context(patch('components.HCSR04.import_module',return_value=DemoLGPIO(gpio)))
                stack.enter_context(patch('components.HCSR04.open_header_chip',return_value=0))
                stack.enter_context(patch('components.HCSR04.HCSR04.read_distance',return_value=.25))
                stack.enter_context(patch.dict(sys.modules,{'components.LIS3DH':types.SimpleNamespace(LIS3DH=lambda:acceleration)}))
                stack.enter_context(patch('time.sleep'))
                stack.enter_context(patch('time.monotonic',side_effect=range(1000)))
                for module in ('components.servo_motor','components.DC_motor','components.stepper_motor'):
                    stack.enter_context(patch(module+'.sleep'))
                d=settings(kind)
                if kind in ('distance','rgb','acceleration','io'):d['seconds']=3
                tester.run_test(tester.validate(d))
                self.assertFalse(gpio.levels)
                if kind=='acceleration':acceleration.close.assert_called_once()

    def test_expander_valve_returns_low_even_when_stopped(self):
        board=DemoExpander()
        d=settings('valve');d['pins']['pin']={'type':'expander','number':2,'address':88}
        with patch('components.pins._board',return_value=board),patch('components.servo_motor.sleep',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):tester.run_test(tester.validate(d))
        self.assertFalse(board.get_pin(2).value)

    def test_rgb_partial_setup_is_cleaned(self):
        from components.RGB import RGBLight
        from components import pins
        gpio=DemoGPIO()
        original=pins.Pin.__init__
        def init(pin, assignment, **kwargs):
            if assignment==16:raise OSError('GPIO busy')
            original(pin,assignment,**kwargs)
        device=RGBLight()
        with patch('components.pins.pi_gpio',return_value=gpio),patch.object(pins.Pin,'__init__',init):
            with self.assertRaises(OSError):device.setup_pins()
            device.close()
        self.assertEqual(gpio.levels,{})

    def test_manager_spawns_isolated_worker_rejects_overlap_and_sends_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager=tester.TestManager(Path(tmp)/'result.log')
            process=Mock();process.poll.return_value=None
            with patch.object(tester.subprocess,'Popen',return_value=process) as popen:
                manager.start(settings('valve'))
                command=popen.call_args.args[0]
                self.assertEqual(command[1:5],['-u','-m','tools.component_test','--worker'])
                self.assertEqual(json.loads(command[-1])['component'],'valve')
                with self.assertRaisesRegex(ValueError,'still running'):manager.start(settings('dc'))
                manager.stop();manager.stop()
            process.send_signal.assert_called_once_with(signal.SIGINT)
            process.poll.return_value=0
            self.assertFalse(manager.status()['running'])
