"""Read-only Home Connect device authorization and dishwasher observations."""
import asyncio
import json
import re
import time
from urllib.parse import quote, urlsplit

import aiohttp

from .model import number, read_json, write_json

ORIGIN = 'https://api.home-connect.com'
OAUTH = '/security/oauth'
APPLIANCES = '/api/homeappliances'
SCOPE = 'IdentifyAppliance Dishwasher-Monitor'
MODEL = 'SMV68TX06E'
OPERATION = {
    'Inactive': 'IDLE', 'Ready': 'READY_TO_START', 'DelayedStart': 'DELAYED_START',
    'Run': 'RUNNING', 'Pause': 'PAUSED', 'Finished': 'END_OF_CYCLE',
    'ActionRequired': 'ACTION_REQUIRED', 'Error': 'ERROR', 'Aborting': 'ABORTING',
}
ACTIVE = {'RUNNING', 'PAUSED', 'DELAYED_START', 'ACTION_REQUIRED'}
PROGRAMS = {
    'Eco50': 'Eco 50 °C', 'Auto1': 'Auto', 'Auto2': 'Auto', 'Auto3': 'Auto',
    'Auto45_65': 'Auto 45–65 °C', 'Intensiv70': 'Intensivo 70 °C',
    'Quick45': 'Rapido 45 °C', 'Quick65': 'Rapido 65 °C',
    'Glas40': 'Bicchieri 40 °C', 'NightWash': 'Silenzioso', 'PreRinse': 'Prelavaggio',
    'MachineCare': 'Pulizia lavastoviglie',
}


class HomeConnectError(Exception):
    pass


def obj(value):
    return value if isinstance(value, dict) else {}


def values(entries):
    return {entry['key']: entry.get('value') for entry in entries
            if isinstance(entry, dict) and isinstance(entry.get('key'), str)} if isinstance(entries, list) else {}


def suffix(value):
    return value.rsplit('.', 1)[-1] if isinstance(value, str) else ''


def token(value):
    return isinstance(value, str) and 0 < len(value) <= 8192 and not any(c.isspace() for c in value)


def client_id(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9]{64}', value) is not None


def session():
    return aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=12))


async def request(client, path, *, access=None, form=None):
    if form is None:
        operation = client.get(ORIGIN + path, headers={
            'Authorization': 'Bearer ' + access,
            'Accept': 'application/vnd.bsh.sdk.v1+json',
        }, allow_redirects=False)
    else:
        operation = client.post(ORIGIN + OAUTH + path, data=form, allow_redirects=False)
    try:
        async with operation as response:
            raw = bytearray()
            async for chunk in response.content.iter_chunked(4096):
                raw.extend(chunk)
                if len(raw) > 262144:
                    raise HomeConnectError('Risposta Home Connect troppo grande.')
            try:
                reply = json.loads(raw)
            except ValueError:
                if response.status == 200:
                    raise HomeConnectError('Risposta Home Connect non valida.') from None
                reply = {}
            retry = response.headers.get('Retry-After', '')
            delay = min(max(int(retry), 60), 86400) if retry.isascii() and retry.isdecimal() and len(retry) <= 8 else 600
            return response.status, obj(reply), delay
    except (aiohttp.ClientError, TimeoutError):
        raise HomeConnectError('Home Connect non è raggiungibile. Riprova tra poco.') from None


def authorized_tokens(reply, identifier, previous=None):
    access = reply.get('access_token')
    refresh = reply.get('refresh_token', previous)
    expires = reply.get('expires_in')
    if not token(access) or not token(refresh) or not number(expires) or not 1 <= expires <= 604800:
        raise HomeConnectError('Home Connect non ha restituito un’autorizzazione valida.')
    return {'client_id':identifier, 'access_token':access, 'refresh_token':refresh,
            'expires_at':time.time() + expires}


def matching_dishwasher(reply):
    devices = obj(reply.get('data')).get('homeappliances')
    if not isinstance(devices, list):
        raise HomeConnectError('Home Connect non ha restituito l’elenco degli elettrodomestici.')
    matches = [
        item for item in devices if isinstance(item, dict)
        and item.get('brand') == 'Bosch' and item.get('type') == 'Dishwasher'
        and isinstance(item.get('haId'), str) and 0 < len(item['haId']) <= 200
        and any(isinstance(item.get(key), str) and item[key].partition('/')[0] == MODEL
                for key in ('vib', 'enumber'))
    ]
    if len(matches) != 1:
        raise HomeConnectError(f'Nell’account serve una sola lavastoviglie Bosch {MODEL}.')
    return matches[0]


class HomeConnect:
    def __init__(self, data):
        self.access = data / 'home-connect-dishwasher-access.json'
        self.cache = data / 'home-connect-dishwasher-state.json'
        self.observation = obj(read_json(self.cache, {}))
        self.lock = asyncio.Lock()
        self.pending = None
        self.last_attempt = 0
        self.retry_after = 0
        self.status = 'waiting' if self.access.is_file() else 'unconfigured'

    @property
    def configured(self):
        return self.access.is_file()

    def snapshot(self):
        observed = self.observation.get('observed_at')
        fresh = self.status == 'online' and number(observed) and 0 <= time.time()-observed < 420
        return dict(self.observation, configured=self.configured, cloud_status=self.status,
                    fresh=fresh, busy=self.lock.locked())

    async def begin(self, identifier):
        async with self.lock:
            if identifier is None:
                identifier = obj(read_json(self.access, {})).get('client_id')
            if not client_id(identifier):
                raise ValueError('Inserisci il Client ID di Home Connect.')
            now = time.monotonic()
            if self.pending and self.pending['identifier'] == identifier and self.pending['expires'] > now:
                return self.pending['public']
            async with session() as client:
                status, reply, _ = await request(client, '/device_authorization',
                                                form={'client_id':identifier,'scope':SCOPE})
            if status != 200:
                raise HomeConnectError('Collegamento non avviato. Verifica che il Client ID sia abilitato per Device Flow.')
            code, device, link = (reply.get(k) for k in ('user_code','device_code','verification_uri'))
            raw_url = urlsplit(link) if isinstance(link, str) else None
            if (not token(device) or not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9-]{4,24}', code)
                    or not raw_url or raw_url.scheme != 'https' or raw_url.username or raw_url.password
                    or not raw_url.hostname or not (raw_url.hostname == 'home-connect.com'
                                                   or raw_url.hostname.endswith('.home-connect.com'))):
                raise HomeConnectError('Home Connect non ha restituito un codice di collegamento valido.')
            expires = reply.get('expires_in')
            interval = reply.get('interval')
            public = {'code':code, 'url':link}
            self.pending = {'identifier':identifier,'device':device,'public':public,
                            'expires':now+(min(expires, 1800) if number(expires) and expires > 0 else 300),
                            'interval':max(5, interval) if number(interval) else 5,'retry':now}
            return public

    async def finish(self):
        async with self.lock:
            now = time.monotonic()
            pending = self.pending
            if not pending or pending['expires'] <= now:
                self.pending = None
                raise HomeConnectError('Codice scaduto. Avvia un nuovo collegamento.')
            if pending['retry'] > now:
                return {'linked':False, 'message':'Attendi alcuni secondi e verifica di nuovo.'}
            pending['retry'] = now + pending['interval']
            async with session() as client:
                status, reply, delay = await request(client, '/token', form={
                    'grant_type':'device_code', 'device_code':pending['device'], 'client_id':pending['identifier'],
                })
                if status != 200:
                    error = reply.get('error')
                    if error == 'slow_down' or status == 429:
                        pending['interval'] += 5
                        pending['retry'] = now + (delay if status == 429 else pending['interval'])
                    if error in ('authorization_pending', 'slow_down') or status == 429 or status >= 500:
                        return {'linked':False,'message':'Collegamento in attesa. Completa l’accesso e verifica di nuovo.'}
                    self.pending = None
                    raise HomeConnectError('Home Connect ha rifiutato il collegamento o il codice è scaduto.')
                self.pending = None
                value = authorized_tokens(reply, pending['identifier'])
                status, inventory, _ = await request(client, APPLIANCES, access=value['access_token'])
                if status != 200:
                    raise HomeConnectError('Non riesco a leggere gli elettrodomestici dell’account Home Connect.')
                matching_dishwasher(inventory)
                write_json(self.access, value)
                self.status = 'waiting'
                self.last_attempt = self.retry_after = 0
        await self.refresh()
        return {'linked':True}

    async def read_dishwasher(self, client, access):
        status, inventory, delay = await request(client, APPLIANCES, access=access)
        if status != 200:
            return status, delay, None
        device = matching_dishwasher(inventory)
        result = {'connection':'disconnected','observed_at':time.time()}
        if device.get('connected') is not True:
            return 200, 0, result
        path = APPLIANCES + '/' + quote(device['haId'], safe='')
        status, data, delay = await request(client, path+'/status', access=access)
        if status != 200:
            if status == 409 and obj(data.get('error')).get('key') == 'SDK.Error.HomeAppliance.Connection.Initialization.Failed':
                return 200, 0, result
            return status, delay, None
        state = values(obj(data.get('data')).get('status'))
        operation = OPERATION.get(suffix(state.get('BSH.Common.Status.OperationState')))
        door = suffix(state.get('BSH.Common.Status.DoorState')).upper()
        result.update(connection='connected', state=operation, door=door if door in ('OPEN','CLOSED','LOCKED') else None)
        if operation in ACTIVE:
            status, data, delay = await request(client, path+'/programs/active', access=access)
            if status == 200:
                program = obj(data.get('data'))
                key = suffix(program.get('key'))
                remaining = values(program.get('options')).get('BSH.Common.Option.RemainingProgramTime')
                result.update(program=PROGRAMS.get(key, key[:80] or None),
                              remaining_s=remaining if type(remaining) is int and 0 <= remaining <= 86400 else None)
            elif (status, obj(data.get('error')).get('key')) not in (
                (404, 'SDK.Error.NoProgramActive'), (409, 'SDK.Error.ActiveProgramNotSet'),
            ):
                return status, delay, None
        return 200, 0, result

    async def refresh(self):
        async with self.lock:
            now = time.monotonic()
            if self.status == 'authorization' or now < self.retry_after or self.last_attempt and now-self.last_attempt < 30:
                return
            value = obj(read_json(self.access, {}))
            if not client_id(value.get('client_id')) or not token(value.get('refresh_token')):
                self.status = 'authorization' if self.configured else 'unconfigured'
                return
            self.last_attempt = now
            try:
                async with session() as client:
                    if not token(value.get('access_token')) or not number(value.get('expires_at')) or value['expires_at'] <= time.time()+30:
                        status, reply, delay = await request(client, '/token', form={
                            'grant_type':'refresh_token', 'refresh_token':value['refresh_token'], 'client_id':value['client_id'],
                        })
                        if status != 200:
                            self.update_error(status, delay)
                            return
                        value = authorized_tokens(reply, value['client_id'], value['refresh_token'])
                        write_json(self.access, value)
                    status, delay, result = await self.read_dishwasher(client, value['access_token'])
                if result is None:
                    self.update_error(status, delay)
                else:
                    write_json(self.cache, result)
                    self.observation = result
                    self.status = 'online' if result['connection'] == 'connected' else 'device_offline'
            except (HomeConnectError, OSError):
                self.status = 'offline'

    def update_error(self, status, delay):
        self.status = 'authorization' if status in (400,401,403) else 'offline'
        if status == 429:
            self.retry_after = time.monotonic() + delay
