"""Mouse-only Pi app menu: all shortcuts on one 480x320 screen."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import website

APPS={'main':'main.py','demo':'demo.py','website':'website.py','components':'tools/component_test.py'}


class MenuHandler(website.OrderRequestHandler):
    selected=None

    def do_POST(self):
        if self.path!='/api/launch':
            return super().do_POST()
        expected=f'{website.HOST}:{self.server.server_port}'
        if self.headers.get('Origin')!='http://'+expected or self.headers.get('Host')!=expected:
            self.send_error(403);return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=256:raise ValueError('Invalid request.')
            choice=json.loads(self.rfile.read(length)).get('app')
            if not isinstance(choice,str) or choice not in (*APPS,'logs','report'):
                raise ValueError('Choose an available app.')
        except (ValueError,AttributeError):
            self.send_error(400);return
        type(self).selected=choice
        self.send_response(204);self.send_header('Content-Length','0');self.end_headers();self.wfile.flush()
        self.server.stop_event.set()


def launch(choice):
    opener='open' if sys.platform=='darwin' else 'xdg-open'
    if choice in APPS:
        # The menu's lock is separate from the hardware apps' shared lock.
        subprocess.Popen([sys.executable,str(ROOT/'tools/pi_launcher.py'),APPS[choice]],
                         cwd=ROOT,start_new_session=True)
    elif choice=='logs':
        folder=Path.home()/'.cache/bob-omb-tea'
        folder.mkdir(parents=True,exist_ok=True)
        subprocess.Popen([opener,str(folder)])
    elif choice=='report':
        folder=Path.home()/'.cache/bob-omb-tea'
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/'gpio_report.log'
        # Read-only report: write to a file and show it in the graphical viewer.
        with path.open('w',encoding='utf-8') as output:
            subprocess.run([sys.executable,str(ROOT/'tools/gpio_report.py')],cwd=ROOT,stdout=output,stderr=output)
        subprocess.Popen([opener,str(path)])


def main():
    MenuHandler.selected=None
    website.PORT=8018
    website.website_start(page='/tools/app-menu.html',handler_class=MenuHandler,
                          app_mode=True,app_id='tea-app-menu')
    # Close the menu browser before opening the selected app, so it is unobscured.
    if MenuHandler.selected is not None:
        launch(MenuHandler.selected)


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('App menu closed.')
