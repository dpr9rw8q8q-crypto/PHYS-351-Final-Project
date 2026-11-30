# Code written with assistance from OpenAI ChatGPT (Codex).
import importlib.util
import json
from pathlib import Path
from functools import partial
import sys
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from queue import Queue

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import website
spec = importlib.util.spec_from_file_location('progress_main', ROOT / 'main.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class ProgressTests(unittest.TestCase):
    def test_timed_progress_is_clamped(self):
        with patch.object(website.time, 'monotonic', return_value=10):
            website.update_progress('water', 'Dispensing water', 10, duration=4, end_percent=50)
        with patch.object(website.time, 'monotonic', return_value=12):
            self.assertEqual(website.get_progress()['percent'], 30)
        with patch.object(website.time, 'monotonic', return_value=100):
            self.assertEqual(website.get_progress()['percent'], 50)

    def test_customer_event_changes_only_on_arrival(self):
        before = website.get_progress()['customer_id']
        website.update_progress('idle', 'Waiting', busy=False)
        self.assertEqual(website.get_progress()['customer_id'], before)
        website.update_progress('ready', 'Welcome', busy=False, customer=True)
        self.assertEqual(website.get_progress()['customer_id'], before + 1)
        website.update_progress('water', 'Dispensing', 20)
        self.assertEqual(website.get_progress()['customer_id'], before + 1)

    def test_progress_endpoint_stays_live_and_rejects_duplicate_order(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(website, 'RESULTS', Path(tmp)/'results.txt'):
            website.update_progress('ready', 'Ready', busy=False)
            orders = Queue()
            with website.ThreadingHTTPServer(('localhost',0), partial(website.OrderRequestHandler,directory=str(ROOT))) as server:
                server.order_callback = orders.put
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    base = f'http://localhost:{server.server_port}'
                    began = threading.Event()
                    server.begin_callback = began.set
                    website.update_progress('ready','Welcome',busy=False,customer=True,section='intro')
                    begin_response = urlopen(Request(base+'/api/begin',data=b'',headers={'Origin':base}))
                    self.assertEqual(begin_response.status,204)
                    self.assertTrue(began.is_set())
                    self.assertEqual(website.get_progress()['section'],'intro')
                    # Only the main loop switches to ordering after the callback.
                    website.update_progress('ready','Choose options',busy=False,section='ordering')
                    order = {'beverage':'water','sugar':0,'size':'small'}
                    def submit():
                        return urlopen(Request(base+'/api/order',data=json.dumps(order).encode(),headers={'Origin':base,'Content-Type':'application/json'}))
                    self.assertEqual(submit().status,204)
                    self.assertEqual(orders.get(timeout=1),order)
                    website.update_progress('stirring','Stirring your drink',70,duration=3,end_percent=99)
                    response = urlopen(base+'/api/progress')
                    state = json.loads(response.read())
                    self.assertEqual(state['stage'],'stirring')
                    self.assertTrue(state['busy'])
                    self.assertEqual(response.headers['Cache-Control'],'no-store')
                    with self.assertRaises(HTTPError) as failure: submit()
                    self.assertEqual(failure.exception.code,409)
                    self.assertEqual(len(website.RESULTS.read_text().splitlines()),1)
                    website.update_progress('ready','Choose options',busy=False,section='ordering')
                    order = {'beverage':'syrup2','sugar':75,'size':'large'}
                    self.assertEqual(submit().status,204)
                    self.assertEqual(orders.get(timeout=1),order)
                    self.assertEqual(json.loads(website.RESULTS.read_text()),order)
                    self.assertEqual(len(website.RESULTS.read_text().splitlines()),1)
                finally:
                    server.shutdown();worker.join()
                    website.update_progress('ready','Ready',busy=False)


if __name__ == '__main__': unittest.main()
