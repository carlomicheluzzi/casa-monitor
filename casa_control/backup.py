"""Pinned private backup agent. No device I/O; no automatic restore.

Run only after one-time installation on Casa Control. age identity stays on Mac;
Raspberry receives only its public recipient. Uses the updater lock and pauses
backend only for the coherent snapshot of Matter storage and SQLite.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import urllib.request

ID = re.compile(r'^casa-control-\d{8}T\d{6}Z-[0-9a-f]{8}$')
CONFIG_FILES = ('home-inventory.json','bticino/pairing.json','bticino/device-labels.json',
 'sonoff/device-keys.json','tado/device-labels.json','casa-control/settings.json',
 'casa-control/assignments.json','casa-control/rooms.json','casa-control/shutters.json',
 'casa-control/scene-memory.json','casa-control/scene-jobs.json','casa-control/insights-settings.json',
 'casa-control/firmware-status.json','casa-control/firmware-cloud-observations.json',
 'casa-control/electrolux-credentials.json','casa-control/electrolux-verification.json',
 'casa-control/bosch-verification.json')
MAX_OUTBOX = 1024**3


def read(path):
    try: return json.loads(Path(path).read_text())
    except (ValueError,OSError): return {}


def atomic(path,value):
    path = Path(path); path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,tmp = tempfile.mkstemp(dir=path.parent,prefix='.pending-')
    try:
        with os.fdopen(fd,'w') as f: json.dump(value,f); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()


def ctl(*args):
    subprocess.run(['/usr/bin/systemctl','--user',*args],check=True,timeout=45,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def ready():
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:8780/api/update-readiness',timeout=4) as r:
        return json.loads(r.read(1024)).get('ready') is True


def copy_snapshot(private, destination):
    """Caller has stopped backend. Reject links and copy only explicit data."""
    private=Path(private).resolve(); destination=Path(destination)
    files=[]
    for name in CONFIG_FILES:
        p=private/name
        if p.exists(): files.append((name,p))
    storage=private/'tado/storage'
    if storage.exists():
        if storage.is_symlink(): raise ValueError('Storage collegato non consentito')
        for p in storage.rglob('*'):
            if p.is_symlink(): raise ValueError('Link nello storage non consentito')
            if p.is_file(): files.append((p.relative_to(private).as_posix(),p))
    size=0; manifest={}
    for name,src in files:
        if src.is_symlink() or not src.is_file() or not src.resolve().is_relative_to(private):
            raise ValueError('File backup non regolare')
        size+=src.stat().st_size
        if size>512*1024**2: raise ValueError('Snapshot oltre il limite')
        target=destination/name;target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        shutil.copyfile(src,target);target.chmod(0o600);manifest[name]=digest(target)
    src=private/'casa-control/history.sqlite'
    if src.is_symlink() or not src.resolve().is_relative_to(private): raise ValueError('Database collegato non consentito')
    if src.exists():
        if src.stat().st_size>512*1024**2:raise ValueError('Database oltre il limite backup')
        target=destination/'casa-control/history.sqlite';target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with sqlite3.connect(f'file:{src}?mode=ro',uri=True) as db, sqlite3.connect(target) as out:
            db.backup(out)
            if out.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise ValueError('Database non valido')
        target.chmod(0o600);manifest['casa-control/history.sqlite']=digest(target)
    atomic(destination/'backup-manifest.json',dict(schema=1,at=time.time(),files=manifest,
         matter_note='Snapshot coerente a servizio fermo. Nessun ripristino automatico: verificare contatori e fabric Matter prima del riuso.'))
    return len(manifest)


class Backup:
    def __init__(self,config):
        self.config=config;self.private=Path(config['private']).resolve()
        self.data=self.private/'casa-control';self.outbox=self.data/'backup-outbox'
        self.outbox.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.status_path=self.data/'backup-status.json';self.maintenance=self.data/'update-maintenance.json'
        self.recovery=self.data/'backup-recovery.json'
        self.request=self.data/'backup-request.json'

    def status(self,**value):
        old=read(self.status_path);old.update(value,enabled=True,checked_at=time.time());atomic(self.status_path,old)

    def entries(self):
        return [v for p in sorted(self.outbox.glob('*.json')) if ID.fullmatch(p.stem)
                and isinstance((v:=read(p)),dict) and v.get('id')==p.stem and (self.outbox/(p.stem+'.tar.gz.age')).is_file()]

    def acknowledge(self,bid,sha,verified_at=None):
        with Path(self.config['updater_lock']).open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self._acknowledge(bid,sha,verified_at)

    def _acknowledge(self,bid,sha,verified_at=None):
        if not ID.fullmatch(bid) or not re.fullmatch('[a-f0-9]{64}',sha): raise ValueError('Ricevuta non valida')
        p=self.outbox/(bid+'.json');value=read(p)
        if value.get('sha256')!=sha or digest(self.outbox/(bid+'.tar.gz.age'))!=sha: raise ValueError('Hash ricevuta non valido')
        value.update(copied_to_mac_at=time.time())
        if verified_at is not None:
            if not isinstance(verified_at,(int,float)) or not 0<=time.time()-verified_at<3600:raise ValueError('Verifica non valida')
            value['verified_at']=verified_at
        atomic(p,value)
        self.status(phase='ready',message='Backup copiato sul Mac.',last_mac_copy_at=value['copied_to_mac_at'],last_mac_id=bid,
                    **({'last_verified_at':verified_at} if verified_at is not None else {}))
        # Only prune acknowledged Pi copies; Mac archives have separate retention.
        acknowledged=[e for e in self.entries() if e.get('copied_to_mac_at')]
        for entry in acknowledged[:-7]:
            for ext in ('.tar.gz.age','.json'): (self.outbox/(entry['id']+ext)).unlink(missing_ok=True)

    def recover(self):
        lock_path=Path(self.config['updater_lock'])
        with lock_path.open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            if self.recovery.exists():
                ctl('start','casa-control.service')
                self.recovery.unlink()
                if read(self.maintenance).get('operation')=='backup':self.maintenance.unlink(missing_ok=True)

    def run(self,force=False):
        recipient=self.config['recipient']
        if not re.fullmatch('age1[0-9a-z]{58}',recipient):raise ValueError('Destinatario age non valido')
        lock_path=Path(self.config['updater_lock']);lock_path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with lock_path.open('a') as lock:
            try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                self.status(phase='deferred',message='Backup rinviato: aggiornamento in corso.');return
            if (lock_path.parent/'transaction.json').exists():
                self.status(phase='deferred',message='Backup rinviato: ripristino aggiornamento in corso.');return
            if self.recovery.exists():
                ctl('start','casa-control.service');self.recovery.unlink()
            forced_request=read(self.request).get('at',0)
            old=read(self.status_path)
            force=force or forced_request>old.get('last_backup_at',0)
            if not force and datetime.fromtimestamp(old.get('last_backup_at',0),timezone.utc).date()==datetime.now(timezone.utc).date():return
            if sum(p.stat().st_size for p in self.outbox.iterdir() if p.is_file())>MAX_OUTBOX:
                self.status(phase='full',message='Copie in attesa: accendi il Mac per liberare lo spazio di staging.');return
            bid=datetime.now(timezone.utc).strftime('casa-control-%Y%m%dT%H%M%SZ-')+os.urandom(4).hex()
            encrypted=self.outbox/(bid+'.tar.gz.age');pending=self.outbox/(bid+'.pending')
            stopped=False
            try:
                self.status(phase='snapshot',message='Preparazione del backup cifrato.')
                atomic(self.maintenance,{'until':time.time()+300,'operation':'backup'})
                if not ready():
                    self.status(phase='deferred',message='Backup rinviato: attendi tapparelle ferme e comandi completati.');return
                with tempfile.TemporaryDirectory(prefix='.backup-',dir=self.data) as tmp:
                    staging=Path(tmp)/'snapshot';staging.mkdir(mode=0o700)
                    try:
                        # Mark before stopping so timeout/failure also attempts recovery.
                        atomic(self.recovery,{'at':time.time()})
                        stopped=True;ctl('stop','casa-control.service')
                        count=copy_snapshot(self.private,staging)
                    finally:
                        if stopped:ctl('start','casa-control.service');stopped=False;self.recovery.unlink(missing_ok=True)
                        self.maintenance.unlink(missing_ok=True)
                    archive=Path(tmp)/'snapshot.tar.gz'
                    with tarfile.open(archive,'w:gz') as tar:
                        for p in sorted(staging.rglob('*')):
                            if p.is_file():tar.add(p,arcname=p.relative_to(staging).as_posix(),recursive=False)
                    subprocess.run(['/usr/bin/age','-r',recipient,'-o',str(pending),str(archive)],check=True,timeout=300,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    pending.chmod(0o600);os.replace(pending,encrypted)
                entry=dict(id=bid,at=time.time(),sha256=digest(encrypted),size=encrypted.stat().st_size,files=count)
                atomic(self.outbox/(bid+'.json'),entry)
                self.status(phase='ready',message='Backup cifrato pronto. Copia sul Mac in attesa.',last_backup_at=entry['at'],last_backup_id=bid)
            except Exception:
                self.status(phase='error',message='Backup non completato: il prossimo controllo ritenterà.');raise
            finally:
                if stopped:ctl('start','casa-control.service')
                self.maintenance.unlink(missing_ok=True);pending.unlink(missing_ok=True)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True)
    p.add_argument('--recover',action='store_true');p.add_argument('--force',action='store_true');p.add_argument('--list',action='store_true');p.add_argument('--ack');p.add_argument('--sha');p.add_argument('--verified-at',type=float)
    a=p.parse_args();b=Backup(read(a.config))
    if a.recover:b.recover()
    elif a.list:print(json.dumps(b.entries()))
    elif a.ack:b.acknowledge(a.ack,a.sha,a.verified_at)
    else:b.run(a.force)


if __name__=='__main__':main()
