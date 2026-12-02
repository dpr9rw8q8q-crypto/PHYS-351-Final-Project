"""Pi-targeted error-log and GPIO-report viewer with mouse-only scrolling."""
import json
from pathlib import Path
import subprocess
import sys
import threading
from urllib.parse import urlparse,parse_qs

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import website
REPORT_LOCK=threading.Lock()


def log_files():
    folder=Path.home()/'.cache/bob-omb-tea'
    files={p.name:p for p in folder.glob('*.log') if p.is_file() and not p.is_symlink()}
    browser=Path.home()/'.cache/tea-maker-browser.log'
    if browser.is_file() and not browser.is_symlink():files['browser.log']=browser
    return files


def generate_report():
    if not REPORT_LOCK.acquire(blocking=False):raise ValueError('GPIO report is already running.')
    try:
        folder=Path.home()/'.cache/bob-omb-tea'
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/'gpio_report.log').open('w',encoding='utf-8') as output:
            subprocess.run([sys.executable,str(ROOT/'tools/gpio_report.py')],cwd=ROOT,
                           stdout=output,stderr=output,timeout=15)
        with (folder/'display_report.log').open('w',encoding='utf-8') as output:
            subprocess.run([sys.executable,str(ROOT/'tools/display_report.py')],cwd=ROOT,
                           stdout=output,stderr=output,timeout=10)
    finally:REPORT_LOCK.release()


class LogHandler(website.OrderRequestHandler):
    def json_response(self,value,code=200):
        body=json.dumps(value).encode()
        self.send_response(code);self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)))
        self.end_headers();self.wfile.write(body)

    def do_GET(self):
        url=urlparse(self.path)
        if url.path=='/api/logs':
            self.json_response({'files':sorted(log_files())})
        elif url.path=='/api/log':
            name=parse_qs(url.query).get('name',[''])[0]
            path=log_files().get(name)
            if path is None:self.json_response({'error':'Choose a listed log.'},404);return
            try:
                with path.open('rb') as log:
                    log.seek(max(0,path.stat().st_size-64000));text=log.read().decode('utf-8',errors='replace')
                self.json_response({'text':text or 'No entries yet.'})
            except OSError as error:self.json_response({'error':str(error)},400)
        else:super().do_GET()

    def do_POST(self):
        if self.path!='/api/report':return super().do_POST()
        expected=f'{website.HOST}:{self.server.server_port}'
        if self.headers.get('Origin')!='http://'+expected or self.headers.get('Host')!=expected:
            self.send_error(403);return
        try:generate_report();self.json_response({'ok':True})
        except (OSError,ValueError,subprocess.TimeoutExpired) as error:self.json_response({'error':str(error)},400)


def main():
    website.PORT=8019
    if '--report' in sys.argv:generate_report()
    website.website_start(page='/tools/log-viewer.html'+('?report=1' if '--report' in sys.argv else ''),handler_class=LogHandler,
                          app_mode=True,app_id='tea-log-viewer')


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('Log viewer closed.')
