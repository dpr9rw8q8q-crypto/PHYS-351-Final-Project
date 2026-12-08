"""Touchscreen component tester. Outputs stay inactive in settings; Run activates the component."""
import json
from math import isfinite
import re
import time
from importlib import import_module
from pathlib import Path
import signal
import subprocess
import sys
import threading
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import website
from components.pins import ExpanderPin, expander, check_pin_assignments
from components.drivers.AW9523B import ADDRESS as EXPANDER_ADDRESS

COMPONENTS = {'valve', 'dc', 'stepper', 'distance', 'rgb', 'acceleration', 'io', 'valves', 'servo'}
PIN_FIELDS = {'valve':['pin'], 'servo':['pin'], 'dc':['pin'], 'stepper':['step','direction','enable','sleep'],
              'distance':['trig','echo'], 'rgb':['red','green','blue'], 'acceleration':['cs'], 'io':['pin'], 'valves':['water','syrup1','syrup2']}


# Settings are translated here; hardware behavior and cleanup live in main().
COMPONENT_MODULES = {
    'valve': 'components.valve', 'servo': 'components.servo', 'dc': 'components.DC_motor',
    'stepper': 'components.stepper_motor', 'distance': 'components.HCSR04',
    'rgb': 'components.RGB', 'acceleration': 'components.LIS3DH_SPI',
    'io': 'components.pins', 'valves': 'tests.valve_test',
}
MAIN_OPTIONS = {
    'valve': {'duration': 'seconds'},
    'servo': {'angle':'angle','duration':'seconds','rest_angle':'rest_angle','settle_seconds':'settle_seconds'},
    'dc': {'duration': 'seconds', 'freq': 'frequency', 'dc': 'duty'},
    'stepper': {'duration': 'seconds', 'steps': 'steps', 'direction': 'direction'},
    'distance': {},
    'rgb': {'active_high': 'active_high', 'idle_color': 'color', 'pressed_color': 'pressed_color'},
    'acceleration': {},
    'valves': {key: key for key in ('water_seconds','syrup1_seconds','syrup2_seconds','beverage','size','sweetness','target')},
    'io': {'duration': 'seconds', 'mode': 'mode'},
}

def component_defaults():
    """Build menu settings from the same constants as standalone components."""
    from components import RGB, DC_motor, valve, servo
    from components.LIS3DH_SPI import CS_PIN
    from main import SETTINGS

    assignments = {
        'valve': {'pin': valve.SOLENOID_PIN},
        'servo': {'pin': SETTINGS.servo_pin},
        'dc': {'pin': DC_motor.DC_PWM_PIN},
        'stepper': dict(zip(PIN_FIELDS['stepper'], (SETTINGS.stepper_step, SETTINGS.stepper_dir, SETTINGS.stepper_enable, SETTINGS.stepper_sleep))),
        'distance': {'trig': SETTINGS.sensor_trig, 'echo': SETTINGS.sensor_echo},
        'rgb': {'red': RGB.RGB_RED_PIN, 'green': RGB.RGB_GREEN_PIN,
                'blue': RGB.RGB_BLUE_PIN, 'button': RGB.BUTTON_PIN},
        'acceleration': {'cs': CS_PIN},
        'valves': {'water': SETTINGS.water_pin, 'syrup1': SETTINGS.syrup1_pin, 'syrup2': SETTINGS.syrup2_pin},
        'io': {'pin': expander(0)},
    }
    defaults = {}
    for kind, signals in assignments.items():
        pins = {}
        for name, assignment in signals.items():
            pins[name] = {'type': 'expander' if isinstance(assignment, ExpanderPin) else 'gpio',
                          'number': assignment.number if isinstance(assignment, ExpanderPin) else assignment,
                          'address': EXPANDER_ADDRESS}
        defaults[kind] = dict(component=kind, seconds=3, duty=100 if kind=='dc' and pins['pin']['type']=='expander' else 50, frequency=100, steps=200,
                              color=RGB.RGB_IDLE_COLOR,
                              pressed_color=RGB.RGB_PRESSED_COLOR, direction='cw', mode='pulse',
                              button=kind=='rgb', active_high=RGB.RGB_ACTIVE_HIGH if kind=='rgb' else True,
                              pins=pins)
    defaults['servo'].update(seconds=SETTINGS.stir_seconds, angle=SETTINGS.servo_stir_angle,
                             rest_angle=SETTINGS.servo_rest_angle, settle_seconds=SETTINGS.servo_settle_seconds,
                             angle_min=servo.MIN_ANGLE, angle_max=servo.MAX_ANGLE)
    defaults['stepper'].update(seconds=SETTINGS.conveyor_seconds, steps=SETTINGS.conveyor_steps,
                               direction=SETTINGS.conveyor_direction)
    defaults['valves'].update(water_seconds=SETTINGS.water_seconds['small'],
                              syrup1_seconds=SETTINGS.syrup_seconds['syrup1'],
                              syrup2_seconds=SETTINGS.syrup_seconds['syrup2'],
                              water_times=dict(SETTINGS.water_seconds), beverage='syrup1',
                              size='small', sweetness=50, target='drink')
    defaults['rgb']['colors'] = list(RGB.RGBLight.COLORS)
    return defaults


def validate(data, *, preparing=False):
    if not isinstance(data, dict) or not isinstance(data.get('component'),str) or data.get('component') not in COMPONENTS:
        raise ValueError('Choose a component.')
    kind = data['component']
    def number(key, low, high, default, integer=False):
        value = data.get(key, default)
        if (type(value) not in (int, float) or not isfinite(value) or value < low
                or (high is not None and value > high) or (integer and int(value) != value)):
            limit = f'{low} to {high}' if high is not None else f'a finite number at least {low}'
            raise ValueError(f'{key}: choose {limit}.')
        return int(value) if integer else value
    valve_time = kind in ('valve','valves')
    result = {'component':kind, 'seconds':number('seconds', 0 if valve_time else .1,
                                              None if valve_time else 99, 3), 'pins':{}}
    if type(data.get('button',False)) is not bool or type(data.get('active_high',True)) is not bool:
        raise ValueError('Invalid switch setting.')
    result['button'] = data.get('button',False)
    result['active_high'] = data.get('active_high',kind!='rgb')
    fields = PIN_FIELDS[kind] + (['button'] if kind=='rgb' and result['button'] else [])
    supplied = data.get('pins',{})
    if not isinstance(supplied,dict):
        raise ValueError('Choose pin assignments.')
    for name in fields:
        pin = supplied.get(name)
        if not isinstance(pin,dict) or pin.get('type') not in ('gpio','expander'):
            raise ValueError(f'Choose {name} pin.')
        source = pin['type']
        n = pin.get('number')
        if type(n) is not int or not 0 <= n <= (27 if source=='gpio' else 15):
            raise ValueError(f'{name}: use BCM 0–27 or expander channel 0–15.')
        address = pin.get('address',EXPANDER_ADDRESS)
        if type(address) is not int or address != EXPANDER_ADDRESS:
            raise ValueError('Expander address is fixed at 0x58.')
        if kind=='distance' and source!='gpio':
            raise ValueError('Ultrasonic trigger and echo require native BCM GPIO.')
        if kind=='servo' and source!='gpio':
            raise ValueError('MG996R servo requires a native BCM GPIO for 50 Hz PWM.')
        if kind=='acceleration':
            from components.LIS3DH_SPI import validate_cs
            if source!='gpio':
                raise ValueError('Hardware SPI requires a native BCM chip-select pin.')
            validate_cs(n)
        result['pins'][name] = {'type':source,'number':n,'address':address}
    check_pin_assignments(**{name:pin_assignment(item) for name,item in result['pins'].items()})
    result['duty'] = number('duty',0,100,50)
    result['frequency'] = number('frequency',1,1000,100)
    result['steps'] = number('steps',1,100000,200,True)
    if not preparing and kind=='dc' and result['pins']['pin']['type']=='expander' and result['duty'] not in (0,100):
        raise ValueError('Expander DC control supports 0% or 100%; use GPIO for PWM.')
    if kind=='servo':
        from components.servo import MIN_ANGLE, MAX_ANGLE, SETTLE_SECONDS
        result['angle'] = number('angle',MIN_ANGLE,MAX_ANGLE,45)
        result['rest_angle'] = number('rest_angle',MIN_ANGLE,MAX_ANGLE,0)
        result['settle_seconds'] = number('settle_seconds',0,10,SETTLE_SECONDS)
    if kind=='valves':
        for key in ('water_seconds','syrup1_seconds','syrup2_seconds'):
            result[key] = number(key, 0, None, 1)
        result['sweetness'] = number('sweetness',0,100,50,True)
        result['size'] = data.get('size','small')
        result['beverage'] = data.get('beverage','syrup1')
        result['target'] = data.get('target','drink')
        if result['size'] not in ('small','medium','large') or result['beverage'] not in ('water','syrup1','syrup2') or result['target'] not in ('drink','water','syrup1','syrup2') or result['sweetness'] not in (0,25,50,75,100):
            raise ValueError('Choose a valid cup size, syrup, sweetness, and test target.')
    from components.RGB import RGBLight, RGB_IDLE_COLOR, RGB_PRESSED_COLOR
    result['color'] = data.get('color',RGB_IDLE_COLOR)
    result['pressed_color'] = data.get('pressed_color',RGB_PRESSED_COLOR)
    result['direction'] = data.get('direction','cw')
    result['mode'] = data.get('mode','pulse')
    if any(not isinstance(color,str) or color not in RGBLight.COLORS for color in (result['color'],result['pressed_color'])):
        raise ValueError('Choose an RGB color.')
    if result['direction'] not in ('cw','ccw') or result['mode'] not in ('pulse','read'):
        raise ValueError('Invalid test option.')
    return result


def pin_assignment(item):
    return item['number'] if item['type']=='gpio' else expander(item['number'], address=item['address'])


def input_assignments(data):
    kind = data['component']
    if kind == 'distance':
        names = ['echo']
    elif kind == 'rgb' and data['button']:
        names = ['button']
    elif kind == 'io' and data['mode'] == 'read':
        names = ['pin']
    else:
        names = []
    return [pin_assignment(data['pins'][name]) for name in names]


def output_assignments(data):
    """Return only outputs: never drive echo, button, read-input, or I2C pins."""
    kind = data['component']
    if kind == 'acceleration':
        names = []  # SPI driver owns the bus/CS; never hold chip select LOW here.
    elif kind == 'distance':
        names = ['trig']
    elif kind == 'io' and data['mode'] == 'read':
        names = []
    else:
        names = PIN_FIELDS[kind]
    return [pin_assignment(data['pins'][name]) for name in names]


def run_test(data):
    """Run the component's real main() in the isolated, interruptible worker."""
    kind = data['component']
    pins = {name: pin_assignment(item) for name, item in data['pins'].items()}
    if kind == 'stepper':
        kwargs = dict(step_pin=pins['step'], dir_pin=pins['direction'],
                      enable_pin=pins['enable'], sleep_pin=pins['sleep'])
    else:
        kwargs = pins
    if kind == 'rgb' and not data['button']:
        kwargs['button'] = None
    kwargs.update({argument: data[field] for argument, field in MAIN_OPTIONS[kind].items()})
    module = import_module(COMPONENT_MODULES[kind])
    print(f'Running {module.__name__}.main with selected settings:', kwargs, flush=True)
    started = time.monotonic()
    module.main(**kwargs)
    if kind == 'stepper':
        print(f"Conveyor elapsed: {time.monotonic()-started:.2f} s, including driver overhead.", flush=True)
    print('Component main() ended; cleanup completed.', flush=True)


class TestManager:
    def __init__(self, log_path=None):
        self.process = None
        self.lock = threading.Lock()
        self.stopping = False
        self.idle_pins = {}
        self.idle_inputs = {}
        self.idle_values = {}
        self.selection = None
        self.restore_pending = False
        self.idle_error = None
        self.log_path = log_path or Path.home()/'.cache/bob-omb-tea/component_test-last.log'

    def _running(self):
        return self.process is not None and self.process.poll() is None

    def _release_idle(self):
        pins = [(pin, self.idle_values[key]) for key, pin in self.idle_pins.items()]
        pins.extend((pin, False) for pin in self.idle_inputs.values())
        self.idle_pins, self.idle_inputs, self.idle_values = {}, {}, {}
        error = None
        for pin, inactive in pins:
            try:
                pin.close(value=inactive)
            except Exception as problem:
                error = error or problem
        if error is not None:
            raise RuntimeError(f'Cannot release idle outputs: {error}') from error

    def _hold_idle(self, data):
        from components.pins import Pin
        assignments = output_assignments(data)
        inputs = input_assignments(data)
        inactive = data['component']=='rgb' and not data['active_high']
        # Retain already claimed pins, so ordinary menu edits never release them.
        try:
            for owned, wanted in ((self.idle_pins, assignments), (self.idle_inputs, inputs)):
                for key in list(owned):
                    if key not in wanted:
                        owned[key].close(value=self.idle_values.pop(key,False))
                        del owned[key]
            for assignment in assignments:
                value = inactive or (data['component']=='stepper' and
                                     assignment == pin_assignment(data['pins']['enable']))
                if assignment not in self.idle_pins:
                    self.idle_pins[assignment] = Pin(assignment, output=True, initial=value)
                self.idle_values[assignment] = value
                self.idle_pins[assignment].write(value)
            for assignment in inputs:
                if assignment not in self.idle_inputs:
                    self.idle_inputs[assignment] = Pin(assignment, output=False)
        except Exception as error:
            self._release_idle()
            raise RuntimeError(f'Cannot hold selected outputs inactive: {error}') from error

    def prepare(self, data):
        data = validate(data, preparing=True)
        with self.lock:
            if self._running():
                raise ValueError('A test is still running. Press Stop and wait for cleanup.')
            self.restore_pending = False
            self.selection = None
            self.idle_error = None
            try:
                self._hold_idle(data)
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
            if self._running():
                raise ValueError('A test is still running. Press Stop and wait for cleanup.')
            if self.selection != data or self.idle_error:
                raise ValueError('Prepare the selected pins inactive before running the test.')
            self.log_path.parent.mkdir(parents=True,exist_ok=True)
            with self.log_path.open('w',encoding='utf-8') as log:
                self._release_idle()
                self.restore_pending = True
                self.process = subprocess.Popen([sys.executable,'-u','-m','tools.component_test','--worker',json.dumps(data)],
                    cwd=ROOT,stdout=log,stderr=log)
            self.stopping = False

    def stop(self):
        with self.lock:
            if self._running():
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
                    self._hold_idle(self.selection)
                    self.idle_error = None
                except Exception as error:
                    self.idle_error = str(error)
            if running:
                state = 'Stopping…' if self.stopping else 'Running'
            elif self.process is None:
                state = 'Ready'
            elif code != 0:
                state = 'Error — see details'
            else:
                state = 'Stopped' if self.stopping else 'Completed'
            if self.idle_error:
                state = self.idle_error
            elif not running and self.selection is not None:
                if not self.idle_pins:
                    state += ' · inputs only'
                elif self.selection['component']=='stepper':
                    state += ' · driver disabled (ENABLE HIGH, SLEEP LOW)'
                elif any(self.idle_values.values()):
                    state += ' · RGB outputs HIGH (off)'
                else:
                    state += ' · outputs LOW'
            output = ''
            if self.process is not None and self.log_path.exists():
                with self.log_path.open('rb') as log:
                    log.seek(max(0,self.log_path.stat().st_size-16000))
                    output = log.read().decode('utf-8',errors='replace')
            acceleration = None
            if self.selection is not None and self.selection['component'] == 'acceleration':
                readings = re.findall(r'X:\s*([+-]?\d+\.\d+) g \| Y:\s*([+-]?\d+\.\d+) g \| Z:\s*([+-]?\d+\.\d+) g', output)
                if readings:
                    acceleration = dict(zip(('x','y','z'), map(float, readings[-1])))
            return {'running':running,'status':state,'output':output,'acceleration':acceleration,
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
        if self.path=='/api/test/defaults.js':
            body = ('window.componentTestDefaults = '+json.dumps(component_defaults())+';').encode()
            self.send_response(200)
            self.send_header('Content-Type','application/javascript; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path=='/api/test/status':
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
