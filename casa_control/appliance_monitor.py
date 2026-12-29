"""Read-only appliance observations used by the dashboard and firmware audit."""
import asyncio
import json
import time
from urllib.parse import quote

import aiohttp

from .home_connect import ACTIVE as BOSCH_ACTIVE, MODEL as BOSCH_MODEL, HomeConnect
from .model import number, read_json, write_json

ELECTROLUX_API = 'https://api.developer.electrolux.one/api/v1'
LAUNDRY = {
    'WM': ('lavatrice', 'Lavatrice', 'EW9F710GCY', '914475613'),
    'TD': ('asciugatrice', 'Asciugatrice', 'EW9H79A', '916900416'),
}
ACTIVE_CYCLE = {'RUNNING', 'PAUSED', 'DELAYED_START'}


def obj(value):
    return value if isinstance(value, dict) else {}


def label(value):
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return str(value).strip().rstrip('\x00').strip()[:100] or None
    return None


def count(value, upper):
    return value if type(value) is int and 0 <= value <= upper else None


class CloudError(Exception):
    def __init__(self, status):
        self.status = status


class ApplianceMonitor:
    def __init__(self, data):
        self.data = data
        self.bosch = HomeConnect(data)
        self.credentials = data / 'electrolux-credentials.json'
        self.cache = data / 'electrolux-verification.json'
        saved = obj(read_json(self.cache, {}))
        self.rows = {}
        stored = saved.get('appliances')
        for record in stored if isinstance(stored,list) else []:
            if not isinstance(record, dict) or record.get('type') not in LAUNDRY:
                continue
            kind = record['type']
            if record.get('model') != LAUNDRY[kind][2]:
                continue
            self.rows[kind] = {
                **{k: label(record.get(k)) for k in (
                    'connection', 'state', 'network_firmware', 'main_board_firmware', 'ui_firmware',
                    'ota_state', 'door', 'phase', 'program')},
                'observed_at': record.get('observed_at', saved.get('checked_at')),
                'last_live_at': record.get('last_live_at'),
                'remaining_s': count(record.get('remaining_s'), 86400),
                'cycles': count(record.get('cycles'), 1000000),
                'alerts': self.alerts(record.get('alerts')),
            }
        self.lock = asyncio.Lock()
        self.status = 'waiting'
        self.retry = asyncio.Event()
        self.last_attempt = 0
        self.retry_after = 0
        self.errors = {}
        self.identities = {}

    @staticmethod
    def alerts(value):
        if not isinstance(value, list):
            return None
        return [s for entry in value[:10] if (s := label(
            entry if isinstance(entry, str) else obj(entry).get('code') or obj(entry).get('alertCode')
        ))]

    @property
    def configured(self):
        return self.credentials.is_file()

    def snapshot(self):
        rows = []
        if self.configured or self.rows:
            for kind, (key, name, model, _) in LAUNDRY.items():
                reading = self.rows.get(kind, {})
                observed = reading.get('observed_at')
                fresh = (self.status in ('online', 'partial', 'checking') and not self.errors.get(kind)
                         and reading.get('connection') == 'connected' and number(observed)
                         and time.time() - observed < 750)
                rows.append(dict(reading, key=key, type=kind, brand='Electrolux', name=name, model=model,
                                 room='bagno-gloria', fresh=bool(fresh), error=self.errors.get(kind)))
        bosch = obj(read_json(self.data / 'bosch-verification.json', {}))
        live_bosch = self.bosch.snapshot()
        rows.append(dict(live_bosch, key='lavastoviglie', brand='Bosch', name='Lavastoviglie',
                         room='cucina', model=label(bosch.get('model')) or BOSCH_MODEL,
                         module_version=label(bosch.get('module_version')),
                         detected_at=bosch.get('observed_at')))
        rows.append({'key':'frigo', 'brand':'Liebherr', 'name':'Frigorifero', 'room':'cucina', 'fresh':False})
        return {'configured':self.configured, 'status':self.status, 'devices':rows}

    async def request(self, session, path, headers=None, refresh_token=None):
        kwargs = {'headers': headers, 'allow_redirects': False}
        if refresh_token is None:
            response = session.get(ELECTROLUX_API + path, **kwargs)
        else:
            response = session.post(ELECTROLUX_API + '/token/refresh',
                                    json={'refreshToken':refresh_token}, **kwargs)
        async with response as result:
            if result.status != 200:
                raise CloudError(result.status)
            raw = bytearray()
            async for chunk in result.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > 2_000_000:
                    raise ValueError('Risposta Electrolux troppo grande')
            return json.loads(raw)

    @staticmethod
    def headers(credentials):
        return {'x-api-key':credentials['api_key'], 'Authorization':'Bearer '+credentials['access_token']}

    async def appliances(self, session, credentials):
        try:
            return await self.request(session, '/appliances', self.headers(credentials))
        except CloudError as error:
            if error.status != 401:
                raise
        # The vendor rotates refresh tokens. Persist the returned pair before
        # any further request. Refresh is shared by the audit and dashboard.
        refreshed = obj(await self.request(session, '/token/refresh', refresh_token=credentials['refresh_token']))
        access, refresh = refreshed.get('accessToken'), refreshed.get('refreshToken')
        if not all(isinstance(s, str) and 20 < len(s) < 10000 and not any(c.isspace() for c in s)
                   for s in (access, refresh)):
            raise ValueError('Rinnovo credenziali Electrolux non valido')
        credentials.update(access_token=access, refresh_token=refresh)
        write_json(self.credentials, credentials)
        return await self.request(session, '/appliances', self.headers(credentials))

    async def inspect(self, session, kind, devices, headers):
        _, _, model, pnc = LAUNDRY[kind]
        candidates = [d for d in devices if isinstance(d, dict) and d.get('applianceType') in (kind, 'DAM_'+kind)]
        for device in candidates[:8]:
            identity = device.get('applianceId') or device.get('id')
            if not isinstance(identity, str) or not 1 <= len(identity) <= 150:
                continue
            path = '/appliances/' + quote(identity, safe='')
            if self.identities.get(kind) != identity:
                info = obj(await self.request(session, path+'/info', headers))
                details = obj(info.get('applianceInfo')) or info
                if label(details.get('model')) != model or label(details.get('pnc')) != pnc:
                    continue
                self.identities[kind] = identity
            state = obj(await self.request(session, path+'/state', headers))
            reported = obj(obj(state.get('properties')).get('reported'))
            if not reported:
                raise ValueError('Stato del dispositivo assente')
            return self.observation(kind, state, reported)
        raise ValueError('Modello Electrolux non verificato')

    def observation(self, kind, state, reported):
        net = obj(reported.get('networkInterface'))
        connection = label(state.get('connectionState'))
        online = connection == 'connected'
        appliance_state = label(reported.get('applianceState'))
        now = time.time()
        previous = self.rows.get(kind, {})
        program = obj(reported.get('userSelections')).get('programUID') or reported.get('userSelections/programUID')
        active = appliance_state in ACTIVE_CYCLE
        remaining = count(reported.get('timeToEnd'),86400) if active and online else None
        return {
            'connection':connection, 'state':appliance_state,
            'network_firmware':label(net.get('swVersion') or reported.get('networkInterface/swVersion')),
            'main_board_firmware':label(reported.get('applianceMainBoardSwVersion')),
            'ui_firmware':label(reported.get('applianceUiSwVersion')),
            'ota_state':label(net.get('otaState') or reported.get('networkInterface/otaState')),
            'observed_at':now, 'last_live_at':now if online else previous.get('last_live_at'),
            'door':label(reported.get('doorState')), 'phase':label(reported.get('cyclePhase')) if active else None,
            'program':label(program) if active else None, 'remaining_s':remaining,
            'cycles':count(reported.get('totalCycleCounter'),1000000), 'alerts':self.alerts(reported.get('alerts')),
        }

    @property
    def busy(self):
        return self.lock.locked() or self.bosch.lock.locked()

    async def refresh(self):
        await asyncio.gather(self.refresh_electrolux(), self.bosch.refresh())

    async def refresh_electrolux(self):
        async with self.lock:
            now = time.monotonic()
            if now < self.retry_after or (self.last_attempt and now-self.last_attempt < 30):
                return
            credentials = obj(read_json(self.credentials, {}))
            necessary = ('api_key','access_token','refresh_token')
            if not all(isinstance(credentials.get(k),str) and credentials[k] for k in necessary):
                self.status = 'unconfigured'
                return
            self.last_attempt = now
            self.status = 'checking'
            try:
                async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=12)) as session:
                    devices = await self.appliances(session, credentials)
                    if not isinstance(devices, list):
                        raise ValueError('Elenco Electrolux non valido')
                    results = await asyncio.gather(*(self.inspect(session, kind, devices, self.headers(credentials))
                                                     for kind in LAUNDRY), return_exceptions=True)
                self.errors.clear()
                for kind, result in zip(LAUNDRY, results):
                    if isinstance(result, Exception):
                        self.errors[kind] = 'Lettura del dispositivo non riuscita'
                        if isinstance(result,CloudError) and result.status == 429:
                            self.retry_after = now+600
                    else:
                        self.rows[kind] = result
                self.status = 'partial' if self.errors else 'online'
                if len(self.errors) < len(LAUNDRY):
                    write_json(self.cache, {'checked_at':time.time(),'appliances':[
                        dict(row,type=kind,model=LAUNDRY[kind][2])
                        for kind,row in self.rows.items()
                    ]})
            except CloudError as error:
                self.status = 'authorization' if error.status in (400,401,403) else 'offline'
                if error.status == 429:
                    self.retry_after = now+600
            except (aiohttp.ClientError, OSError, ValueError, TimeoutError):
                self.status = 'offline'

    async def run(self):
        while True:
            maintenance = obj(read_json(self.data/'update-maintenance.json',{}))
            if maintenance.get('until',0) <= time.time():
                await self.refresh()
            running = any(r.get('connection')=='connected' and r.get('state') in ACTIVE_CYCLE
                          for r in self.rows.values())
            dishwasher = self.bosch.snapshot()
            bosch_running = dishwasher['fresh'] and dishwasher.get('state') in BOSCH_ACTIVE
            try:
                await asyncio.wait_for(self.retry.wait(), 90 if running or bosch_running else 300)
                self.retry.clear()
            except asyncio.TimeoutError:
                pass
