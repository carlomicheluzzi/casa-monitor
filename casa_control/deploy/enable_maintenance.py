#!/usr/bin/env python3
"""One-time Casa Control backup installation on the Raspberry, after review.

The age identity must be generated and kept on Mac; pass only its recipient.
The backup agent is pinned outside release directories, like the updater, so
code rollback cannot remove the recovery command for an interrupted snapshot.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile


def atomic(path,text):
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.pending-')
    try:
        with os.fdopen(fd,'w') as f:f.write(text);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project',type=Path,required=True);p.add_argument('--recipient',required=True);a=p.parse_args()
    if platform.system()!='Linux' or platform.machine()!='aarch64':raise SystemExit('Installazione riservata al Raspberry Pi 64 bit')
    if not re.fullmatch('age1[0-9a-z]{58}',a.recipient):raise SystemExit('Destinatario age non valido')
    if not shutil.which('age'):raise SystemExit('Installare age dal repository Debian')
    root=a.project.resolve();share=Path.home()/'.local/share/casa-control';agent=share/'maintenance'
    python=root/'.local/casa-control/venv/bin/python';source=Path(__file__).resolve().parents[1]/'backup.py'
    if not python.is_file() or not (share/'updater/update.lock').exists():raise SystemExit('Attivare prima gli aggiornamenti firmati Casa Control')
    agent.mkdir(parents=True,exist_ok=True,mode=0o700)
    atomic(agent/'backup.py',source.read_text())
    config={'private':str(root/'.local'),'updater_lock':str(share/'updater/update.lock'),'recipient':a.recipient}
    atomic(agent/'config.json',json.dumps(config,indent=2)+'\n')
    atomic(agent/'installed.json',json.dumps({'backup_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'schema':1})+'\n')
    units=Path.home()/'.config/systemd/user';units.mkdir(parents=True,exist_ok=True)
    command=f'{python} {agent}/backup.py --config {agent}/config.json'
    unit=f'''[Unit]
Description=Casa Control encrypted coherent backup
After=casa-control.service

[Service]
Type=oneshot
ExecStart={command}
ExecStopPost={command} --recover
TimeoutStartSec=600
TimeoutStopSec=180
UMask=0077
NoNewPrivileges=yes
'''
    timer='''[Unit]
Description=Casa Control daily backup with retries

[Timer]
OnBootSec=8min
OnUnitInactiveSec=30min
RandomizedDelaySec=90

[Install]
WantedBy=timers.target
'''
    atomic(units/'casa-control-backup.service',unit);atomic(units/'casa-control-backup.timer',timer)
    data=root/'.local/casa-control';data.mkdir(parents=True,exist_ok=True,mode=0o700)
    status=data/'backup-status.json'
    if not status.exists():atomic(status,json.dumps({'enabled':True,'phase':'waiting','message':'Backup automatico configurato; prima copia in attesa.'})+'\n')
    subprocess.run(['systemctl','--user','daemon-reload'],check=True)
    subprocess.run(['systemctl','--user','enable','--now','casa-control-backup.timer'],check=True)
    print('Backup configurato. La chiave privata rimane sul Mac. Avviare il servizio per la prima copia verificata.')


if __name__=='__main__':main()
