"""Run one real hardware stage with the JScratch website, with RGB disabled."""
import argparse
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import main_backend as backend
import website
from main import SETTINGS

MODES = ('ultrasonic', 'leveling', 'making', 'conveyor', 'servo')


def validate_test(data):
    if not isinstance(data, dict) or data.get('section') not in MODES:
        raise ValueError('Choose ultrasonic, leveling, making, conveyor, or servo.')
    order = data.get('order', dict(beverage='water', size='small', sugar=50))
    if not isinstance(order, dict) or set(order) != {'beverage', 'size', 'sugar'}:
        raise ValueError('Choose a drink, cup size, and sweetness.')
    backend.calculate_recipe(backend.Settings(), order)
    return dict(section=data['section'], order=order)


class DisabledRGB:
    """The test app never sets up or writes RGB pins."""
    def flash(self, seconds): pass
    def update(self): pass
    def show(self, color): pass
    def close(self): pass


class TestSession(backend.Session):
    def __init__(self, settings):
        super().__init__(settings, rgb=DisabledRGB())

    def check_website(self):
        # The parent process owns the website and interrupts this worker on Stop.
        pass


def run_stage(data, settings=SETTINGS):
    """Reuse the normal helpers, but never chain to another hardware stage."""
    section = data['section']
    if section == 'ultrasonic':
        TestSession(settings).wait_for_customer(settings)
        backend.update_progress('ready', 'Ultrasonic test complete. Customer detected.',
                                busy=False, customer=True, section='intro')
    elif section == 'leveling':
        TestSession(settings).wait_for_level(settings)
    elif section == 'servo':
        backend.update_progress('stirring', 'Testing stirrer lift servo…', section='progress')
        with backend.ComponentFeedback() as components:
            lift = components.setup('Stirrer lift servo', backend.Servo, pin=settings.servo_pin,
                                    rest_angle=settings.servo_rest_angle,
                                    settle_seconds=settings.servo_settle_seconds)
            components.run('Stirrer lift servo', lift.run, angle=settings.servo_stir_angle,
                           duration=settings.stir_seconds)
        backend.update_progress('complete', 'Servo test complete. Returned to rest.',
                                100, busy=False, section='complete')
    elif section == 'conveyor':
        backend.move_cup(settings)
        backend.update_progress('complete', 'Conveyor test complete. Motor released.',
                                100, busy=False, section='complete')
    else:
        backend.check_pin_assignments(**backend.valve_pins(settings), dc=settings.dc_pin, servo=settings.servo_pin)
        recipe = backend.calculate_recipe(settings, data['order'])
        with backend.prepare_drink(settings, recipe) as drink:
            drink.dispense('water')
            drink.dispense('syrup1')
            drink.dispense('syrup2')
            drink.stir()
        backend.update_progress('complete', 'Making test complete. All outputs closed.',
                                100, busy=False, section='complete')


def worker(data, progress_file):
    # The worker has no HTTP server. Publish snapshots for the parent's display.
    # Both references are adapted so drink progress uses the same bridge too.
    original_update = website.update_progress
    def publish(*args, **kwargs):
        original_update(*args, **kwargs)
        with website.PROGRESS_LOCK:
            state = website.PROGRESS.copy()
        temporary = progress_file.with_suffix('.tmp')
        temporary.write_text(json.dumps(state), encoding='utf-8')
        temporary.replace(progress_file)
    website.update_progress = backend.update_progress = publish
    try:
        run_stage(data)
    except KeyboardInterrupt:
        publish('error', 'Test stopped. Active hardware cleaned up.', busy=False, section='progress')
        return 0
    except Exception as error:
        publish('error', str(error), busy=False, section='progress')
        traceback.print_exc()
        return 1
    return 0


class WebsiteTestManager:
    def __init__(self, log_path=None):
        self.process = None
        self.selection = None
        self.stopping = False
        self.lock = threading.Lock()
        self.temporary = tempfile.TemporaryDirectory(prefix='tea-website-test-')
        self.progress_file = Path(self.temporary.name) / 'progress.json'
        self.log_path = log_path or Path.home()/'.cache/bob-omb-tea/website_test-last.log'

    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self, data):
        data = validate_test(data)
        with self.lock:
            if self.running():
                raise ValueError('Stop the current test and wait for cleanup first.')
            self.progress_file.unlink(missing_ok=True)
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open('w', encoding='utf-8') as log:
                self.process = subprocess.Popen(
                    [sys.executable, '-u', str(Path(__file__).resolve()), '--worker', json.dumps(data),
                     '--progress-file', str(self.progress_file)], cwd=ROOT, stdout=log, stderr=log, start_new_session=True)
            self.selection, self.stopping = data, False

    def stop(self):
        with self.lock:
            if self.running() and not self.stopping:
                self.process.send_signal(signal.SIGINT)
                self.stopping = True

    def status(self):
        with self.lock:
            code = self.process.poll() if self.process is not None else None
            running = self.process is not None and code is None
            if running:
                status = 'Stopping…' if self.stopping else 'Running ' + self.selection['section']
            elif self.process is None:
                status = 'Choose a section.'
            elif code != 0:
                status = 'Test failed — see Details.'
            else:
                status = 'Stopped. Hardware cleaned up.' if self.stopping else 'Test complete. No next stage.'
            output = ''
            if self.process is not None and self.log_path.exists():
                with self.log_path.open('rb') as log:
                    log.seek(max(0, self.log_path.stat().st_size - 16000))
                    output = log.read().decode('utf-8', errors='replace')
            return dict(running=running, status=status, output=output)

    def progress(self):
        with self.lock:
            if self.progress_file.exists():
                return json.loads(self.progress_file.read_text(encoding='utf-8'))
            ultrasonic = self.selection is None or self.selection['section'] == 'ultrasonic'
            return dict(section='idle' if ultrasonic else 'progress',
                        stage='idle' if ultrasonic else 'queued', message='Starting selected test…',
                        percent=0, busy=not ultrasonic, customer_id=0, duration=0, end_percent=0,
                        started=time.monotonic(), demo=False, leveling=None)

    def close(self):
        self.stop()
        if self.process is not None:
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=5)
        self.temporary.cleanup()


class WebsiteTestHandler(website.OrderRequestHandler):
    manager = None

    def json_response(self, value, code=200):
        body = json.dumps(value).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/api/progress':
            with website.PROGRESS_LOCK:
                website.PROGRESS.update(self.manager.progress())
            self.json_response(website.get_progress())
        elif self.path == '/api/website-test/status':
            self.json_response(self.manager.status())
        elif self.path == '/api/website-test/settings':
            self.json_response(dict(water_seconds=SETTINGS.water_seconds, syrup_seconds=SETTINGS.syrup_seconds,
                                    stir_seconds=SETTINGS.stir_seconds, conveyor_steps=SETTINGS.conveyor_steps,
                                    conveyor_seconds=SETTINGS.conveyor_seconds, conveyor_direction=SETTINGS.conveyor_direction,
                                    sensor_trig=SETTINGS.sensor_trig,
                                    sensor_echo=SETTINGS.sensor_echo, servo_pin=SETTINGS.servo_pin,
                                    servo_rest_angle=SETTINGS.servo_rest_angle, servo_stir_angle=SETTINGS.servo_stir_angle))
        else:
            super().do_GET()

    def do_POST(self):
        expected = f'{website.HOST}:{self.server.server_port}'
        if self.headers.get('Origin') != 'http://' + expected or self.headers.get('Host') != expected:
            self.send_error(403)
            return
        if self.path == '/api/quit':
            self.manager.stop()
            return super().do_POST()
        if self.path in ('/api/begin', '/api/order'):
            self.json_response({'error':'This stage test ends here. Use Back to choose another test.'}, 409)
            return
        try:
            if self.path == '/api/website-test/start':
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 4096:
                    raise ValueError('Invalid test selection.')
                self.manager.start(json.loads(self.rfile.read(length)))
            elif self.path == '/api/website-test/stop':
                self.manager.stop()
            else:
                self.send_error(404)
                return
            self.json_response(self.manager.status())
        except (ValueError, OSError, RuntimeError) as error:
            self.json_response({'error': str(error)}, 400)


def main():
    manager = WebsiteTestManager()
    WebsiteTestHandler.manager = manager
    try:
        website.website_start(page='/tests/website-test.html', handler_class=WebsiteTestHandler,
                              app_mode=True, app_id='tea-website-test')
    finally:
        manager.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', help=argparse.SUPPRESS)
    parser.add_argument('--progress-file', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        sys.exit(worker(validate_test(json.loads(args.worker)), args.progress_file))
    try:
        main()
    except KeyboardInterrupt:
        print('Website tester stopped.')
