"""Read-only Pi touchscreen diagnostics. No GPIO writes, grabs, or driver resets.

Run on the Pi: sudo python3 tests/touchscreen_test.py --seconds 15
For comparison, run once normally and once after a screen-only cold start.
"""
import argparse
from collections import Counter
import errno
import os
from pathlib import Path
import re
import select
import struct
import subprocess
import sys
import time

# Linux input_event uses native longs for timestamps on the Pi's native ABI.
EVENT = struct.Struct('llHHi')
EV_KEY, EV_ABS, BTN_TOUCH = 1, 3, 330


def interrupt_count(text):
    """Sum all CPU counters for ADS7846; None means no matching IRQ exists."""
    total, found = 0, False
    for line in text.splitlines():
        if 'ads7846' not in line.lower() or ':' not in line:
            continue
        found = True
        for word in line.split(':', 1)[1].split():
            if not word.isdecimal():
                break
            total += int(word)
    return total if found else None


def find_touchscreens(root=Path('/sys/class/input')):
    devices = []
    for event in sorted(root.glob('event*')):
        try:
            name = (event / 'device/name').read_text().strip()
        except OSError:
            continue
        if 'ads7846' in name.lower():
            devices.append((Path('/dev/input') / event.name, name))
    return devices


def run_command(args):
    print('\n$ ' + ' '.join(args), flush=True)
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f'Unavailable: {error}')
        return
    print(result.stdout.strip() or '(no output)')
    if result.stderr.strip():
        print(result.stderr.strip())
    if result.returncode:
        print(f'Exit status: {result.returncode}')


def irq_snapshot():
    try:
        return interrupt_count(Path('/proc/interrupts').read_text())
    except OSError:
        return None


def conclusion(irq_delta, counts):
    if counts['absolute'] or counts['touch']:
        return ('Raw touch readings reached Linux. If the desktop/website still does not '
                'respond, investigate input mapping or application handling.')
    if irq_delta is not None and irq_delta > 0:
        return ('Touch interrupts arrived but no raw touch readings arrived. Check the '
                'touch SPI contacts (GPIO9/physical 21 and GPIO7/physical 26), '
                'controller/panel readings, and other processes grabbing the input device. '
                'This does not establish which cause is responsible.')
    return ('No raw touch readings arrived. If you pressed/released the screen during '
            'the test, check the interrupt connection (GPIO17/physical 11), '
            'controller/driver state, power, and screen/header seating. '
            'Missing IRQ information is not proof that the interrupt failed.')


def monitor(device, seconds):
    fd = os.open(device, os.O_RDONLY | os.O_NONBLOCK)
    counts, pending = Counter(), b''
    try:
        before = irq_snapshot()
        print(f'\nFor {seconds:g} seconds, press, release, and drag on the screen.', flush=True)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], min(.25, max(0, deadline-time.monotonic())))
            if not ready:
                continue
            try:
                data = os.read(fd, EVENT.size * 64)
            except OSError as error:
                if error.errno == errno.EAGAIN:
                    continue
                raise
            if not data:
                raise OSError('Input device stopped providing data.')
            pending += data
            while len(pending) >= EVENT.size:
                _, _, kind, code, value = EVENT.unpack(pending[:EVENT.size])
                pending = pending[EVENT.size:]
                if kind == EV_ABS:
                    counts['absolute'] += 1
                    print(f'ABS code={code} value={value}', flush=True)
                elif kind == EV_KEY and code == BTN_TOUCH:
                    counts['touch'] += 1
                    print('TOUCH ' + ('DOWN' if value else 'UP'), flush=True)
        after = irq_snapshot()
    finally:
        os.close(fd)
    delta = after-before if before is not None and after is not None and after >= before else None
    print(f'\nInterrupt count: {before} -> {after}; increase: {delta}')
    print(f'Raw events: absolute={counts["absolute"]}, touch={counts["touch"]}')
    print(conclusion(delta, counts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=15, choices=range(1,61), metavar='1..60')
    args = parser.parse_args()
    if not sys.platform.startswith('linux') or os.geteuid() != 0:
        parser.error('Run this on the Pi with sudo; it reads GPIO status, kernel logs, and input events.')
    print('Touchscreen diagnostics: READ ONLY. No pin changes or exclusive input grabs.')
    print('Machine:', os.uname().nodename, 'Kernel:', os.uname().release)
    run_command(['pinctrl', 'get', '7-11'])
    run_command(['pinctrl', 'get', '17'])
    for spi in sorted(Path('/sys/bus/spi/devices').glob('spi*.*')):
        if (spi / 'driver').resolve().name == 'ads7846':
            print(f'\nController: {spi.name}')
            for attribute in ('disable', 'pen_down'):
                try:
                    print(f'{attribute}: {(spi/attribute).read_text().strip()}')
                except OSError as error:
                    print(f'{attribute}: unavailable ({error})')
    print('\nRelevant boot settings (sections shown; no configuration is changed):')
    for config in (Path('/boot/firmware/config.txt'), Path('/boot/config.txt')):
        if config.exists():
            print(config)
            for line in config.read_text().splitlines():
                stripped = line.strip()
                if stripped.startswith(('dtoverlay=', 'dtparam=spi', '[')):
                    print(stripped)
            break
    print('\nRelevant kernel messages:')
    try:
        log = subprocess.run(['dmesg'], capture_output=True, text=True, timeout=10)
        lines = [line for line in log.stdout.splitlines()
                 if re.search(r'ads7846|spi_sync|under.?voltage', line, re.I)]
        print('\n'.join(lines[-50:]) or log.stderr.strip() or '(none)')
    except (OSError, subprocess.TimeoutExpired) as error:
        print(error)
    devices = find_touchscreens()
    if not devices:
        print('\nNo ADS7846 input device found. Check the screen overlay and driver registration.')
        return 1
    for device, name in devices:
        print(f'\nInput device: {name}: {device}')
        run_command(['fuser', '-v', str(device)])
        print('Open processes are informational; desktop processes normally appear here.')
        monitor(device, args.seconds)
    print('\nPhysical isolation is manual: power off the Pi AND external supplies,')
    print('disconnect other components, reseat the screen, boot, and rerun this test.')
    print('Compare both reports; software cannot verify contacts, panel damage, or actual supply voltage.')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print('\nStopped. No GPIO or driver settings were changed.')
    except OSError as error:
        print(f'Cannot complete the test: {error}', file=sys.stderr)
        raise SystemExit(1)
