"""Sanitized operational status; no secret material or remote API exposure."""
import asyncio
import json
import time
from .model import read_json


class Maintenance:
    def __init__(self,home):
        self.home=home;self.remote={'status':'waiting'}

    async def refresh(self):
        try:
            proc=await asyncio.create_subprocess_exec('/usr/bin/tailscale','status','--json',stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
            try:
                output,_=await asyncio.wait_for(proc.communicate(),5)
            except BaseException:
                if proc.returncode is None:proc.kill();await proc.wait()
                raise
            if proc.returncode or len(output)>1024**2:raise ValueError('Stato non valido')
            value=json.loads(output);own=value.get('Self') or {}
            self.remote={'status':'online' if value.get('BackendState')=='Running' and own.get('Online') is True else 'offline',
                         'ipv4':next((s for s in own.get('TailscaleIPs',[]) if ':' not in s),None),'checked_at':time.time()}
        except (OSError,ValueError,asyncio.TimeoutError):self.remote={'status':'unavailable','checked_at':time.time()}

    async def run(self):
        while True:
            await self.refresh();await asyncio.sleep(30)

    def snapshot(self):
        data=self.home.data;raw=read_json(data/'backup-status.json',{})
        keys=('enabled','phase','message','checked_at','last_backup_at','last_mac_copy_at','last_verified_at')
        backup={k:raw[k] for k in keys if k in raw}
        pending=0
        for path in (data/'backup-outbox').glob('*.json'):
            item=read_json(path,{})
            if item.get('id') and not item.get('copied_to_mac_at'):pending+=1
        backup['pending_mac']=pending
        return {'backup':backup,'remote':self.remote}
