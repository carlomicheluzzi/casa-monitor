#!/usr/bin/env python3
"""Mac-only pull of encrypted Casa Control backups. Never starts a controller.

Uses pinned SSH host key; age decryption and SQLite checks happen in a temporary
Mac folder. Receipts are sent only after complete download and verification.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import threading
import fcntl

ID=re.compile(r'^casa-control-\d{8}T\d{6}Z-[0-9a-f]{8}$')
MAX_BYTES=600*1024**2


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024**2),b''):h.update(chunk)
    return h.hexdigest()


def verify_archive(archive,identity,age):
    with tempfile.TemporaryDirectory(prefix='casa-backup-verify-') as tmp:
        tmp=Path(tmp);plain=tmp/'snapshot.tar.gz'
        subprocess.run([age,'--decrypt','-i',identity,'-o',str(plain),str(archive)],check=True,timeout=300,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        with tarfile.open(plain,'r:gz') as tar:
            entries=tar.getmembers();size=0;names=set()
            for m in entries:
                p=Path(m.name);size+=m.size
                if not m.isfile() or p.is_absolute() or '..' in p.parts or m.name in names or size>1024**3:
                    raise ValueError('Archivio non valido')
                names.add(m.name)
            if 'backup-manifest.json' not in names:raise ValueError('Manifest backup assente')
            manifest=json.loads(tar.extractfile('backup-manifest.json').read(1024**2))
            if manifest.get('schema')!=1 or set(manifest['files'])!=names-{'backup-manifest.json'}:raise ValueError('Inventario backup non valido')
            for m in entries:
                target=tmp/'files'/m.name;target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                with tar.extractfile(m) as src,target.open('wb') as out:
                    while chunk:=src.read(1024**2):out.write(chunk)
                if m.name!='backup-manifest.json' and digest(target)!=manifest['files'][m.name]:raise ValueError('Hash file non valido')
            dbpath=tmp/'files/casa-control/history.sqlite'
            if not dbpath.exists():raise ValueError('Storico assente')
            with sqlite3.connect(f'file:{dbpath}?mode=ro',uri=True) as db:
                if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Database backup non valido')
                tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return {'at':time.time(),'files':len(manifest['files']),'sqlite_integrity':'ok',
                    'history_tables':sorted(t for t in tables if t.startswith('energy')),'matter_started':False}


def pull(config):
    os.umask(0o077)
    destination=Path(config['destination']);destination.mkdir(parents=True,exist_ok=True,mode=0o700)
    ssh=['/usr/bin/ssh','-4','-o','ControlPath=none','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
         '-o','HostKeyAlias='+config['host_alias'],'-o','UserKnownHostsFile='+json.dumps(config['known_hosts']),'-i',config['ssh_key']]
    prefix=shlex.quote(config['remote_python'])+' '+shlex.quote(config['remote_agent'])+' --config '+shlex.quote(config['remote_config'])
    target=config['user']+'@'+config['host']
    def remote(command,**kwargs):
        return subprocess.run(ssh+[target,command],check=True,timeout=300,**kwargs)
    listing=json.loads(remote(prefix+' --list',capture_output=True,text=True).stdout)
    if not isinstance(listing,list) or len(listing)>500:raise ValueError('Lista backup non valida')
    copied=[]
    for item in listing:
        bid=item['id'];sha=item['sha256'];size=item['size']
        if not ID.fullmatch(bid) or not re.fullmatch('[a-f0-9]{64}',sha) or type(size) is not int or not 0<size<=MAX_BYTES:raise ValueError('Metadati non validi')
        archive=destination/(bid+'.tar.gz.age');receipt=destination/(bid+'.verified.json')
        if not archive.exists() or archive.stat().st_size!=size or digest(archive)!=sha:
            temporary=destination/(bid+'.pending')
            try:
                # Bound stdout while streaming: a bad peer cannot fill the Mac disk.
                process=subprocess.Popen(ssh+[target,'cat -- '+shlex.quote(config['remote_outbox']+'/'+bid+'.tar.gz.age')],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                timeout=threading.Timer(180,process.kill);timeout.start()
                try:
                    count=0
                    with temporary.open('wb') as out:
                        while chunk:=process.stdout.read(1024**2):
                            count+=len(chunk)
                            if count>size:raise ValueError('Backup oltre dimensione dichiarata')
                            out.write(chunk)
                        out.flush();os.fsync(out.fileno())
                    if process.wait(timeout=15) or count!=size or digest(temporary)!=sha:raise ValueError('Trasferimento backup incompleto')
                finally:
                    timeout.cancel()
                    if process.poll() is None:process.kill();process.wait()
                os.replace(temporary,archive)
            finally:temporary.unlink(missing_ok=True)
        # Verify every newly received archive; never restore to live Matter storage.
        # Revalidate the encrypted file even when a verification receipt exists.
        try:previous=json.loads(receipt.read_text())
        except (OSError,ValueError):previous={}
        if previous.get('sha256')!=sha:
            verified=verify_archive(archive,config['identity'],config['age'])
            tmp_receipt=receipt.with_suffix('.pending')
            try:
                with tmp_receipt.open('w') as f:
                    json.dump(dict(id=bid,sha256=sha,**verified),f,indent=2);f.flush();os.fsync(f.fileno())
                os.replace(tmp_receipt,receipt)
            finally:tmp_receipt.unlink(missing_ok=True)
        if not item.get('copied_to_mac_at'):
            remote(prefix+' --ack '+shlex.quote(bid)+' --sha '+sha+' --verified-at '+str(time.time()),stdout=subprocess.DEVNULL)
        copied.append(bid)
    (destination/'last-pull.json').write_text(json.dumps({'at':time.time(),'checked':len(copied),'host':config['host']},indent=2))
    print(f'Backup Mac verificati: {len(copied)}')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True);a=p.parse_args()
    with a.config.with_suffix('.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        pull(json.loads(a.config.read_text()))


if __name__=='__main__':main()
