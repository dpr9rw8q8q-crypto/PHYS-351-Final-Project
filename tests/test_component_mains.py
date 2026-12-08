"""Comp Test dispatches actual component mains; Stop interrupts their cleanup."""
from importlib import import_module
from inspect import signature
import json
from pathlib import Path
from queue import Queue
import signal
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools import component_test as tester


class ComponentMainTests(unittest.TestCase):
    def test_selected_settings_are_passed_to_every_component_main(self):
        for kind, defaults in tester.component_defaults().items():
            for source in ('gpio','expander'):
                if kind in ('distance','acceleration','servo') and source=='expander':
                    continue
                with self.subTest(kind=kind,source=source):
                    data=json.loads(json.dumps(defaults))
                    for index,pin in enumerate(data['pins'].values()):
                        pin.update(type=source,number=23 if kind=='acceleration' else index+5)
                    data.update(seconds=5.5,duty=100,steps=100,color='cyan',pressed_color='yellow')
                    data=tester.validate(data)
                    module=types.SimpleNamespace(__name__=tester.COMPONENT_MODULES[kind],main=Mock())
                    with patch.object(tester,'import_module',return_value=module) as load:
                        tester.run_test(data)
                    load.assert_called_once_with(tester.COMPONENT_MODULES[kind])
                    module.main.assert_called_once()
                    kwargs=module.main.call_args.kwargs
                    # Catch keyword/signature mismatches before any real hardware is used.
                    signature(import_module(tester.COMPONENT_MODULES[kind]).main).bind(**kwargs)
                    selected={name:tester.pin_assignment(pin) for name,pin in data['pins'].items()}
                    if kind=='stepper':
                        self.assertEqual(kwargs['step_pin'],selected['step'])
                        self.assertEqual(kwargs['dir_pin'],selected['direction'])
                        self.assertEqual(kwargs['enable_pin'],selected['enable'])
                        self.assertEqual(kwargs['sleep_pin'],selected['sleep'])
                    else:
                        for name,pin in selected.items():
                            self.assertEqual(kwargs[name],pin)
                    if kind in ('valve','dc','stepper','io','servo'):
                        self.assertEqual(kwargs['duration'],5.5)
                    else:
                        self.assertNotIn('duration',kwargs)
                    if kind=='rgb':
                        self.assertEqual(kwargs['idle_color'],'cyan')
                        self.assertEqual(kwargs['pressed_color'],'yellow')
                    if kind=='dc':
                        self.assertEqual(kwargs['dc'],100)
                        self.assertEqual(kwargs['freq'],data['frequency'])

    def test_each_main_cleans_up_after_failed_setup(self):
        classes={'valve':'SolenoidValve','dc':'DCMotor','stepper':'StepperMotor',
                 'rgb':'RGBLight','distance':'HCSR04','acceleration':'LIS3DH','servo':'Servo'}
        for kind,name in classes.items():
            module=import_module(tester.COMPONENT_MODULES[kind])
            data=tester.validate(tester.component_defaults()[kind])
            device=MagicMock() if kind=='stepper' else Mock()
            if kind=='stepper':
                device.__enter__.return_value=device
                # Use the real context cleanup method with the mocked GPIO owner.
                exit_method=module.StepperMotor.__exit__
                device.__exit__.side_effect=lambda *args:exit_method(device,*args)
            device.setup_pins.side_effect=RuntimeError('Setup failed')
            with self.subTest(kind=kind),patch.object(module,name,return_value=device):
                with self.assertRaisesRegex(RuntimeError,'Setup failed'):
                    tester.run_test(data)
                device.close.assert_called_once_with()

    def test_rgb_without_switch_passes_none_to_main(self):
        data=tester.component_defaults()['rgb'];data['button']=False
        module=types.SimpleNamespace(__name__='components.RGB',main=Mock())
        with patch.object(tester,'import_module',return_value=module):
            tester.run_test(tester.validate(data))
        self.assertIsNone(module.main.call_args.kwargs['button'])

    def test_stop_interrupts_real_main_loop_and_runs_cleanup_in_worker(self):
        data=tester.component_defaults()['rgb']
        script='''
import json,sys
from unittest.mock import patch
from components import RGB
from tools import component_test as tester
from tools.demo_hardware import DemoExpander
board=DemoExpander()
board.get_pin(4).value=True
pause=RGB.sleep
def sleep(seconds):
    print('LOOP_READY',flush=True)
    pause(seconds)
with patch('components.pins._board',return_value=board),patch.object(RGB,'sleep',side_effect=sleep):
    tester.run_test(tester.validate(json.loads(sys.argv[1])))
print('CLEANUP='+json.dumps([board.get_pin(n).value for n in (1,2,3)]),flush=True)
'''
        with tempfile.TemporaryDirectory() as tmp:
            process=subprocess.Popen([sys.executable,'-u','-c',script,json.dumps(data)],cwd=ROOT,
                                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            lines=Queue()
            reader=threading.Thread(target=lambda:[lines.put(line.rstrip()) for line in process.stdout],daemon=True)
            reader.start()
            manager=tester.TestManager(Path(tmp)/'unused.log');manager.process=process
            output=[]
            try:
                while True:
                    line=lines.get(timeout=5)
                    output.append(line)
                    if line=='LOOP_READY':
                        break
                manager.stop()
                self.assertEqual(process.wait(timeout=5),0)
                reader.join(timeout=1)
                while not lines.empty():output.append(lines.get_nowait())
                cleanup=next(line for line in output if line.startswith('CLEANUP='))
                self.assertEqual(json.loads(cleanup.removeprefix('CLEANUP=')),[not data['active_high']]*3)
                self.assertEqual(manager.status()['status'],'Stopped')
            finally:
                if process.poll() is None:
                    process.send_signal(signal.SIGINT)
                    try:process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill();process.wait(timeout=3)
                process.stdout.close()
                reader.join(timeout=1)
