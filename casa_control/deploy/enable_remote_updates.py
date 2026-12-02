#!/usr/bin/env python3
"""One-time setup on the existing Raspberry. Release build pins these three values.

Run with the already installed Python venv; no sudo, pairing or data migration.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import urllib.request

SOURCE_COMMIT = '@SOURCE_COMMIT@'
UPDATER_SHA256 = '@UPDATER_SHA256@'
PUBLIC_KEY = '''@PUBLIC_KEY@'''


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, pending = tempfile.mkstemp(dir=path.parent, prefix='.pending-')
    with os.fdopen(fd, 'w') as stream:
        stream.write(content)
    os.replace(pending, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path.home()/'casa-control')
    args = parser.parse_args()
    if platform.system() != 'Linux' or platform.machine() != 'aarch64':
        raise SystemExit('Eseguire sul Raspberry Pi OS 64 bit, non sul Mac.')
    if SOURCE_COMMIT.startswith('@'):
        raise SystemExit('Usare enable-remote-updates.py della release firmata, non questo modello.')
    os.umask(0o077)
    root = args.project.resolve()
    python = root/'.local/casa-control/venv/bin/python'
    share = Path.home()/'.local/share/casa-control'
    agent = share/'updater'
    if not (root/'.local/home-inventory.json').is_file() or not python.exists() or not (share/'node/bin/node').exists():
        raise SystemExit('Installazione Casa Control esistente non trovata; nessun file privato modificato.')
    subprocess.run([str(python), '-c', 'from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey'], check=True)
    url = f'https://raw.githubusercontent.com/carlomicheluzzi/casa-monitor/{SOURCE_COMMIT}/casa_control/updater.py'
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=30) as response:
        source = response.read(100001)
    if len(source) > 100000 or hashlib.sha256(source).hexdigest() != UPDATER_SHA256:
        raise SystemExit('Sorgente updater non verificato.')
    # Never silently change an existing device's trust key.
    key_path = agent/'public-key.pem'
    if key_path.exists() and key_path.read_text() != PUBLIC_KEY:
        raise SystemExit('Chiave di aggiornamento già installata e diversa; verifica manuale richiesta.')
    write(agent/'updater.py', source.decode())
    write(key_path, PUBLIC_KEY)
    write(agent/'config.json', json.dumps({'project': str(root), 'share': str(share)}, indent=2)+'\n')
    units = Path.home()/'.config/systemd/user'
    # This agent is deliberately independent of current/.venv and release code.
    write(units/'casa-control-update.service', f'''[Unit]
Description=Casa Control signed Raspberry updates
[Service]
Type=oneshot
ExecStart={python} {agent}/updater.py --config {agent}/config.json
TimeoutStartSec=1800
UMask=0077
NoNewPrivileges=yes
''')
    write(units/'casa-control-update.timer', '''[Unit]
Description=Check Casa Control Raspberry channel every five minutes
[Timer]
OnBootSec=3min
OnUnitInactiveSec=5min
RandomizedDelaySec=30
Persistent=true
Unit=casa-control-update.service
[Install]
WantedBy=timers.target
''')
    def control(*parts):
        subprocess.run(['/usr/bin/systemctl', '--user', *parts], check=True)
    control('daemon-reload')
    control('enable', '--now', 'casa-control-update.timer')
    control('start', '--no-block', 'casa-control-update.service')
    print('Canale Raspberry abilitato. Il primo aggiornamento è in preparazione.')
    print('Verifica: systemctl --user status casa-control-update.service casa-control-update.timer')


if __name__ == '__main__':
    main()
