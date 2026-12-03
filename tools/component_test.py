"""Touchscreen component tester. Selected outputs are held LOW in settings; Run activates the component."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import website

COMPONENTS = {'valve', 'dc', 'stepper', 'distance', 'rgb', 'acceleration', 'io'}
PIN_FIELDS = {'valve':['pin'], 'dc':['pin'], 'stepper':['a1','a2','b1','b2','sleep'],
              'distance':['trig','echo'], 'rgb':['red','green','blue'], 'acceleration':[], 'io':['pin']}


def validate(data, *, preparing=False):
    if not isinstance(data, dict) or not isinstance(data.get('component'),str) or data.get('component') not in COMPONENTS:
        raise ValueError('Choose a component.')
    kind = data['component']
    def number(key, low, high, default, integer=False):
        value = data.get(key, default)
        if type(value) not in (int, float) or not low <= value <= high or (integer and int(value) != value):
            raise ValueError(f'{key}: choose {low} to {high}.')
        return int(value) if integer else value
    result = {'component':kind, 'seconds':number('seconds', .1, 99, 3), 'pins':{}}
    if type(data.get('button',False)) is not bool or type(data.get('active_high',True)) is not bool:
        raise ValueError('Invalid switch setting.')
    result['button'] = data.get('button',False)
    result['active_high'] = data.get('active_high',True)
    if kind=='rgb' and not result['active_high']:
        raise ValueError('The component tester uses active-HIGH RGB outputs so idle is LOW.')
    fields = PIN_FIELDS[kind] + (['button'] if kind=='rgb' and result['button'] else [])
    supplied = data.get('pins',{})
    if not isinstance(supplied,dict):
        raise ValueError('Choose pin assignments.')
    used = set()
    for name in fields:
        pin = supplied.get(name)
        if not isinstance(pin,dict) or pin.get('type') not in ('gpio','expander'):
            raise ValueError(f'Choose {name} pin.')
        source = pin['type']
        n = pin.get('number')
        if type(n) is not int or not 0 <= n <= (27 if source=='gpio' else 15):
            raise ValueError(f'{name}: use BCM 0–27 or expander channel 0–15.')
        address = pin.get('address')
        if address is not None and (type(address) is not int or address not in range(88,92)):
            raise ValueError('Expander address must be Auto or 0x58–0x5B.')
        if kind=='distance' and source!='gpio':
            raise ValueError('Ultrasonic trigger and echo require native BCM GPIO.')
        key = (source, address if source=='expander' else None, n)
        if source=='expander' and any(old[0]=='expander' and old[2]==n and (old[1] is None or address is None) for old in used):
            raise ValueError('Each signal must use a different channel; choose explicit addresses when using multiple expanders.')
        if key in used:
            raise ValueError('Each signal must use a different pin.')
        used.add(key)
        result['pins'][name] = {'type':source,'number':n,'address':address}
    if any(pin['type']=='expander' for pin in result['pins'].values()):
        if any(pin['type']=='gpio' and pin['number'] in (2,3) for pin in result['pins'].values()):
            raise ValueError('BCM 2/3 are reserved for I2C while using the expander.')
    result['duty'] = number('duty',0,100,50)
    result['frequency'] = number('frequency',1,1000,100)
    result['steps'] = number('steps',1,1000,200,True)
    if not preparing and kind=='dc' and result['pins']['pin']['type']=='expander' and result['duty'] not in (0,100):
        raise ValueError('Expander DC control supports 0% or 100%; use GPIO for PWM.')
    result['address'] = number('address',24,25,24,True)
    result['color'] = data.get('color','blue')
    result['direction'] = data.get('direction','cw')
    result['mode'] = data.get('mode','pulse')
    if result['color'] not in ('red','green','blue','yellow','cyan','magenta','white'):
        raise ValueError('Choose an RGB color.')
    if result['direction'] not in ('cw','ccw') or result['mode'] not in ('pulse','read'):
        raise ValueError('Invalid test option.')
    return result


def pin_assignment(item):
    from components.pins import expander
    return item['number'] if item['type']=='gpio' else expander(item['number'], address=item['address'])


def input_assignments(data):
    kind = data['component']
    names = (['echo'] if kind=='distance' else ['button'] if kind=='rgb' and data['button'] else
             ['pin'] if kind=='io' and data['mode']=='read' else [])
    return [pin_assignment(data['pins'][name]) for name in names]


def output_assignments(data):
    """Return only outputs: never drive echo, button, read-input, or I2C pins."""
    kind = data['component']
    names = (['trig'] if kind=='distance' else [] if kind=='acceleration' or
             (kind=='io' and data['mode']=='read') else PIN_FIELDS[kind])
    return [pin_assignment(data['pins'][name]) for name in names]


def run_test(data):
    # The worker is a separate process, so SIGINT stops long sleeps/motor motion.
    from components.pins import Pin, expander
    def pin(name):
        item = data['pins'][name]
        return item['number'] if item['type']=='gpio' else expander(item['number'],address=item['address'])
    kind = data['component']
    device = None
    print('REAL HARDWARE TEST:',kind, data,flush=True)
    print('GPIO numbers are BCM. Use proper drivers and power for loads.',flush=True)
    try:
        if kind=='valve':
            from components.servo_motor import SolenoidValve
            device = SolenoidValve()
            device.setup_pins(pin=pin('pin'))
            print('Valve HIGH',flush=True)
            device.run(duration=data['seconds'])
        elif kind=='dc':
            from components.DC_motor import DCMotor
            device = DCMotor()
            device.setup_pins(pin=pin('pin'),freq=data['frequency'])
            device.run(freq=data['frequency'],dc=data['duty'],duration=data['seconds'])
        elif kind=='stepper':
            from components.stepper_motor import StepperMotor
            device = StepperMotor()
            device.setup_pins(pins=tuple(pin(n) for n in ('a1','a2','b1','b2')),sleep_pin=pin('sleep'))
            device.move(steps=data['steps'],step_delay=data['seconds']/data['steps'],direction=data['direction'])
        elif kind=='distance':
            from components.HCSR04 import HCSR04
            device = HCSR04()
            device.setup_pins(trig=pin('trig'),echo=pin('echo'))
            deadline = time.monotonic()+data['seconds']
            valid = False
            while time.monotonic()<deadline:
                distance = device.read_distance()
                valid = valid or distance is not None
                print(f'No echo: {device.last_error}' if distance is None else f'Distance: {distance*100:.1f} cm',flush=True)
                time.sleep(.15)
            if not valid:
                raise RuntimeError('No valid echo. Check trigger/echo, wiring, and power.')
        elif kind=='rgb':
            from components.RGB import RGBLight
            device = RGBLight()
            device.setup_pins(red=pin('red'),green=pin('green'),blue=pin('blue'),
                              active_high=data['active_high'],button=pin('button') if data['button'] else None)
            device.set_color(data['color'])
            deadline = time.monotonic()+data['seconds']
            while time.monotonic()<deadline:
                if data['button']:
                    print('Button: '+('PRESSED' if device.is_pressed() else 'released'),flush=True)
                time.sleep(.15)
        elif kind=='acceleration':
            from components.LIS3DH import LIS3DH
            device = LIS3DH()
            device.setup_pins(address=data['address'])
            deadline = time.monotonic()+data['seconds']
            while time.monotonic()<deadline:
                x,y,z = device.read_acceleration()
                print(f'X {x:+.3f}  Y {y:+.3f}  Z {z:+.3f} g',flush=True)
                time.sleep(.2)
        elif kind=='io':
            device = Pin(pin('pin'),output=data['mode']=='pulse',initial=False)
            if data['mode']=='pulse':
                device.write(True)
                print('Output HIGH',flush=True)
                time.sleep(data['seconds'])
            else:
                deadline = time.monotonic()+data['seconds']
                while time.monotonic()<deadline:
                    print('Input: '+str(int(device.read())),flush=True)
                    time.sleep(.2)
    finally:
        if device is not None:
            print('Closing component / switching outputs off…',flush=True)
            device.close()
    print('Test completed. Check physical response.',flush=True)


class TestManager:
    def __init__(self, log_path=None):
        self.process = None
        self.lock = threading.Lock()
        self.stopping = False
        self.idle_pins = {}
        self.idle_inputs = {}
        self.selection = None
        self.restore_pending = False
        self.idle_error = None
        self.log_path = log_path or Path.home()/'.cache/bob-omb-tea/component_test-last.log'

    def _running(self):
        return self.process is not None and self.process.poll() is None

    def _release_idle(self):
        pins = [*self.idle_pins.values(), *self.idle_inputs.values()]
        self.idle_pins, self.idle_inputs = {}, {}
        error = None
        for pin in pins:
            try:
                pin.close(value=False)
            except Exception as problem:
                error = error or problem
        if error is not None:
            raise RuntimeError(f'Cannot release idle outputs: {error}') from error

    def _hold_low(self, data):
        from components.pins import Pin
        assignments = output_assignments(data)
        inputs = input_assignments(data)
        # Retain already claimed pins, so ordinary menu edits never release them.
        try:
            for owned, wanted in ((self.idle_pins, assignments), (self.idle_inputs, inputs)):
                for key in list(owned):
                    if key not in wanted:
                        owned[key].close(value=False)
                        del owned[key]
            for assignment in assignments:
                if assignment not in self.idle_pins:
                    self.idle_pins[assignment] = Pin(assignment, output=True, initial=False)
                self.idle_pins[assignment].write(False)
            for assignment in inputs:
                if assignment not in self.idle_inputs:
                    self.idle_inputs[assignment] = Pin(assignment, output=False)
        except Exception as error:
            self._release_idle()
            raise RuntimeError(f'Cannot hold selected outputs LOW: {error}') from error

    def prepare(self, data):
        data = validate(data, preparing=True)
        with self.lock:
            if self._running():
                raise ValueError('A test is still running. Press Stop and wait for cleanup.')
            self.restore_pending = False
            self.selection = None
            self.idle_error = None
            try:
                self._hold_low(data)
            except Exception as error:
                self.idle_error = str(error)
                raise
            self.selection = data

    def release(self):
        with self.lock:
            if self._running():
                raise ValueError('A test is still running. Press Stop and wait for cleanup.')
            self.selection = None
            self.restore_pending = False
            self.idle_error = None
            self._release_idle()

    def start(self, data):
        data = validate(data)
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                raise ValueError('A test is still running. Press Stop and wait for cleanup.')
            if self.selection != data or self.idle_error:
                raise ValueError('Prepare the selected pins LOW before running the test.')
            self.log_path.parent.mkdir(parents=True,exist_ok=True)
            with self.log_path.open('w',encoding='utf-8') as log:
                self._release_idle()
                self.restore_pending = True
                self.process = subprocess.Popen([sys.executable,'-u','-m','tools.component_test','--worker',json.dumps(data)],
                    cwd=ROOT,stdout=log,stderr=log)
            self.stopping = False

    def stop(self):
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                if not self.stopping:
                    self.process.send_signal(signal.SIGINT)
                    self.stopping = True

    def status(self):
        with self.lock:
            code = self.process.poll() if self.process is not None else None
            running = self.process is not None and code is None
            if not running and self.restore_pending:
                self.restore_pending = False
                try:
                    self._hold_low(self.selection)
                    self.idle_error = None
                except Exception as error:
                    self.idle_error = str(error)
            state = ('Stopping…' if self.stopping else 'Running') if running else 'Ready' if self.process is None else 'Error — see details' if code!=0 else 'Stopped' if self.stopping else 'Completed'
            if self.idle_error:
                state = self.idle_error
            elif not running and self.selection is not None:
                state += ' · outputs LOW' if self.idle_pins else ' · inputs only'
            output = ''
            if self.process is not None and self.log_path.exists():
                with self.log_path.open('rb') as log:
                    log.seek(max(0,self.log_path.stat().st_size-16000))
                    output = log.read().decode('utf-8',errors='replace')
            return {'running':running,'status':state,'output':output,
                    'prepared':self.selection is not None and not self.idle_error and not running}

    def close(self):
        self.stop()
        if self.process is not None:
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=5)
        self.release()


class TestHandler(website.OrderRequestHandler):
    manager = None

    def do_GET(self):
        if self.path=='/api/test/status':
            self.json_response(self.manager.status())
        else:
            super().do_GET()

    def json_response(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        expected = f'{website.HOST}:{self.server.server_port}'
        if self.headers.get('Origin')!='http://'+expected or self.headers.get('Host')!=expected:
            self.send_error(403)
            return
        if self.path=='/api/quit':
            self.manager.stop()
            return super().do_POST()
        if self.path not in ('/api/test/start','/api/test/stop','/api/test/prepare','/api/test/release'):
            self.send_error(404)
            return
        try:
            if self.path.endswith(('/start','/prepare')):
                length = int(self.headers.get('Content-Length','0'))
                if not 0<length<=8192:
                    raise ValueError('Invalid test settings.')
                action = self.manager.start if self.path.endswith('/start') else self.manager.prepare
                action(json.loads(self.rfile.read(length)))
            elif self.path.endswith('/release'):
                self.manager.release()
            else:
                self.manager.stop()
            self.json_response(self.manager.status())
        except (ValueError, OSError, RuntimeError, ImportError) as error:
            self.json_response({'error':str(error)},400)


def main():
    manager = TestManager()
    TestHandler.manager = manager
    try:
        website.website_start(page='/tools/component-test.html',handler_class=TestHandler,
                              app_mode=True,app_id='tea-component-test')
    finally:
        manager.close()


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--worker':
        try:
            run_test(validate(json.loads(sys.argv[2])))
        except KeyboardInterrupt:
            print('Stopped by user; cleanup attempted.',flush=True)
        except Exception:
            traceback.print_exc()
            sys.exit(1)
    else:
        try:
            main()
        except KeyboardInterrupt:
            print('Component tester closed.')
