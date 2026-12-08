"""Exercise one shared order sequence with real drivers in demo and named failures."""
import ast
from itertools import cycle
from contextlib import ExitStack
import json
from pathlib import Path
from queue import Queue
import sys
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import main as entry
import main_backend as app
from tests import demo
from tools.demo_hardware import DemoGPIO, DemoExpander


class OneOrder(Queue):
    def get(self, *args, **kwargs):
        if getattr(self, 'used', False):
            raise KeyboardInterrupt
        self.used = True
        return super().get(*args, **kwargs)


class MainTests(unittest.TestCase):
    def run_sequence(self, simulated=False, order=None, sensor_error=None,
                     setup_failure=None, run_failure=None, interrupted=False, missing_echo=False, cleanup_failure=None, near_distance=.1):
        stages, events, devices = [], [], []
        callbacks = []
        order = order or {'beverage':'syrup2','sugar':50,'size':'large'}
        saved = Mock()
        saved.read_text.return_value = json.dumps(order)
        gpio, board = DemoGPIO(), DemoExpander()

        def site(on_order, stop_event, on_begin):
            callbacks.append(on_begin)
            on_order(order)
            stop_event.wait(3)

        def report(stage, *args, **settings):
            stages.append((stage, args, settings))
            if settings.get('section') == 'intro':
                callbacks[0]()

        class Device:
            def __init__(self):
                self.index = len(devices)
                devices.append(self)
            def setup_pins(self, **settings):
                self.is_dc = settings.get('pin') == entry.SETTINGS.dc_pin
                events.append(('setup', self.index))
                if self.index == setup_failure:
                    raise OSError('GPIO busy')
            def run(self, **settings):
                events.append(('dc','run',settings['duration']) if self.is_dc else ('valve', self.index, settings['duration']))
                if interrupted:
                    raise KeyboardInterrupt
                if self.index == run_failure:
                    raise OSError('Output failed')
            def move_to(self, angle):
                events.append(('servo',self.index,angle))
                if self.index == run_failure:
                    raise OSError('Servo failed')
            def start(self, **settings):
                events.append(('dc', 'start'))
                if self.index == run_failure:
                    raise OSError('Output failed')
            def move(self, **settings):
                events.append(('stepper', settings['steps']))
                if self.index == run_failure:
                    raise OSError('Output failed')
            def stop(self): events.append(('dc','stop'))
            def close(self):
                events.append(('close',self.index))
                if self.index == cleanup_failure:
                    raise OSError('Cleanup fault')

        class Sensor:
            def setup_pins(self, **settings):
                if sensor_error:
                    raise sensor_error
            def read_distance(self):
                if missing_echo:
                    return None
                self.count = getattr(self, 'count', 0) + 1
                return .8 if self.count == 1 else near_distance
            def close(self): pass

        expected_error = RuntimeError if sensor_error or missing_echo or setup_failure is not None or run_failure is not None or cleanup_failure is not None else KeyboardInterrupt
        with ExitStack() as stack:
            accelerometer = Mock()
            accelerometer.read_acceleration.return_value = (0.0, 0.0, 1.0)
            stack.enter_context(patch.object(app,'LIS3DH',return_value=accelerometer))
            stack.enter_context(patch.object(app,'Queue',OneOrder))
            stack.enter_context(patch.object(app,'RESULTS',saved))
            stack.enter_context(patch.object(app,'website_start',side_effect=site))
            stack.enter_context(patch.object(app,'update_progress',side_effect=report))
            stack.enter_context(patch('website.update_progress',side_effect=report))
            stack.enter_context(patch('time.monotonic',side_effect=range(0,10000,11)))
            sleep = stack.enter_context(patch('time.sleep'))
            if simulated:
                for module in ('components.valve','components.servo','components.DC_motor','components.stepper_motor'):
                    stack.enter_context(patch(module+'.sleep',sleep))
                original_import = __import__
                def guarded_import(name, *args, **settings):
                    if name.split('.')[0] in {'RPi','lgpio','board','adafruit_aw9523'}:
                        raise AssertionError('Demo attempted a real hardware import: '+name)
                    return original_import(name, *args, **settings)
                stack.enter_context(patch('builtins.__import__', side_effect=guarded_import))
                stack.enter_context(patch.object(demo,'DemoGPIO',return_value=gpio))
                stack.enter_context(patch.object(demo,'DemoExpander',return_value=board))
                stack.enter_context(patch.object(demo,'update_progress',side_effect=report))
            else:
                rgb = Mock()
                rgb.is_pressed.side_effect = cycle((False, True, True, True))
                stack.enter_context(patch.object(app, 'RGBLight', return_value=rgb))
                stack.enter_context(patch.multiple(app,HCSR04=Sensor,SolenoidValve=Device,
                    DCMotor=Device,StepperMotor=Device,Servo=Device))
            with self.assertRaises(expected_error) as raised:
                (demo.main if simulated else entry.main)()
        self.assertEqual(len(callbacks),1)
        if sensor_error or missing_echo:
            saved.read_text.assert_not_called()
        else:
            saved.read_text.assert_called_once_with(encoding='utf-8')
        return stages,events,sleep,gpio,board,raised.exception

    def test_main_keeps_one_flat_main_and_no_simulation_switch(self):
        tree = ast.parse((ROOT/'main.py').read_text())
        self.assertEqual([n.name for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)],['main'])
        self.assertNotIn('demo', (ROOT/'main.py').read_text().lower())

    def test_demo_executes_real_main_and_component_drivers(self):
        stages,_,sleep,gpio,board,_ = self.run_sequence(simulated=True)
        self.assertEqual([stage[0] for stage in stages],
            ['idle','idle','ready','ready','leveling','leveling','queued','queued','water','syrup2','stirring','stirring','stirring','complete','idle','ready','ready','error'])
        # Both actual driver moves emit the configured count with two waits per pulse.
        half_period = entry.SETTINGS.conveyor_seconds/entry.SETTINGS.conveyor_steps/2
        self.assertEqual(sum(call.args == (half_period,) for call in sleep.call_args_list),
                         4*entry.SETTINGS.conveyor_steps)
        self.assertTrue(any(call.args == (entry.SETTINGS.water_seconds['large'],) for call in sleep.call_args_list))
        self.assertEqual(gpio.levels,{})
        self.assertEqual(len(board.pins),10)
        self.assertTrue(all(not board.get_pin(n).value for n in (5,7,entry.SETTINGS.stepper_step.number,entry.SETTINGS.stepper_dir.number,entry.SETTINGS.stepper_sleep.number)))
        self.assertTrue(all(board.get_pin(n).value for n in (1,2,3,entry.SETTINGS.stepper_enable.number)))
        self.assertTrue(all(settings.get('demo') for stage,_,settings in stages if stage != 'water' and stage != 'syrup2' and stage != 'sugar'))
        complete = next(args[0] for stage,args,_ in stages if stage == 'complete')
        self.assertIn('No drink was dispensed',complete)

    def test_hand_at_twenty_or_fifty_cm_starts_order(self):
        for meters in (.2,.5):
            with self.subTest(meters=meters):
                stages,*_ = self.run_sequence(near_distance=meters)
                self.assertIn('complete',[stage[0] for stage in stages])

    def test_hardware_order_and_cleanup(self):
        stages,events,*_ = self.run_sequence()
        self.assertEqual(events, [
            ('setup',0), ('valve',0,entry.SETTINGS.water_seconds['large']), ('close',0),
            ('setup',1), ('valve',1,entry.SETTINGS.syrup_seconds['syrup2']*.5), ('close',1),
            ('setup',2), ('stepper',entry.SETTINGS.conveyor_steps), ('close',2),
            ('setup',3), ('servo',3,entry.SETTINGS.servo_stir_angle), ('setup',4), ('dc','run',entry.SETTINGS.stir_seconds), ('close',4), ('close',3),
            ('setup',5), ('stepper',entry.SETTINGS.conveyor_steps), ('close',5),
        ])
        self.assertIn('complete',[stage[0] for stage in stages])

    def test_plain_water_skips_syrups_and_sugar(self):
        stages,events,*_ = self.run_sequence(order={'beverage':'water','sugar':0,'size':'small'})
        self.assertEqual([event for event in events if event[0]=='valve'],[('valve',0,entry.SETTINGS.water_seconds['small'])])
        self.assertNotIn('sugar',[stage[0] for stage in stages])

    def test_syrup1_timing(self):
        _,events,*_ = self.run_sequence(order={'beverage':'syrup1','sugar':25,'size':'medium'})
        self.assertEqual([event for event in events if event[0]=='valve'],[('valve',0,entry.SETTINGS.water_seconds['medium']),('valve',1,entry.SETTINGS.syrup_seconds['syrup1']*.25)])

    def test_each_component_setup_failure_names_component_and_closes_partial_setup(self):
        cases = [(0,'Water valve','syrup2'), (1,'Syrup 1 valve','syrup1'),
                 (1,'Syrup 2 valve','syrup2'), (2,'Conveyor stepper','syrup2'),
                 (3,'Stirrer lift servo','syrup2'), (4,'DC stirrer','syrup2')]
        for index, name, beverage in cases:
            with self.subTest(component=name):
                order = dict(beverage=beverage, size='large', sugar=50)
                stages,events,_,_,_,error = self.run_sequence(setup_failure=index, order=order)
                self.assertIn(name+' setup failed',str(error))
                expected = list(range(index+1)) if index < 4 else [0,1,2,4,3]
                self.assertEqual([e[1] for e in events if e[0]=='close'], expected)
                self.assertEqual([e[1] for e in events if e[0]=='setup'], list(range(index+1)))
                self.assertNotIn('complete',[stage[0] for stage in stages])

    def test_each_running_component_error_names_component_and_stops(self):
        cases = [(0,'Water valve','syrup2'), (1,'Syrup 1 valve','syrup1'),
                 (1,'Syrup 2 valve','syrup2'), (2,'Conveyor stepper','syrup2'),
                 (3,'Stirrer lift servo','syrup2'), (4,'DC stirrer','syrup2')]
        for index, name, beverage in cases:
            with self.subTest(component=name):
                order = dict(beverage=beverage, size='large', sugar=50)
                stages,events,_,_,_,error = self.run_sequence(order=order,run_failure=index)
                self.assertIn(name+' operation failed',str(error))
                expected = list(range(index+1)) if index < 4 else [0,1,2,4,3]
                self.assertEqual([e[1] for e in events if e[0]=='close'], expected)
                self.assertNotIn('complete',[stage[0] for stage in stages])
                self.assertIn(name,next(args[0] for stage,args,_ in stages if stage=='error'))

    def test_sensor_error_names_pins_and_stops(self):
        for error in (ModuleNotFoundError('RPi.GPIO'),RuntimeError('GPIO busy')):
            with self.subTest(error=error):
                stages,events,_,_,_,raised = self.run_sequence(sensor_error=error)
                self.assertRegex(str(raised), r'Customer sensor \(TRIG BCM \d+, ECHO BCM \d+\) failed:')
                self.assertFalse(events)
                self.assertEqual(stages[-1][0],'error')

    def test_sensor_timeout_stops(self):
        *_,error = self.run_sequence(missing_echo=True)
        self.assertIn('no valid echoes',str(error))

    def test_quit_during_dispensing_closes_outputs(self):
        stages,events,*_ = self.run_sequence(interrupted=True)
        self.assertEqual(events, [('setup',0), ('valve',0,entry.SETTINGS.water_seconds['large']), ('close',0)])
        self.assertNotIn('complete',[stage[0] for stage in stages])

    def test_cleanup_failure_still_closes_other_devices_and_prevents_completion(self):
        stages, events, _, _, _, error = self.run_sequence(cleanup_failure=4)
        self.assertIn('DC stirrer cleanup failed', str(error))
        self.assertEqual([e[1] for e in events if e[0]=='close'], [0,1,2,4,3])
        self.assertNotIn('complete', [stage[0] for stage in stages])

    def test_cleanup_failure_preserves_original_operation_error(self):
        _, events, _, _, _, error = self.run_sequence(run_failure=0, cleanup_failure=0)
        self.assertIn('Water valve operation failed', str(error))
        self.assertEqual(events, [('setup',0), ('valve',0,entry.SETTINGS.water_seconds['large']), ('close',0)])
