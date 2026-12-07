#!/usr/bin/env python3
"""Desktop launcher helper. Keep this in the project tools/ folder on the Pi."""
# Code written with assistance from OpenAI ChatGPT (Codex).
import argparse
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def show_error(message):
    # These display a dialog or notification, never a terminal window.
    if shutil.which("zenity"):
        subprocess.run(["zenity", "--error", "--title=Bob-omb Tea Maker", "--text=" + message])
        return
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror("Bob-omb Tea Maker", message)
        root.destroy()
        return
    except Exception:
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", "Bob-omb Tea Maker", message])


def choose_python(project, *, hardware=True):
    working = []
    # A virtual environment copied from a Mac will not work on the Pi; skip it.
    for name in (".venv/bin/python3", ".venv/bin/python", "venv/bin/python3", "venv/bin/python"):
        candidate = project / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            try:
                check = subprocess.run([str(candidate), "-c", "import sys"],
                                       capture_output=True, timeout=5)
                if check.returncode == 0:
                    working.append(str(candidate))
            except (OSError, subprocess.TimeoutExpired):
                pass
    working.append(sys.executable)
    if hardware and sys.platform.startswith("linux"):
        # Prefer an environment containing every hardware dependency, rather
        # than choosing GPIO support while silently losing the expander library.
        probes = (
            "import board, busio, adafruit_aw9523, adafruit_lis3dh, digitalio, lgpio, smbus2; "
            "import RPi.GPIO as GPIO; assert hasattr(GPIO, 'lgpio'); "
            "assert hasattr(board, 'SCL') and hasattr(board, 'SDA')",
            "import board, busio, adafruit_aw9523; assert hasattr(board, 'SCL') and hasattr(board, 'SDA')",
            "import RPi.GPIO as GPIO; assert hasattr(GPIO, 'lgpio'), 'Pi 5 requires rpi-lgpio'",
        )
        for probe in probes:
            for candidate in dict.fromkeys(working):
                try:
                    check = subprocess.run([candidate, "-c", probe], capture_output=True, timeout=5)
                    if check.returncode == 0:
                        return candidate
                except (OSError, subprocess.TimeoutExpired):
                    pass
    return working[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", choices=("main.py", "website.py", "demo.py", "tests/demo.py", "tests/website_test.py", "tools/component_test.py", "tools/app_menu.py", "tools/log_viewer.py"))
    parser.add_argument("--report", action="store_true", help="generate GPIO report in log viewer")
    parser.add_argument("--check", action="store_true", help="print paths without running the project")
    args = parser.parse_args()
    # Existing desktop copies may still request the old demo path.
    if args.script == "demo.py":
        args.script = "tests/demo.py"
    project = Path(__file__).resolve().parents[1]
    if not all((project / name).is_file() for name in ("main.py", "website.py", "JScratch/canvas.html")):
        show_error("Keep tools/pi_launcher.py inside the project, with main.py, website.py and JScratch at its root.")
        return 1
    if not (project / args.script).is_file():
        show_error("Missing script: " + str(project / args.script))
        return 1
    python = choose_python(project, hardware=args.script in ("main.py", "tools/component_test.py", "tests/website_test.py"))
    if args.check:
        print("Project:", project)
        print("Python:", python)
        print("Script:", project / args.script)
        return 0

    state_dir = Path.home() / ".cache" / "bob-omb-tea"
    state_dir.mkdir(parents=True, exist_ok=True)
    log_path = state_dir / (Path(args.script).stem + ".log")
    # All program shortcuts share a lock so they cannot both take port 8000.
    lock_name = {"tools/app_menu.py":"app-menu.lock", "tools/log_viewer.py":"log-viewer.lock"}.get(args.script,"launcher.lock")
    with (state_dir / lock_name).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            show_error("The tea maker or website is already running. Close it before opening the other shortcut.")
            return 1
        try:
            with log_path.open("a", encoding="utf-8") as log:
                log.write("\n--- " + time.strftime("%Y-%m-%d %H:%M:%S") + " | " + args.script + " ---\n")
                log.write("Python: " + python + "\n")
                log.flush()
                process = subprocess.Popen([python, "-u", str(project / args.script)] + (["--report"] if args.report else []),
                                           cwd=str(project), stdout=log, stderr=log,
                                           start_new_session=True)
                return_code = process.wait()
            if return_code:
                show_error("The program stopped with an error.\n\nSee the log:\n" + str(log_path))
            return return_code
        except OSError as error:
            show_error("Could not start the program:\n" + str(error) + "\n\nLog: " + str(log_path))
            return 1


if __name__ == "__main__":
    sys.exit(main())
