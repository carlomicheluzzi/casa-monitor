"""Explicit, previewed whole-home commands; never replay jobs after a restart."""
import asyncio
from copy import deepcopy
import secrets
import time

from .model import number, read_json, write_json

DEFINITIONS = [
    ('leave', 'Esco di casa', 'Scegli luci, antigelo e tapparelle prima di uscire.', 'door'),
    ('return', 'Rientro a casa', 'Ripristina luci e clima salvati; puoi avviare la salita delle tapparelle.', 'home'),
    ('lights-off', 'Spegni tutte le luci', 'Solo punti luce BTicino e Sonoff, escluse le prese.', 'bulb'),
    ('lights-on', 'Accendi tutte le luci', 'Accensione esplicita di tutti i punti luce raggiungibili.', 'bulb'),
    ('frost', 'Antigelo · 5 °C', 'Impostazione manuale su teste e sensore termostato Tado.', 'temp'),
    ('climate-restore', 'Ripristina riscaldamento', 'Recupera temperature e modalità precedenti all’antigelo.', 'refresh'),
    ('shutters-down', 'Abbassa tutte le tapparelle', 'Avvia la discesa delle tre tapparelle configurate.', 'blinds'),
    ('shutters-up', 'Alza tutte le tapparelle', 'Avvia la salita delle tapparelle configurate.', 'blinds'),
    ('boilers-off', 'Spegni i boiler', 'Spegne i boiler associati in Bagno Carlo e Bagno Gloria.', 'plug'),
    ('boilers-on', 'Accendi i boiler', 'Accende i boiler associati in Bagno Carlo e Bagno Gloria.', 'plug'),
    ('shutters-stop', 'Ferma tutte le tapparelle', 'Richiede Stop anche con stato non aggiornato.', 'power'),
]


class Scenes:
    def __init__(self, home, providers):
        self.home, self.providers = home, providers
        self.memory_path = home.data/'scene-memory.json'
        self.jobs_path = home.data/'scene-jobs.json'
        self.memory = read_json(self.memory_path, {'lights':{}, 'climate':{}})
        self.jobs = read_json(self.jobs_path, [])[-10:]
        for job in self.jobs:
            if job.get('status') == 'running':
                job.update(status='interrupted', message='Servizio riavviato: verifica i dispositivi. Nessun comando ripetuto.')
        self.previews, self.task, self.active = {}, None, None
        self.stopping = False
        self.stop_lock = asyncio.Lock()

    def definitions(self):
        configured = any(d.get('boiler_control') for d in self.home.devices.values())
        return [entry for entry in DEFINITIONS if configured or not entry[0].startswith('boilers-')]

    def snapshot(self):
        definitions = self.definitions()
        return {'definitions':[{'id':i,'name':n,'description':d,'icon':ic} for i,n,d,ic in definitions],
                'active':deepcopy(self.active), 'stopping':self.stopping, 'jobs':deepcopy(self.jobs[-5:][::-1]),
                'restore_climate_count':len(self.memory.get('climate',{})),
                'restore_lights_count':len(self.memory.get('lights',{})),
                'boilers_configured':any(entry[0]=='boilers-on' for entry in definitions)}

    def plan(self, scene, groups=None, device_id=None):
        definitions = self.definitions()
        if not isinstance(scene,str) or scene not in {d[0] for d in definitions}:
            raise ValueError('Scenario non riconosciuto')
        if groups is None:
            groups = ['lights','climate'] if scene in ('leave','return') else []
        available_groups = {'lights','climate','shutters'}
        if any(d[0]=='boilers-on' for d in definitions):
            available_groups.add('boilers')
        if not isinstance(groups, list) or not all(isinstance(g,str) for g in groups) or len(set(groups)) != len(groups) or set(groups)-available_groups or scene not in ('leave','return') and groups:
            raise ValueError('Scelte dello scenario non valide')
        if scene in ('leave','return') and not groups:
            raise ValueError('Seleziona almeno una funzione')
        devices = self.home.devices.values()
        if device_id is not None:
            device = self.home.devices.get(device_id) if isinstance(device_id, str) else None
            if scene not in ('boilers-on', 'boilers-off') or not device or not device.get('boiler_control'):
                raise ValueError('Boiler non abilitato per questo comando')
            devices = (device,)
        plan = []
        for d in devices:
            group, commands, desired, restore = None, [], {}, False
            light = d['kind'] in ('light','dimmer')
            climate = d['brand']=='Tado' and d['kind'] in ('sensor','thermostat')
            blind = d['kind']=='blind' and bool(self.home.shutter_config(d))
            if light and (scene.startswith('lights-') or scene in ('leave','return') and 'lights' in groups):
                group = 'lights'
                if scene == 'return': restore = True
                else:
                    desired = {'on':scene=='lights-on'}
                    commands = [{'action':'on','value':desired['on']}]
            elif climate and (scene in ('frost','climate-restore') or scene in ('leave','return') and 'climate' in groups):
                group = 'climate'
                if scene in ('return','climate-restore'): restore = True
                else:
                    desired = {'setpoint_c':5, 'mode':'heat'}
                    commands = [{'action':'setpoint','value':5}, {'action':'mode','value':'heat'}]
            elif blind and (scene.startswith('shutters-') or scene in ('leave','return') and 'shutters' in groups):
                group = 'shutters'
                value = 'up' if scene in ('shutters-up','return') else 'stop' if scene=='shutters-stop' else 'down'
                commands = [{'action':'shutter','value':value}]
            elif d.get('boiler_control') and (scene.startswith('boilers-') or scene in ('leave','return') and 'boilers' in groups):
                group = 'boilers'
                desired = {'relay_on':scene in ('boilers-on','return')}
                commands = [{'action':'on','value':desired['relay_on']}]
            if not group:
                continue
            reason = None
            before = {}
            if group=='lights':
                before = {'on':d['state'].get('on')}
            elif group=='climate':
                before = {k:d['state'].get(k) for k in ('setpoint_c','mode')}
            elif group=='boilers':
                before = {'relay_on':d['state'].get('relay_on')}
            if not self.home.available(d) and scene != 'shutters-stop':
                reason = 'Stato non aggiornato'
            if restore:
                saved = self.memory.get(group,{}).get(d['id'])
                if not saved:
                    reason = 'Nessuna impostazione precedente salvata'
                elif not reason:
                    if any(d['state'].get(k) != v for k,v in saved['applied'].items()):
                        reason = 'Modificato dopo lo scenario: mantengo la scelta più recente'
                    else:
                        desired = saved['before']
                        if group=='lights': commands = [{'action':'on','value':desired['on']}]
                        else:
                            commands = [{'action':'setpoint','value':desired['setpoint_c']},{'action':'mode','value':desired['mode']}]
                            if desired['mode']=='off': commands.reverse()
            if group=='climate' and (not number(before.get('setpoint_c')) or before.get('mode') not in ('off','heat')):
                reason = 'Modalità o temperatura precedente non verificata'
            if group=='lights' and type(before.get('on')) is not bool:
                reason = 'Stato della luce non verificato'
            plan.append({'id':d['id'],'name':d['name'],'room':d['room'],'group':group,
                         'commands':commands,'desired':desired,'before':before,'restore':restore,'skip':reason})
        return plan

    def preview(self, scene, groups=None, device_id=None):
        if self.active or self.stopping:
            raise ValueError('Attendi il completamento dello scenario in corso')
        plan = self.plan(scene, groups, device_id)
        now = time.time()
        self.previews = {k:v for k,v in self.previews.items() if v['expires'] > now}
        token = secrets.token_urlsafe(24)
        value = {'token':token, 'scene':scene,'groups':groups,'device_id':device_id,'expires':now+90,'plan':plan,'job_id':None}
        self.previews[token] = value
        return deepcopy(value)

    def start(self, token):
        value = self.previews.get(token)
        if not value or value['expires'] < time.time():
            raise ValueError('Anteprima scaduta: controlla di nuovo i dispositivi')
        if value['job_id']:
            return value['job_id']  # A double tap cannot execute a second job.
        if self.active or self.stopping:
            raise ValueError('Scenario già in corso')
        job = {'id':secrets.token_urlsafe(12),'scene':value['scene'],'at':time.time(),
               'status':'running','results':[],'message':'Comandi in corso'}
        value['job_id'] = job['id']
        self.active = job
        self.jobs.append(job)
        self.jobs = self.jobs[-10:]
        try:
            write_json(self.jobs_path,self.jobs)
        except Exception:
            self.active = None
            value['job_id'] = None
            self.jobs.remove(job)
            raise
        self.task = asyncio.create_task(self.run(job, value))
        return job['id']

    async def run(self, job, preview):
        try:
            # Re-evaluate freshness and restore conflicts immediately before each device.
            for entry in preview['plan']:
                plan = self.plan(preview['scene'], preview['groups'], preview['device_id'])
                item = next((p for p in plan if p['id']==entry['id']), None)
                if not item:
                    continue
                if entry['skip']:
                    item['skip'] = entry['skip']
                elif item['before'] != entry['before'] or item['desired'] != entry['desired']:
                    item['skip'] = 'Stato cambiato dopo l’anteprima: controlla il dispositivo'
                result = {'id':item['id'],'name':item['name'],'group':item['group'],'status':'skipped','message':item['skip']}
                job['results'].append(result)
                if item['skip']:
                    write_json(self.jobs_path,self.jobs)
                    continue
                d = self.home.devices[item['id']]
                try:
                    group = item['group']
                    if group in ('lights','climate') and not item['restore'] and any(d['state'].get(k)!=v for k,v in item['desired'].items()):
                        saved = self.memory.setdefault(group,{}).get(d['id'])
                        if not saved or any(d['state'].get(k)!=v for k,v in saved['applied'].items()):
                            self.memory[group][d['id']] = {'before':item['before'],'applied':{},'at':time.time()}
                            write_json(self.memory_path,self.memory)
                    for cmd in item['commands']:
                        key = {'on':'on','setpoint':'setpoint_c','mode':'mode'}.get(cmd['action'])
                        if group!='boilers' and key and d['state'].get(key) == cmd['value']:
                            continue
                        self.home.validate_command(d['id'],cmd)
                        if group=='shutters':
                            await self.providers.shutters.press(d,cmd['value'],toggle=False)
                        else:
                            # Persist intent before I/O, so a crash never loses the old target.
                            saved = self.memory.get(group,{}).get(d['id'])
                            if saved and not item['restore']:
                                saved['applied'][key] = cmd['value']
                                write_json(self.memory_path,self.memory)
                            await self.providers.command(d,cmd)
                    if item['restore']:
                        self.memory[group].pop(d['id'],None)
                        write_json(self.memory_path,self.memory)
                    elif group in ('lights','climate') and d['id'] in self.memory.get(group,{}):
                        self.memory[group][d['id']]['applied'] = dict(item['desired'])
                        write_json(self.memory_path,self.memory)
                    result.update(status='confirmed', message='Direzione richiesta confermata, posizione non misurata' if group=='shutters' else 'Stato richiesto confermato')
                    self.home.log(d['name'],'Scenario '+preview['scene'],True)
                except asyncio.CancelledError:
                    result.update(status='unknown',message='Comando interrotto: verifica il dispositivo')
                    raise
                except Exception:
                    result.update(status='unconfirmed',message='Comando non confermato; nessun tentativo automatico')
                    self.home.log(d['name'],'Scenario '+preview['scene'],False)
                write_json(self.jobs_path,self.jobs)
            ok = bool(job['results']) and all(r['status']=='confirmed' for r in job['results'])
            job.update(status='done' if ok else 'partial',message='Tutti i comandi confermati' if ok else 'Completato con dispositivi da verificare')
        except asyncio.CancelledError:
            job.update(status='interrupted',message='Scenario interrotto. Verifica gli stati, nessun comando ripetuto.')
        except Exception:
            job.update(status='interrupted',message='Scenario interrotto. Verifica i dispositivi.')
        finally:
            job['finished_at'] = time.time()
            try:
                write_json(self.jobs_path,self.jobs)
            finally:
                self.active = None

    async def stop_shutters(self):
        async with self.stop_lock:
            self.stopping = True
            try:
                return await self._stop_shutters()
            finally:
                self.stopping = False

    async def _stop_shutters(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await self.task
        results = []
        for d in self.home.devices.values():
            if not self.home.shutter_config(d):
                continue
            try:
                await self.providers.shutters.press(d,'stop',toggle=False)
                results.append({'id':d['id'],'confirmed':True})
            except Exception:
                results.append({'id':d['id'],'confirmed':False})
        return results

    async def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await self.task
