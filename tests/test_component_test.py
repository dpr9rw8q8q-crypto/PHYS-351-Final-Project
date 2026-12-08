"""Validate touchscreen settings and exercise real drivers without hardware."""
from contextlib import ExitStack
import json
from pathlib import Path
import signal
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
# Import before patch.dict(sys.modules): restoring that dictionary must not
# discard newly imported drivers while leaving stale package attributes.
from components import valve, DC_motor, stepper_motor
from tools import component_test as tester
from tools.demo_hardware import DemoGPIO, DemoExpander, DemoLGPIO


def settings(kind, source='gpio'):
    defaults={'servo':[13],'valve':[21],'dc':[12],'stepper':[4,22,13,26], 'distance':[16,27],
              'rgb':[6,16,20], 'acceleration':[23], 'io':[0], 'valves':[5,6,7]}
    return {'component':kind,'seconds':1,'active_high':True,'pins':{name:{'type':source,'number':number,'address':88}
        for name,number in zip(tester.PIN_FIELDS[kind],defaults[kind])}}


class ComponentTesterTests(unittest.TestCase):
    def test_bad_pin_duration_duplicate_and_expander_pwm_rejected(self):
        cases=[]
        d=settings('valve');d['pins']['pin']['number']=40;cases.append(d)
        d=settings('valve');d['seconds']=float('nan');cases.append(d)
        d=settings('valve');d['seconds']=-1;cases.append(d)
        d=settings('distance');d['pins']['echo']=d['pins']['trig'].copy();cases.append(d)
        d=settings('distance','expander');cases.append(d)
        d=settings('dc','expander');cases.append(d)
        cases.append({'component':[]})
        for data in cases:
            with self.subTest(data=data),self.assertRaises(ValueError):tester.validate(data)

    def test_valve_durations_accept_zero_fractions_and_values_above_99(self):
        for seconds in (0,.001,.25,99,100,300,3600.5):
            with self.subTest(seconds=seconds):
                data=settings('valve');data['seconds']=seconds
                self.assertEqual(tester.validate(data)['seconds'],seconds)
                module=Mock(__name__='components.valve')
                with patch.object(tester,'import_module',return_value=module):
                    tester.run_test(tester.validate(data))
                module.main.assert_called_once_with(pin=21,duration=seconds)

    def test_calibration_durations_accept_long_values_and_reject_nonfinite_or_negative(self):
        defaults=tester.component_defaults()['valves']
        for field in ('water_seconds','syrup1_seconds','syrup2_seconds'):
            for seconds in (0,.001,120,3600.5):
                with self.subTest(field=field,seconds=seconds):
                    self.assertEqual(tester.validate(dict(defaults,**{field:seconds}))[field],seconds)
            for seconds in (-1,float('nan'),float('inf'),True,'100'):
                with self.subTest(field=field,seconds=seconds),self.assertRaises(ValueError):
                    tester.validate(dict(defaults,**{field:seconds}))
        for seconds in (-1,float('nan'),float('inf'),True):
            with self.assertRaises(ValueError):
                tester.validate(dict(settings('valve'),seconds=seconds))
        for kind in ('dc','stepper','servo','io'):
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                tester.validate(dict(settings(kind),seconds=100))

    def test_expander_address_and_i2c_conflict(self):
        d=settings('stepper')
        d['pins']['step']={'type':'expander','number':0,'address':88}
        d['pins']['direction']['number']=2
        with self.assertRaisesRegex(ValueError,'reserved for I2C'):tester.validate(d)
        d['pins']['direction']['number']=22
        self.assertEqual(tester.validate(d)['pins']['step']['address'],88)

    def test_all_component_workers_use_drivers_and_close_outputs(self):
        acceleration=Mock()
        acceleration.read_acceleration.return_value=(1,2,3)
        for kind in tester.COMPONENTS:
            with self.subTest(component=kind),ExitStack() as stack:
                gpio,board=DemoGPIO(),DemoExpander()
                stack.enter_context(patch('components.pins.pi_gpio',return_value=gpio))
                stack.enter_context(patch('components.DC_motor.pi_gpio',return_value=gpio))
                stack.enter_context(patch('components.servo.pi_gpio',return_value=gpio))
                stack.enter_context(patch('components.pins._board',return_value=board))
                stack.enter_context(patch('components.HCSR04.import_module',return_value=DemoLGPIO(gpio)))
                stack.enter_context(patch('components.HCSR04.open_header_chip',return_value=0))
                def read_distance(sensor):
                    sensor.last_pulse=.0015
                    return .25
                stack.enter_context(patch('components.HCSR04.HCSR04.read_distance',autospec=True,side_effect=read_distance))
                stack.enter_context(patch('components.LIS3DH_SPI.LIS3DH',return_value=acceleration))
                interrupt = KeyboardInterrupt if kind in ('rgb','distance','acceleration') else None
                stack.enter_context(patch('time.sleep',side_effect=interrupt))
                stack.enter_context(patch('components.RGB.sleep',side_effect=interrupt))
                for module in ('components.valve','components.servo','components.DC_motor','components.stepper_motor'):
                    stack.enter_context(patch(module+'.sleep'))
                d=settings(kind)
                if kind in ('distance','rgb','acceleration','io'):d['seconds']=3
                tester.run_test(tester.validate(d))
                self.assertFalse(gpio.levels)
                if kind=='acceleration':acceleration.close.assert_called_once()

    def test_expander_valve_returns_low_even_when_stopped(self):
        board=DemoExpander()
        d=settings('valve');d['pins']['pin']={'type':'expander','number':2,'address':88}
        with patch('components.pins._board',return_value=board),patch('components.valve.sleep',side_effect=KeyboardInterrupt):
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
            with self.assertRaises(OSError):device.setup_pins(red=6,green=16,blue=20,button=None)
            device.close()
        self.assertEqual(gpio.levels,{})

    def test_manager_spawns_isolated_worker_rejects_overlap_and_sends_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager=tester.TestManager(Path(tmp)/'result.log')
            process=Mock();process.poll.return_value=None
            with patch.object(tester.subprocess,'Popen',return_value=process) as popen, patch('components.pins.Pin'):
                manager.prepare(settings('valve'))
                manager.start(settings('valve'))
                command=popen.call_args.args[0]
                self.assertEqual(command[1:5],['-u','-m','tools.component_test','--worker'])
                self.assertEqual(json.loads(command[-1])['component'],'valve')
                with self.assertRaisesRegex(ValueError,'still running'):manager.start(settings('dc'))
                manager.stop();manager.stop()
            process.send_signal.assert_called_once_with(signal.SIGINT)
            process.poll.return_value=0
            with patch('components.pins.Pin'):
                self.assertFalse(manager.status()['running'])
                manager.close()


class IdleOutputTests(unittest.TestCase):
    def test_menu_claims_outputs_inactive_on_both_boards_and_releases_on_back(self):
        for kind in tester.COMPONENTS:
            for source in ('gpio', 'expander'):
                if kind in ('distance','acceleration','servo') and source=='expander':
                    continue
                with self.subTest(kind=kind, source=source):
                    data=settings(kind)
                    if source=='expander':
                        for number, pin in enumerate(data['pins'].values()):
                            pin.update(type=source, number=number)
                    manager=tester.TestManager()
                    with patch('components.pins.Pin') as pin_class:
                        manager.prepare(data)
                        expected=0 if kind=='acceleration' else 1 if kind=='distance' else len(tester.PIN_FIELDS[kind])
                        self.assertEqual(sum(call.kwargs.get('output') for call in pin_class.call_args_list), expected)
                        for call in pin_class.call_args_list:
                            inactive = kind=='stepper' and call.args[0]==tester.pin_assignment(data['pins']['enable'])
                            self.assertEqual(call.kwargs, {'output':True,'initial':inactive} if call.kwargs['output'] else {'output':False})
                        pin_class.return_value.write.assert_not_called() if not expected else pin_class.return_value.write.assert_called_with(False)
                        self.assertTrue(manager.status()['prepared'])
                        manager.release()
                        self.assertFalse(manager.status()['prepared'])
                        self.assertEqual(manager.idle_pins,{})
                        if expected:
                            pin_class.return_value.close.assert_called_with(value=False)

    def test_read_mode_and_optional_button_are_never_driven(self):
        data=settings('io');data['mode']='read'
        manager=tester.TestManager()
        with patch('components.pins.Pin') as pin_class:
            manager.prepare(data)
            pin_class.assert_called_once_with(0,output=False)
            pin_class.return_value.write.assert_not_called()
            manager.release()
            pin_class.reset_mock()
            data=settings('rgb');data['button']=True
            data['pins']['button']={'type':'gpio','number':5}
            manager.prepare(data)
            self.assertEqual([call.args[0] for call in pin_class.call_args_list],[6,16,20,5])
            self.assertEqual(pin_class.call_args_list[-1].kwargs,{'output':False})
            manager.release()

    def test_same_pins_remain_claimed_across_settings_edits(self):
        manager=tester.TestManager();data=settings('valve')
        with patch('components.pins.Pin') as pin_class:
            manager.prepare(data)
            data['seconds']=2
            manager.prepare(data)
            pin_class.assert_called_once_with(21,output=True,initial=False)
            pin_class.return_value.close.assert_not_called()
            data['pins']['pin']['number']=22
            manager.prepare(data)
            self.assertEqual(pin_class.call_count,2)
            pin_class.return_value.close.assert_called_once_with(value=False)
            manager.release()

    def test_run_releases_idle_then_reclaims_low_after_completion_stop_or_error(self):
        for code, stopping in ((0,False),(0,True),(1,False)):
            with self.subTest(code=code,stopping=stopping), tempfile.TemporaryDirectory() as tmp:
                manager=tester.TestManager(Path(tmp)/'test.log')
                data=settings('io')
                process=Mock();process.poll.return_value=None
                with patch('components.pins.Pin') as pin_class, patch.object(tester.subprocess,'Popen',return_value=process):
                    manager.prepare(data)
                    manager.start(data)
                    pin_class.return_value.close.assert_called_once_with(value=False)
                    self.assertEqual(manager.idle_pins,{})
                    with self.assertRaisesRegex(ValueError,'still running'):
                        manager.prepare(settings('valve'))
                    if stopping:manager.stop()
                    process.poll.return_value=code
                    state=manager.status()
                    self.assertFalse(state['running'])
                    self.assertTrue(state['prepared'])
                    self.assertIn('outputs LOW',state['status'])
                    self.assertEqual(pin_class.call_count,2)
                    pin_class.return_value.write.assert_called_with(False)
                    manager.close()

    def test_partial_preparation_failure_cleans_up_and_blocks_run(self):
        manager=tester.TestManager();data=settings('stepper')
        pin=Mock()
        with patch('components.pins.Pin',side_effect=[pin,OSError('GPIO busy')]):
            with self.assertRaisesRegex(RuntimeError,'Cannot hold selected outputs inactive'):
                manager.prepare(data)
        pin.close.assert_called_once_with(value=False)
        self.assertFalse(manager.status()['prepared'])
        with self.assertRaisesRegex(ValueError,'Prepare'):
            manager.start(data)
        manager.close()

    def test_expander_channels_idle_low_then_high_only_during_run(self):
        for source in ('gpio','expander'):
            for number in range(16):
                gpio,board=DemoGPIO(),DemoExpander()
                data=settings('io');data['pins']['pin'].update(type=source,number=number)
                manager=tester.TestManager()
                def level():
                    return bool(gpio.levels[number]) if source=='gpio' else board.get_pin(number).value
                with self.subTest(source=source,number=number), patch('components.pins.pi_gpio',return_value=gpio), patch('components.pins._board',return_value=board):
                    manager.prepare(data)
                    self.assertFalse(level())
                    # This is the same ownership handoff used by start(), with
                    # the worker run inline so its physical output is observable.
                    manager._release_idle()
                    with patch.object(time,'sleep',side_effect=lambda seconds:self.assertTrue(level())):
                        tester.run_test(tester.validate(data))
                    manager.restore_pending=True
                    self.assertTrue(manager.status()['prepared'])
                    self.assertFalse(level())
                    manager.release()

    def test_prepare_allows_expander_dc_menu_before_duty_is_chosen(self):
        data=settings('dc','expander')
        with patch('components.pins.Pin'):
            manager=tester.TestManager();manager.prepare(data)
            self.assertTrue(manager.status()['prepared'])
            with self.assertRaisesRegex(ValueError,'0% or 100%'):
                manager.start(data)
            manager.release()

    def test_direct_rgb_menu_and_cleanup_preserve_high_off_level(self):
        board=DemoExpander()
        data=settings('rgb')
        data.update(active_high=False,button=True)
        data['pins']={name:{'type':'expander','number':number,'address':88} for name,number in [('red',1),('green',2),('blue',3),('button',4)]}
        manager=tester.TestManager()
        with patch('components.pins._board',return_value=board):
            manager.prepare(data)
            self.assertTrue(all(board.get_pin(n).value for n in (1,2,3)))
            self.assertIn('HIGH (off)',manager.status()['status'])
            # Reclaim after a test that has activated the selected LED.
            manager._release_idle()
            board.get_pin(2).value=False
            manager.restore_pending=True
            manager.status()
            self.assertTrue(all(board.get_pin(n).value for n in (1,2,3)))
            manager.release()
            self.assertTrue(all(board.get_pin(n).value for n in (1,2,3)))


class SharedComponentTests(unittest.TestCase):
    def test_menu_defaults_follow_component_constants_without_hardware(self):
        from components import RGB, HCSR04
        with patch.object(RGB,'RGB_RED_PIN',tester.expander(7)), patch.object(RGB,'RGB_IDLE_COLOR','cyan'), patch('components.pins._board',side_effect=AssertionError('no hardware')):
            defaults=tester.component_defaults()
        self.assertEqual(defaults['rgb']['pins']['red'],{'type':'expander','number':7,'address':0x58})
        self.assertEqual(defaults['rgb']['color'],'cyan')
        self.assertEqual(defaults['rgb']['pressed_color'],RGB.RGB_PRESSED_COLOR)
        self.assertEqual(defaults['rgb']['active_high'],RGB.RGB_ACTIVE_HIGH)
        from main import SETTINGS
        self.assertEqual(defaults['distance']['pins']['trig']['number'],SETTINGS.sensor_trig)
        for data in defaults.values():
            tester.validate(data,preparing=True)

    def test_shortcut_rgb_worker_changes_color_only_while_pressed(self):
        board=DemoExpander();board.get_pin(4).value=True
        data=tester.component_defaults()['rgb'];data['seconds']=1
        samples=[]
        def sleep(seconds):
            samples.append(tuple(board.get_pin(n).value for n in (1,2,3)))
            board.get_pin(4).value=len(samples)!=1
            if len(samples)==3:
                raise KeyboardInterrupt
        with patch('components.pins._board',return_value=board), patch('components.RGB.sleep',side_effect=sleep):
            tester.run_test(tester.validate(data))
        from components.RGB import RGBLight
        expected=[tuple(bool(enabled)==data['active_high'] for enabled in RGBLight.COLORS[color]) for color in (data['color'],data['pressed_color'],data['color'])]
        self.assertEqual(samples,expected)
        self.assertTrue(all(board.get_pin(n).value == (not data['active_high']) for n in (1,2,3)))

    def test_invalid_pressed_color_is_rejected(self):
        for color in ('invalid',[],None):
            data=settings('rgb');data['pressed_color']=color
            with self.assertRaisesRegex(ValueError,'RGB color'):
                tester.validate(data)

    def test_defaults_script_is_served_before_menu_without_hardware(self):
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        import threading
        server=ThreadingHTTPServer(('127.0.0.1',0),tester.TestHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        connection=HTTPConnection(*server.server_address,timeout=3)
        try:
            with patch('components.pins._board',side_effect=AssertionError('no hardware')):
                connection.request('GET','/api/test/defaults.js')
                response=connection.getresponse()
                script=response.read().decode()
            self.assertEqual(response.status,200)
            self.assertIn('application/javascript',response.getheader('Content-Type'))
            self.assertEqual(response.getheader('Cache-Control'),'no-store')
            config=json.loads(script.removeprefix('window.componentTestDefaults = ').removesuffix(';'))
            self.assertEqual(config['rgb']['pins']['red']['address'],0x58)
            self.assertEqual(config['rgb']['color'],tester.component_defaults()['rgb']['color'])
            html=(tester.ROOT/'tools/component-test.html').read_text()
            self.assertLess(html.index('/api/test/defaults.js'),html.index('src="component-test.js"'))
        finally:
            connection.close()
            server.shutdown();server.server_close();thread.join()
