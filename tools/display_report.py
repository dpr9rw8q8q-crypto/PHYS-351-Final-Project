"""Read-only SPI/display diagnostics; no boot configuration or GPIO changes."""
import os
from pathlib import Path
import subprocess


def read(path):
    try:
        return Path(path).read_text(errors='replace').replace('\x00', '').strip()
    except OSError:
        return ''


def main():
    print('PI DISPLAY REPORT (read-only)')
    print('Model:', read('/proc/device-tree/model') or 'Not available')
    print('Session:', os.environ.get('XDG_SESSION_TYPE', 'unknown'))
    print('Wayland:', os.environ.get('WAYLAND_DISPLAY', 'unset'))
    print('X11:', os.environ.get('DISPLAY', 'unset'))
    for command in (['wlr-randr', '--json'], ['xrandr', '--query']):
        print('\n'+' '.join(command))
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=3)
            print((result.stdout+result.stderr).strip() or f'Exit {result.returncode}')
        except (OSError, subprocess.TimeoutExpired) as error:
            print(error)
    print('\nDisplay-related boot settings')
    for name in ('/boot/firmware/config.txt', '/boot/config.txt'):
        text = read(name)
        if not text:
            continue
        print(name)
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('[') or any(word in line.lower() for word in
                ('dtoverlay', 'dtparam=spi', 'display', 'hdmi', 'framebuffer', 'max_framebuffers')):
                print(' ', line)
    print('\nDRM connectors and drivers')
    for node in sorted(Path('/sys/class/drm').glob('card*')):
        status = read(node/'status')
        if status:
            print(node.name, status, '| modes:', read(node/'modes').replace('\n', ', '))
        driver = node/'device/driver'
        if driver.exists():
            print(node.name, 'driver:', driver.resolve().name)
    print('\nSPI devices (configured maximum clock, not measured bus speed)')
    for node in sorted(Path('/sys/bus/spi/devices').glob('spi*')):
        driver = node/'driver'
        print(node.name, 'driver:', driver.resolve().name if driver.exists() else 'unbound')
        print(' ', read(node/'modalias'))
        try:
            data = (node/'of_node/spi-max-frequency').read_bytes()
            print(' Maximum clock:', int.from_bytes(data, 'big'), 'Hz')
        except OSError:
            pass
    print('\nA moving mouse pointer does not measure canvas frame rate.')
    print('Compare the same animation on HDMI and SPI; report both results.')


if __name__ == '__main__':
    main()
