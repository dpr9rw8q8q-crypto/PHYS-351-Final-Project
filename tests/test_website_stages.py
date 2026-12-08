"""Independent website stages, real helper reuse, Stop, and progress transport."""
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch, call

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests import website_test as app


class WebsiteStageTests(unittest.TestCase):
    def test_each_sensor_stage_stops_without_running_other_components(self):
        for section,method in [('ultrasonic','wait_for_customer'),('leveling','wait_for_level')]:
            with self.subTest(section=section), patch.object(app,'TestSession') as session, \
                 patch.object(app.backend,'prepare_drink') as prepare, patch.object(app.backend,'update_progress'):
                app.run_stage(app.validate_test({'section':section}))
                getattr(session.return_value,method).assert_called_once_with(app.SETTINGS)
                other='wait_for_level' if section=='ultrasonic' else 'wait_for_customer'
                getattr(session.return_value,other).assert_not_called()
                session.return_value.wait_for_prepare_press.assert_not_called()
                prepare.assert_not_called()

    def test_making_skips_detection_leveling_and_rgb_confirmation(self):
        drink=Mock()
        @contextmanager
        def prepare(settings,recipe):
            self.assertIs(settings,app.SETTINGS)
            self.assertEqual(recipe,dict(water=app.SETTINGS.water_seconds['medium'],
                                         syrup1=app.SETTINGS.syrup_seconds['syrup1']*.25,syrup2=0))
            yield drink
        with patch.object(app,'TestSession') as session, patch.object(app.backend,'prepare_drink',side_effect=prepare), \
             patch.object(app.backend,'update_progress') as progress:
            app.run_stage(app.validate_test(dict(section='making',order=dict(beverage='syrup1',size='medium',sugar=25))))
        session.assert_not_called()
        session.return_value.wait_for_customer.assert_not_called()
        session.return_value.wait_for_level.assert_not_called()
        session.return_value.wait_for_prepare_press.assert_not_called()
        self.assertEqual(drink.method_calls,[call.dispense('water'),call.dispense('syrup1'),call.dispense('syrup2'),call.stir()])
        self.assertEqual(progress.call_args.args[0],'complete')

    def test_test_session_never_sets_up_or_reads_rgb(self):
        sensor=Mock();sensor.read_distance.return_value=.1
        with patch.object(app.backend,'RGBLight') as rgb, patch.object(app.backend,'HCSR04',return_value=sensor), \
             patch.object(app.backend,'update_progress'), patch.object(app.backend.time,'sleep'):
            app.run_stage({'section':'ultrasonic'},replace(app.SETTINGS,idle_seconds=0))
        rgb.assert_not_called()
        rgb.return_value.setup_pins.assert_not_called()
        rgb.return_value.set_color.assert_not_called()
        rgb.return_value.is_pressed.assert_not_called()
        sensor.close.assert_called_once()

    def test_invalid_sections_and_drink_options_rejected(self):
        for data in (None,[],{'section':'everything'},{'section':'making','order':{}},
                     {'section':'making','order':dict(beverage='sugar',size='small',sugar=50)}):
            with self.subTest(data=data),self.assertRaises(ValueError):app.validate_test(data)

    def test_sensor_test_does_not_depend_on_valve_calibration(self):
        with patch.object(app,'SETTINGS',replace(app.SETTINGS,water_seconds={'small':float('nan')})):
            self.assertEqual(app.validate_test({'section':'leveling'})['section'],'leveling')

    def test_manager_uses_isolated_worker_rejects_overlap_and_interrupts_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager=app.WebsiteTestManager(Path(tmp)/'test.log')
            process=Mock();process.poll.return_value=None
            with patch.object(app.subprocess,'Popen',return_value=process) as launch:
                manager.start({'section':'leveling'})
                command=launch.call_args.args[0]
                self.assertEqual(command[:3],[sys.executable,'-u',str(Path(app.__file__).resolve())])
                self.assertEqual(json.loads(command[4])['section'],'leveling')
                with self.assertRaisesRegex(ValueError,'Stop the current'):manager.start({'section':'making'})
                manager.stop();manager.stop()
                process.send_signal.assert_called_once_with(signal.SIGINT)
                process.poll.return_value=0
                self.assertFalse(manager.status()['running'])
            manager.close()

    def test_worker_updates_real_leveling_display_and_stop_closes_only_sensor(self):
        script='''
import json,sys
from pathlib import Path
from unittest.mock import patch
from tests import website_test as app
class Sensor:
    def setup_pins(self, **kwargs): pass
    def read_acceleration(self): return .4, 0, 1
    def close(self): print('ACCEL_CLOSED',flush=True)
with patch.object(app.backend,'LIS3DH',Sensor), patch.object(app.backend,'SolenoidValve',side_effect=AssertionError('Valve used')), patch.object(app.backend,'HCSR04',side_effect=AssertionError('Ultrasonic used')), patch.object(app.backend,'DCMotor',side_effect=AssertionError('Motor used')):
    sys.exit(app.worker({'section':'leveling'},Path(sys.argv[1])))
'''
        with tempfile.TemporaryDirectory() as tmp:
            manager=app.WebsiteTestManager(Path(tmp)/'worker.log')
            manager.selection={'section':'leveling'}
            with manager.log_path.open('w') as log:
                manager.process=subprocess.Popen([sys.executable,'-u','-c',script,str(manager.progress_file)],
                                                  cwd=app.ROOT,stdout=log,stderr=subprocess.STDOUT)
            try:
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    state=manager.progress()
                    if (state.get('leveling') or {}).get('x')==.4:break
                    time.sleep(.01)
                self.assertEqual(state['leveling']['x'],.4)
                self.assertEqual(state['message'],'Teamaker is not leveled')
                manager.stop()
                self.assertEqual(manager.process.wait(timeout=5),0)
                self.assertIn('ACCEL_CLOSED',manager.log_path.read_text())
                self.assertEqual(manager.progress()['stage'],'error')
            finally:manager.close()

    def test_http_returns_progress_and_blocks_continuing_to_next_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager=app.WebsiteTestManager(Path(tmp)/'log')
            class Handler(app.WebsiteTestHandler): pass
            Handler.manager=manager
            server=ThreadingHTTPServer(('localhost',0),partial(Handler,directory=str(app.ROOT)))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            connection=HTTPConnection(*server.server_address,timeout=3)
            origin='http://localhost:'+str(server.server_port)
            try:
                connection.request('GET','/api/website-test/settings')
                response=connection.getresponse();settings=json.loads(response.read())
                self.assertEqual(settings['sensor_trig'],app.SETTINGS.sensor_trig)
                for path in ('/api/begin','/api/order'):
                    connection.request('POST',path,'{}',headers={'Origin':origin,'Host':'localhost:'+str(server.server_port),'Content-Type':'application/json'})
                    response=connection.getresponse();response.read();self.assertEqual(response.status,409)
                connection.request('POST','/api/website-test/start','{}',headers={'Origin':'https://example.com'})
                response=connection.getresponse();response.read();self.assertEqual(response.status,403)
                connection.request('GET','/api/progress')
                response=connection.getresponse();state=json.loads(response.read())
                self.assertEqual(state['stage'],'idle')
            finally:
                connection.close();server.shutdown();server.server_close();thread.join(timeout=3);manager.close()
