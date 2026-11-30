"""Exit requests stop the machine through its normal Ctrl+C cleanup path."""
from functools import partial
from pathlib import Path
import signal
import sys
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import website


class QuitTests(unittest.TestCase):
    def request_quit(self, machine, valid_origin=True):
        with website.ThreadingHTTPServer(('localhost', 0), partial(website.OrderRequestHandler, directory=str(website.ROOT))) as server:
            server.stop_event = threading.Event()
            server.runs_machine = machine
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                base = f'http://localhost:{server.server_port}'
                with patch.object(website.os, 'kill') as kill:
                    request = Request(base+'/api/quit', data=b'', headers={'Origin':base if valid_origin else 'https://example.com'})
                    if valid_origin:
                        with urlopen(request, timeout=2) as response:
                            self.assertEqual(response.status, 204)
                        self.assertTrue(server.stop_event.wait(1))
                        # Wait for the handler to finish after sending its response.
                        server.shutdown()
                        server.server_close()
                        if machine:
                            kill.assert_called_once_with(website.os.getpid(), signal.SIGINT)
                        else:
                            kill.assert_not_called()
                    else:
                        with self.assertRaises(HTTPError) as error:
                            urlopen(request, timeout=2)
                        self.assertEqual(error.exception.code, 403)
                        self.assertFalse(server.stop_event.is_set())
                        kill.assert_not_called()
            finally:
                server.shutdown()
                worker.join(2)

    def test_machine_quit_interrupts_main_for_cleanup(self):
        self.request_quit(True)

    def test_website_only_quit_sets_stop_event(self):
        self.request_quit(False)

    def test_foreign_page_cannot_quit(self):
        self.request_quit(True, valid_origin=False)
