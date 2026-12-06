"""Firmware inventory and explicit, single-device stable updates. No startup writes."""
import asyncio
from copy import deepcopy
import fcntl
import os
from pathlib import Path
import secrets
import time
from .model import read_json,write_json

VENDORS={'BTicino':'Home + Control · aggiornamenti gestiti dal produttore','Tado':'tado° · aggiornamenti automatici dal produttore','Sonoff':'eWeLink · serve il collegamento cloud per una nuova verifica','Shelly':'Verifica e aggiornamento in LAN','Electrolux':'Aggiornamenti gestiti da Electrolux'}


def clean_text(value):
    return str(value)[:100] if isinstance(value,(str,int)) and not isinstance(value,bool) else None


class Firmware:
    def __init__(self,home,providers=None,lock_path=None,appliances=None):
        self.home,self.providers=home,providers;self.path=home.data/'firmware-status.json'
        self.appliances = appliances
        self.records=read_json(self.path,{});self.records={k:v for k,v in self.records.items() if isinstance(k,str) and isinstance(v,dict)} if isinstance(self.records,dict) else {}
        self.task=None;self.phase='idle';self.progress=0;self.total=0;self.tokens={};self.active=None
        self.lock_path=Path(lock_path) if lock_path else Path(os.environ.get('CASA_UPDATE_SHARE',str(Path.home()/'.local/share/casa-control')))/'updater/update.lock'
        for r in self.records.values():
            if r.get('status')=='updating':r.update(status='unconfirmed',message='Servizio riavviato: verifica la versione, nessun aggiornamento ripetuto.')

    @property
    def busy(self):return bool(self.task and not self.task.done())

    def catalog(self):
        seen=set();rows=[]
        for d in self.home.devices.values():
            if d.get('kind') == 'submeter':
                continue
            key=d['brand']+':'+d['serial']
            if key in seen:continue
            seen.add(key);rows.append({'key':key,'id':d['id'],'brand':d['brand'],'serial':d['serial'],
                'name':('Misuratore Zona '+str(d.get('zone','—'))) if d['brand']=='Shelly' else d['name'],
                'room':d['room'],'model':d.get('model','—'),'available':self.home.available(d)})
        if any(d['brand']=='BTicino' for d in rows):
            rows.append({'key':'BTicino:gateway','id':'bt-gateway','brand':'BTicino','serial':'8a:27:a0:fe:f9:e8','name':'Gateway BTicino','room':'impianto','model':'K4500C','available':self.home.providers['BTicino']['status']=='online','aid':1,'is_gateway':True})
        if self.appliances:
            for d in self.appliances.snapshot()['devices']:
                if d['brand'] != 'Electrolux':
                    continue
                rows.append(dict(d, key='Electrolux:'+d['key'], id=d['key'], available=d['fresh']))
        return rows

    def snapshot(self):
        cloud=read_json(self.home.data/'firmware-cloud-observations.json',{}).get('Sonoff',{})
        rows=[]
        for d in self.catalog():
            record=deepcopy(self.records.get(d['key'],{}))
            if d['brand']=='Electrolux':
                record = {
                    'source':'API Electrolux' if d['fresh'] else 'Electrolux · dati salvati',
                    'status':'vendor' if d['fresh'] else 'cached' if d.get('observed_at') else 'unreachable',
                    'version_at':d.get('observed_at'),
                    'message':'Ultima lettura cloud. Aggiornamenti gestiti da Electrolux.'
                              if d.get('observed_at') else 'Nessuna versione disponibile',
                }
            if d['brand']=='Sonoff' and not record.get('version'):
                observed=cloud.get(d['serial'],{})
                if observed:
                    record.update(version=clean_text(observed.get('version')),offered_version=clean_text(observed.get('offered_version')),
                        version_at=observed.get('observed_at'),offer_at=observed.get('observed_at'),source='eWeLink · lettura salvata',status='external',
                        message='Ultimo controllo cloud salvato. L’audit locale non rinnova questa verifica.')
            rows.append(dict(d,**record,manager=VENDORS[d['brand']],can_update=d['brand']=='Shelly' and record.get('status')=='available'
                and time.time()-record.get('offer_at',0)<3600 and not self.busy))
        return {'phase':self.phase,'busy':self.busy,'progress':self.progress,'total':self.total,'active':self.active,'devices':rows}

    def save(self):write_json(self.path,self.records)

    def audit(self):
        if self.busy:return
        self.phase='checking';self.progress=0;self.total=len(self.catalog());self.task=asyncio.create_task(self.run_audit())

    async def run_audit(self):
        semaphore=asyncio.Semaphore(3)
        async def one(row):
            async with semaphore:
                key=row['key'];old=self.records.setdefault(key,{})
                try:
                    if row['brand']=='Sonoff':
                        old.update(status='external',last_attempt_at=time.time(),message=VENDORS['Sonoff']);return
                    if row['brand']=='Electrolux':
                        await self.appliances.refresh()
                        return
                    d=self.home.devices.get(row['id'],row)
                    result=await self.providers.firmware_inspect(d,check=True)
                    now=time.time();v=clean_text(result.get('version'))
                    if not v:raise ValueError('Versione non disponibile')
                    old.update(version=v,version_at=now,checked_at=now,source=result.get('source','LAN'),
                        status='vendor_updating' if result.get('state')=='updating' else 'available' if result.get('has_update') is True else 'current' if result.get('has_update') is False else 'vendor',
                        offered_version=clean_text(result.get('offered_version')),offer_at=now if type(result.get('has_update')) is bool else None,
                        message='Il dispositivo si sta già aggiornando tramite il produttore' if result.get('state')=='updating' else 'Aggiornamento disponibile' if result.get('has_update') is True else 'Nessun aggiornamento proposto' if result.get('has_update') is False else VENDORS[row['brand']])
                except asyncio.CancelledError:raise
                except Exception:old.update(status='unreachable',checked_at=time.time(),message='Verifica non completata. Ultima versione conservata.')
                finally:self.progress+=1;self.save()
        try:await asyncio.gather(*(one(r) for r in self.catalog()));self.phase='done'
        except asyncio.CancelledError:self.phase='interrupted';raise

    async def preview(self,key):
        if self.busy:raise ValueError('Attendi il completamento della verifica firmware')
        row=next((r for r in self.catalog() if r['key']==key),None)
        if not row or row['brand']!='Shelly':raise ValueError('Aggiornamento locale non supportato per questo dispositivo')
        d=self.home.devices[row['id']];r=await self.providers.firmware_inspect(d,check=True)
        if r.get('has_update') is not True or r.get('state')=='updating' or not clean_text(r.get('offered_version')):raise ValueError('Nessuna nuova versione proposta dal dispositivo')
        if r.get('offered_version')==r.get('version'):raise ValueError('Versione già installata')
        token=secrets.token_urlsafe(24);self.tokens={token:{'key':key,'before':r['version'],'expected':r['offered_version'],'until':time.time()+90,'used':False}}
        return {'token':token,'name':row['name'],'before':r['version'],'expected':r['offered_version'],'note':'Il misuratore si riavvierà. Le letture di energia saranno temporaneamente incomplete.'}

    def start_update(self,token):
        p=self.tokens.get(token)
        if not p or p['until']<time.time():raise ValueError('Anteprima scaduta: verifica nuovamente')
        if p['used']:return  # A double tap never sends another OTA request.
        if self.busy:raise ValueError('Operazione firmware già in corso')
        self.lock_path.parent.mkdir(parents=True,exist_ok=True,mode=0o700);lock=self.lock_path.open('a')
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:lock.close();raise ValueError('Attendi la conclusione di aggiornamento software o backup') from None
        if (self.lock_path.parent/'transaction.json').exists():lock.close();raise ValueError('Ripristino software in corso')
        p['used']=True;self.phase='updating';self.active=p['key'];self.task=asyncio.create_task(self.run_update(p,lock))

    async def run_update(self,p,lock):
        record=self.records.setdefault(p['key'],{});row=next(r for r in self.catalog() if r['key']==p['key']);d=self.home.devices[row['id']]
        try:
            record.update(status='updating',requested_at=time.time(),expected_version=p['expected'],message='Aggiornamento richiesto; non interrompere l’alimentazione.');self.save()
            try:
                # Identity and the offered stable version are rechecked before I/O.
                await self.providers.firmware_update(d,p['before'],p['expected'])
            except Exception:
                # A timeout can mean accepted; poll below, never retry the write.
                pass
            for _ in range(60):
                await asyncio.sleep(3)
                try:r=await self.providers.firmware_inspect(d,check=False)
                except Exception:continue
                if r.get('version')==p['expected']:
                    record.update(status='current',version=r['version'],version_at=time.time(),checked_at=time.time(),message='Nuova versione verificata sul dispositivo.');self.phase='done';break
            else:record.update(status='unconfirmed',message='Esito non confermato. Nessun aggiornamento ripetuto.');self.phase='unconfirmed'
        except asyncio.CancelledError:
            record.update(status='unconfirmed',message='Verifica interrotta. Controlla la versione prima di riprovare.');self.phase='unconfirmed';raise
        finally:self.save();self.active=None;lock.close()

    async def close(self):
        if self.busy:self.task.cancel();await asyncio.gather(self.task,return_exceptions=True)
