"""Local log viewer and cancel endpoint checks; no real hardware or browser."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools import log_viewer,component_test


class LogViewerTests(unittest.TestCase):
    def test_lists_only_logs_and_includes_browser_log(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(Path,'home',return_value=Path(tmp)):
            cache=Path(tmp)/'.cache/bob-omb-tea';cache.mkdir(parents=True)
            (cache/'main.log').write_text('one')
            (cache/'other.txt').write_text('two')
            (cache/'linked.log').symlink_to(cache/'other.txt')
            (cache.parent/'tea-maker-browser.log').write_text('browser')
            self.assertEqual(set(log_viewer.log_files()),{'main.log','browser.log'})

    def test_get_log_tail_and_reject_unlisted_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'main.log';path.write_text('A'*70000+'END')
            with patch.object(log_viewer,'log_files',return_value={'main.log':path}), \
                 ThreadingHTTPServer(('localhost',0),partial(log_viewer.LogHandler,directory=tmp)) as server:
                thread=threading.Thread(target=server.serve_forever);thread.start()
                try:
                    base=f'http://localhost:{server.server_port}'
                    with urlopen(base+'/api/logs') as response:self.assertEqual(json.load(response)['files'],['main.log'])
                    with urlopen(base+'/api/log?name=main.log') as response:data=json.load(response)
                    self.assertEqual(len(data['text']),64000)
                    self.assertTrue(data['text'].endswith('END'))
                    with self.assertRaises(HTTPError) as error:urlopen(base+'/api/log?name=../../secret')
                    self.assertEqual(error.exception.code,404)
                finally:server.shutdown();thread.join(2)

    def test_cancel_stops_test_before_closing_server(self):
        manager=Mock();events=[]
        manager.stop.side_effect=lambda:events.append('test stopped')
        with patch.object(component_test.TestHandler,'manager',manager), \
             ThreadingHTTPServer(('localhost',0),partial(component_test.TestHandler,directory=str(log_viewer.ROOT))) as server:
            server.stop_event=threading.Event();server.runs_machine=False
            thread=threading.Thread(target=server.serve_forever);thread.start()
            try:
                base=f'http://localhost:{server.server_port}'
                with urlopen(Request(base+'/api/quit',data=b'',headers={'Origin':base})) as response:
                    self.assertEqual(response.status,204)
                self.assertTrue(server.stop_event.wait(1))
                self.assertEqual(events,['test stopped'])
            finally:server.shutdown();thread.join(2)
