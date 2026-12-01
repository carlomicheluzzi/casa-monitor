#!/usr/bin/env python3
"""Install the kiosk in the current Raspberry user's home, after system packages."""
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home()
NODE_VERSION = 'v22.23.5'
SHARE = HOME / '.local/share/casa-control'


def command(*args):
    subprocess.run(args, check=True, cwd=ROOT, env=dict(os.environ, PATH=str(SHARE/'node/bin')+':'+os.environ['PATH']))


def write(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() != text:
        backup = path.with_name(path.name+'.before-casa-control')
        if not backup.exists():
            backup.write_bytes(path.read_bytes())
            backup.chmod(0o600)
    path.write_text(text)
    path.chmod(mode)


def main():
    if platform.system() != 'Linux' or platform.machine() != 'aarch64':
        raise SystemExit('Installer dedicato a Raspberry Pi OS 64 bit')
    SHARE.mkdir(parents=True, exist_ok=True, mode=0o700)
    archive = f'node-{NODE_VERSION}-linux-arm64.tar.xz'
    url = f'https://nodejs.org/dist/{NODE_VERSION}/'
    node = SHARE/'node'
    if not (node/'bin/node').exists():
        checksums = urllib.request.urlopen(url+'SHASUMS256.txt', timeout=30).read().decode()
        checksum = next(line.split()[0] for line in checksums.splitlines() if line.split()[-1] == archive)
        data = urllib.request.urlopen(url+archive, timeout=120).read()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise SystemExit('Checksum Node non valido')
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:xz') as tar:
            tar.extractall(SHARE, filter='data')
        (SHARE/f'node-{NODE_VERSION}-linux-arm64').rename(node)
        print('Node ARM64 installato e checksum verificato', flush=True)
    venv = ROOT/'.local/casa-control/venv'
    if not (venv/'bin/python').exists():
        command('python3', '-m', 'venv', str(venv))
    command(str(venv/'bin/python'), '-m', 'pip', 'install', '--disable-pip-version-check', '-r', 'casa_control/requirements.txt')
    matter = ROOT/'.local/casa-control/matter'
    matter.mkdir(parents=True, exist_ok=True)
    for name in ['package.json', 'package-lock.json']:
        write(matter/name, (ROOT/'casa_control'/name).read_text())
    command(str(node/'bin/npm'), 'ci', '--prefix', str(matter), '--ignore-scripts', '--no-audit', '--no-fund')
    preferences = SHARE/'chromium/Default/Preferences'
    if not preferences.exists():
        write(preferences, json.dumps({'translate': {'enabled': False},
                                      'intl': {'accept_languages': 'it-IT,it', 'selected_languages': 'it-IT,it'}}))
    units = HOME/'.config/systemd/user'
    write(units/'casa-control.service', f'''[Unit]
Description=Casa Control local home panel
StartLimitIntervalSec=0

[Service]
Type=exec
WorkingDirectory={ROOT}
Environment=PATH={node}/bin:/usr/local/bin:/usr/bin:/bin
Environment=PYTHONUNBUFFERED=1
ExecStart={venv}/bin/python -m casa_control.server
Restart=always
RestartSec=5
TimeoutStopSec=25
UMask=0077
NoNewPrivileges=yes

[Install]
WantedBy=default.target
''')
    write(units/'casa-control-kiosk.service', f'''[Unit]
Description=Casa Control touchscreen kiosk
StartLimitIntervalSec=0
After=casa-control.service
Wants=casa-control.service

[Service]
Type=exec
ExecStart=/bin/sh {ROOT}/casa_control/deploy/kiosk.sh
Restart=always
RestartSec=3
TimeoutStopSec=15
''')
    write(units/'casa-control-network.service', '''[Unit]
Description=Casa Control network settings on display

[Service]
Type=exec
ExecStart=/usr/bin/nm-connection-editor
''')
    autostart = HOME/'.config/labwc/autostart'
    previous = autostart.read_text() if autostart.exists() else '#!/bin/sh\n'
    marker = '# Casa Control kiosk'
    if marker not in previous:
        write(autostart, previous+f'''\n{marker}
systemctl --user import-environment WAYLAND_DISPLAY DISPLAY XDG_SESSION_TYPE XDG_CURRENT_DESKTOP
systemctl --user start casa-control-kiosk.service
''', 0o700)
    desktop = HOME/'Desktop/Casa Control.desktop'
    write(desktop, '''[Desktop Entry]
Type=Application
Name=Casa Control
Comment=Apri il pannello della casa
Exec=systemctl --user start casa-control-kiosk.service
Icon=preferences-system
Terminal=false
''', 0o700)
    command('systemctl', '--user', 'daemon-reload')
    command('systemctl', '--user', 'enable', '--now', 'casa-control.service')
    command('systemctl', '--user', 'start', 'casa-control-kiosk.service')
    write(SHARE/'installation.json', json.dumps({'project': str(ROOT), 'node': NODE_VERSION, 'hostname': platform.node()}, indent=2)+'\n')
    print('Casa Control e kiosk avviati. Autostart labwc configurato.', flush=True)


if __name__ == '__main__':
    main()
