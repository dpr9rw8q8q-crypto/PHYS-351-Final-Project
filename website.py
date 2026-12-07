from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import os
import re
import json
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

# Modifed with ChatGPT to add direct Pi SSH server running.
# Added support so tests can be done on a local computer when not on Pi.
# Command for I2C check: i2cdetect -y 1


HOST = "localhost"
PORT = 8000
ROOT = Path(__file__).resolve().parent
APP_ID = "tea-maker-kiosk"
OUTPUT = "SPI-1"
# Keep Chromium animation independent of a slow SPI output refresh clock.
PI_FRAME_PACING = True
RESULTS = ROOT / "JScratch" / "results.txt"


# Shared by the main hardware loop and HTTP threads; no GPIO runs in a request.
PROGRESS_LOCK = threading.Lock()
PROGRESS = {"section":"idle", "stage":"idle", "message":"Waiting for a customer", "customer_id":0, "percent":0,
            "leveling":None, "demo":False, "busy":False, "duration":0, "end_percent":0, "started":0}


def update_progress(stage, message, percent=0, *, busy=True, duration=0, end_percent=None, customer=False, section=None, demo=None, leveling=None):
    with PROGRESS_LOCK:
        if demo is not None:
            PROGRESS["demo"] = demo
        if customer:
            PROGRESS["customer_id"] += 1
        if section is None:
            section = {"idle":"idle", "ready":"ordering", "complete":"complete"}.get(stage, "progress")
        PROGRESS.update(leveling=leveling, section=section, stage=stage, message=message, percent=percent, busy=busy,
                        duration=duration, end_percent=percent if end_percent is None else end_percent,
                        started=time.monotonic())


def get_progress():
    with PROGRESS_LOCK:
        state = PROGRESS.copy()
    if state["duration"] > 0:
        fraction = min(1, max(0, (time.monotonic() - state["started"]) / state["duration"]))
        state["percent"] += (state["end_percent"] - state["percent"]) * fraction
    if state["demo"]:
        state["message"] = "DEMO · " + state["message"]
    return {key:state[key] for key in ("section", "stage", "message", "percent", "busy", "customer_id", "leveling")}


class OrderRequestHandler(SimpleHTTPRequestHandler):
    results_lock = threading.Lock()

    def log_request(self, code="-", size="-"):
        # Progress polling is frequent. Keep the error log free of successful GETs.
        if str(code).isdigit() and int(code) >= 400:
            super().log_request(code, size)

    def do_GET(self):
        if self.path == "/api/progress":
            body = json.dumps(get_progress()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/api/quit":
            expected = f"{HOST}:{self.server.server_port}"
            if (self.headers.get("Origin") != "http://" + expected
                    or self.headers.get("Host") != expected):
                self.send_error(403, "Quit must come from the local tea maker page.")
                return
            stop_event = getattr(self.server, "stop_event", None)
            if stop_event is None:
                self.send_error(503, "Shutdown is unavailable on this server.")
                return
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            self.wfile.flush()
            stop_event.set()
            if getattr(self.server, "runs_machine", False):
                # Like Ctrl+C: interrupt the main thread even during a long sleep.
                # Its finally blocks switch outputs off before the program exits.
                os.kill(os.getpid(), signal.SIGINT)
            return
        if self.path == "/api/begin":
            expected_origin = f"http://{HOST}:{self.server.server_port}"
            if self.headers.get("Origin") != expected_origin:
                self.send_error(403)
                return
            if get_progress()["section"] != "intro":
                self.send_error(409, "Wait for customer detection")
                return
            callback = getattr(self.server, "begin_callback", None)
            if callback is not None:
                callback()
            else:
                update_progress("ready", "Choose your drink", busy=False, section="ordering")
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path != "/api/order":
            self.send_error(404)
            return
        expected_origin = f"http://{HOST}:{self.server.server_port}"
        if (self.headers.get("Origin") != expected_origin
                or self.headers.get("Host") != f"{HOST}:{self.server.server_port}"):
            self.send_error(403, "Orders must come from the local tea maker page.")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError("Invalid order size.")
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Send orders as JSON.")
            order = json.loads(self.rfile.read(length))
            if not isinstance(order, dict) or set(order) != {"beverage", "sugar", "size"}:
                raise ValueError("Invalid order fields.")
            if (order["beverage"] not in ("water", "syrup1", "syrup2")
                    or type(order["sugar"]) is not int
                    or order["sugar"] not in (0, 25, 50, 75, 100)
                    or order["size"] not in ("small", "medium", "large")):
                raise ValueError("Invalid order selections.")
        except (ValueError, UnicodeDecodeError) as error:
            self.send_error(400, str(error))
            return
        try:
            # Serialize submissions and replace the single current order.
            with self.results_lock:
                state = get_progress()
                if state["busy"] or state["section"] != "ordering":
                    self.send_error(409, "Waiting for customer detection or finishing a drink")
                    return
                update_progress("queued", "Order received. Getting ready…", 0)
                self.save_order(order)
        except OSError as error:
            update_progress("error", "Could not save your order. Please retry.", busy=False)
            print(f"Could not save order to {RESULTS}: {error}", file=sys.stderr)
            self.send_error(500, "Could not write results.txt. Check the Pi terminal.")
            return
        if getattr(self.server, "order_callback", None) is not None:
            self.server.order_callback(order)
        else:
            update_progress("complete", "Order saved. Start main.py to run the machine.", 100, busy=False)
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def save_order(self, order):
        # Replace atomically so main.py never reads an incomplete order.
        temporary = RESULTS.with_suffix(".txt.tmp")
        try:
            with temporary.open("w", encoding="utf-8") as results:
                json.dump(order, results)
                results.write("\n")
                results.flush()
                os.fsync(results.fileno())
            temporary.replace(RESULTS)
        finally:
            temporary.unlink(missing_ok=True)


def desktop_environment():
    """Find this user's local Wayland desktop when started over Pi Connect."""
    env = os.environ.copy()
    runtime = Path(f"/run/user/{os.getuid()}")
    sockets = sorted(
        path for path in runtime.glob("wayland-*")
        if stat.S_ISSOCK(path.stat().st_mode)
    )
    if not sockets and env.get("DISPLAY"):
        env["XDG_SESSION_TYPE"] = "x11"
        env.pop("WAYLAND_DISPLAY", None)
        return env
    if not sockets:
        raise RuntimeError("Log into the Pi desktop first, then run website.py as pi.")
    selected = None
    for path in sockets:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.connect(str(path))
            selected = path
            break
        except OSError:
            continue
    if selected is None:
        raise RuntimeError("Could not connect to the Pi's Wayland desktop.")
    env["XDG_RUNTIME_DIR"] = str(runtime)
    env["WAYLAND_DISPLAY"] = selected.name
    env["XDG_SESSION_TYPE"] = "wayland"
    env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/bus"
    return env


def select_touchscreen(names):
    if OUTPUT in names:
        return OUTPUT
    for name in names:
        if name.startswith(("SPI-", "DSI-", "DPI-")):
            return name
    raise RuntimeError(f"Pi touchscreen not found. Enabled outputs: {', '.join(names) or 'none'}. Set website.OUTPUT to the panel's actual output name. Refusing to use the monitor.")


def touchscreen_output(env):
    """Choose only a confirmed panel; never silently fall back to HDMI."""
    try:
        result = subprocess.run(["wlr-randr", "--json"], env=env,
                                capture_output=True, text=True, check=True, timeout=3)
        outputs = [item["name"] for item in json.loads(result.stdout)
                   if isinstance(item, dict) and item.get("enabled") and isinstance(item.get("name"), str)]
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError) as error:
        raise RuntimeError("Cannot verify the Pi output. Install wlr-randr and use the Pi's labwc desktop.") from error
    return select_touchscreen(outputs)


def x11_touchscreen_geometry(env):
    """Find the physical panel's X11 position without changing monitor settings."""
    try:
        result = subprocess.run(["xrandr", "--query"], env=env,
                                capture_output=True, text=True, check=True, timeout=3)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("Cannot locate the Pi screen under X11. Install xrandr and wmctrl.") from error
    outputs = {}
    for line in result.stdout.splitlines():
        match = re.match(r"^(\S+) connected(?: primary)? (\d+)x(\d+)([+-]\d+)([+-]\d+)", line)
        if match:
            name,width,height,x,y = match.groups()
            outputs[name] = (int(x),int(y),int(width),int(height))
    name = select_touchscreen(list(outputs))
    return name,outputs[name]


def x11_app_windows(identifier, env):
    try:
        result = subprocess.run(["wmctrl", "-lx"], env=env,
                                capture_output=True, text=True, check=True, timeout=3)
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("X11 screen targeting requires wmctrl. No window was intentionally opened on the monitor.") from error
    return [parts[0] for line in result.stdout.splitlines()
            if len(parts := line.split(None,4)) >= 3
            and identifier.casefold() in parts[2].casefold().split('.')
            and re.fullmatch(r"0x[0-9a-fA-F]+", parts[0])]


def place_x11_window(identifier, geometry, env, previous):
    deadline = time.monotonic()+5
    while time.monotonic()<deadline:
        windows = [item for item in x11_app_windows(identifier,env) if item not in previous]
        if windows:
            window = windows[-1]
            x,y,width,height = geometry
            for options in (["-b","remove,fullscreen"],
                            ["-b","remove,maximized_vert,maximized_horz"],
                            ["-e",f"0,{x},{y},{width},{height}"],
                            ["-b","add,fullscreen"]):
                subprocess.run(["wmctrl","-i","-r",window,*options],env=env,check=True,timeout=3)
            return
        time.sleep(.1)
    raise RuntimeError("New browser window was not found for placement on the Pi screen.")


def configure_touchscreen_window(output=OUTPUT, identifier=None):
    """Add one labwc window rule, keeping touch calibration and other settings."""
    identifier = identifier or APP_ID
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    config = config_home / "labwc" / "rc.xml"
    config.parent.mkdir(parents=True, exist_ok=True)
    if config.exists():
        tree = ET.parse(config)
        backup = config.with_name("rc.xml.before-tea-maker")
        if not backup.exists():
            shutil.copy2(config, backup)
    else:
        tree = ET.ElementTree(ET.Element("labwc_config"))
    root = tree.getroot()
    if root.tag != "labwc_config":
        raise RuntimeError(f"Unexpected labwc configuration format in {config}")
    rules = root.find("windowRules")
    if rules is None:
        rules = ET.SubElement(root, "windowRules")
    for rule in list(rules):
        if rule.get("identifier") == identifier:
            rules.remove(rule)
    rule = ET.SubElement(rules, "windowRule", identifier=identifier)
    ET.SubElement(rule, "action", name="UnsetFullscreen")
    ET.SubElement(rule, "action", name="MoveToOutput", output=output)
    ET.SubElement(rule, "action", name="AutoPlace", policy="center")
    ET.SubElement(rule, "action", name="SetFullscreen")
    temporary = config.with_name("rc.xml.tea-maker.tmp")
    tree.write(temporary, encoding="utf-8", xml_declaration=True)
    temporary.replace(config)
    subprocess.run(
        ["pkill", "-HUP", "-u", str(os.getuid()), "-x", "labwc"],
        check=True,
    )


def find_browser():
    """Prefer Chromium, then Google Chrome, including macOS app installations."""
    candidates = ["chromium", "chromium-browser"]
    if sys.platform == "darwin":
        candidates.extend([
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            str(Path.home() / "Applications/Chromium.app/Contents/MacOS/Chromium"),
        ])
    candidates.extend(["google-chrome", "google-chrome-stable", "chrome"])
    if sys.platform == "darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        ])
    for candidate in candidates:
        browser = shutil.which(candidate)
        if browser:
            return browser
    raise RuntimeError("Install Chromium or Google Chrome to open the tea maker.")


def website_start(on_order=None, stop_event=None, on_begin=None, *, page="/JScratch/canvas.html", handler_class=OrderRequestHandler, app_mode=True, app_id=None):
    if not (ROOT / "JScratch" / "canvas.html").is_file():
        raise RuntimeError("Keep website.py next to the JScratch folder.")
    stop_event = stop_event if stop_event is not None else threading.Event()
    app_id = app_id or APP_ID
    browser = find_browser()
    on_mac = sys.platform == "darwin"
    env = os.environ.copy() if on_mac else desktop_environment()
    handler = partial(handler_class, directory=str(ROOT))
    with ThreadingHTTPServer((HOST, PORT), handler) as server:
        server.stop_event = stop_event
        server.runs_machine = on_order is not None
        server.order_callback = on_order
        server.begin_callback = on_begin
        server.timeout = 0.2
        RESULTS.touch(exist_ok=True)
        screen_output = OUTPUT
        x11_geometry = None
        previous_windows = []
        if not on_mac:
            if env.get("XDG_SESSION_TYPE") == "wayland":
                screen_output = touchscreen_output(env)
                # Placement is required: failure must not send the app to HDMI.
                configure_touchscreen_window(screen_output, app_id)
            else:
                screen_output,x11_geometry = x11_touchscreen_geometry(env)
                previous_windows = x11_app_windows(app_id,env)
        profile = Path.home() / ".config" / app_id
        if not (ROOT / page.split("?",1)[0].lstrip("/")).is_file():
            raise RuntimeError(f"Missing menu page: {page}")
        url = f"http://{HOST}:{PORT}{page}"
        command = [
            browser,
            f"--class={app_id}",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-session-crashed-bubble",
            url,
        ]
        command.insert(-1, "--new-window")
        if app_mode:
            command[-1] = "--app=" + url
            if on_mac:
                command.insert(-1, "--start-maximized")
        if not on_mac and PI_FRAME_PACING and page.split("?",1)[0] == "/JScratch/canvas.html":
            command.insert(1, "--disable-frame-rate-limit")
        if not on_mac:
            command.insert(1, "--ozone-platform=" + ("wayland" if env.get("XDG_SESSION_TYPE") == "wayland" else "x11"))
            command.insert(-1, "--kiosk")
            if x11_geometry is not None:
                x,y,width,height = x11_geometry
                command.insert(-1, f"--window-position={x+2},{y+2}")
                command.insert(-1, f"--window-size={width},{height}")
        log_path = Path.home() / ".cache" / "tea-maker-browser.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a") as log:
            process = subprocess.Popen(command, env=env, stdout=log, stderr=log)
        display = "JScratch canvas on Mac" if on_mac else f"fullscreen on {screen_output}"
        print(f"Serving {url}\nOpening {display}. Browser log: {log_path}")
        try:
            if x11_geometry is not None:
                place_x11_window(app_id,x11_geometry,env,previous_windows)
            while not stop_event.is_set():
                if process.poll() not in (None, 0):
                    raise RuntimeError(f"Browser exited with an error. See {log_path}")
                server.handle_request()
        except KeyboardInterrupt:
            print("\nServer stopped.")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()



def main():
    try:
        website_start()
    except (OSError, RuntimeError, ET.ParseError, subprocess.SubprocessError) as error:
        print(f"Could not start tea maker: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
