"""Whole-home tado° X actions. The provider owns the boost timer and schedule."""
import asyncio
import json
import logging
import re
import time

import aiohttp

from .model import number, read_json, write_json

LOGIN = 'https://login.tado.com/oauth2'
DEVICE_LOGIN = LOGIN + '/device'
CLIENT_ID = '1bb50063-6b0c-4d11-bd99-387f4a91cc46'
HOPS = 'https://hops.tado.com'
ACCOUNT = 'https://my.tado.com/api/v2/me'
QUICK_ACTIONS = {'boost': 'boost', 'resume': 'resumeSchedule'}
BOOST_SECONDS = 30 * 60
LOGGER = logging.getLogger(__name__)


class TadoError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def session():
    return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))


async def request(client, method, url, *, token=None, data=None, quick_action=False):
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    if quick_action:
        headers['Content-Type'] = 'application/json'
    try:
        async with client.request(method, url, data=data, headers=headers, allow_redirects=False) as response:
            if response.status == 429:
                raise TadoError('Limite delle richieste Tado raggiunto. Riprova più tardi.', 429)
            content = bytearray()
            async for chunk in response.content.iter_chunked(4096):
                content.extend(chunk)
                if len(content) > 262144:
                    raise TadoError('Risposta Tado troppo grande.')
            # Tado X quick actions may confirm with HTTP 200 and no payload.
            if not content.strip():
                return response.status, {'status': 'success'} if quick_action and response.status == 200 else {}
            try:
                body = json.loads(content)
            except ValueError:
                body = None
            if isinstance(body, dict):
                return response.status, body
            if response.status >= 400:
                return response.status, {}
            LOGGER.warning('Tado: risposta %s non riconosciuta (HTTP %d).', method, response.status)
            raise TadoError('Risposta Tado non riconosciuta. Controlla l’app Tado prima di riprovare.')
    except (aiohttp.ClientError, TimeoutError) as exc:
        LOGGER.warning('Tado: richiesta %s interrotta (%s).', method, type(exc).__name__)
        raise TadoError('Risposta Tado non disponibile. Controlla l’app Tado prima di riprovare.') from None


async def auth(client, endpoint, **fields):
    # The tado° device-code flow and token refresh both use a public client.
    return await request(client, 'POST', LOGIN + '/' + endpoint, data=dict(client_id=CLIENT_ID, **fields))


def credentials(body, home_id, previous=None):
    access = body.get('access_token')
    refresh = body.get('refresh_token', previous)
    expires = body.get('expires_in')
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh or not number(expires) or expires < 60:
        raise TadoError('Tado non ha fornito un accesso valido.')
    return {'access_token': access, 'refresh_token': refresh, 'expires_at': time.time() + expires,
            'home_id': home_id}


async def matching_home(client, access, serials):
    status, account = await request(client, 'GET', ACCOUNT, token=access)
    if status != 200 or not isinstance(account.get('homes'), list):
        raise TadoError('Impossibile leggere le abitazioni dell’account Tado.')
    matches = []
    for home in account['homes']:
        home_id = str(home.get('id', '')) if isinstance(home, dict) else ''
        if not re.fullmatch(r'[0-9]{1,18}', home_id):
            continue
        status, inventory = await request(client, 'GET', f'{HOPS}/homes/{home_id}/roomsAndDevices', token=access)
        if status != 200 or not isinstance(inventory.get('rooms'), list):
            continue
        found = set()
        for room in inventory['rooms']:
            if not isinstance(room, dict) or not isinstance(room.get('devices'), list):
                continue
            for device in room['devices']:
                serial = device.get('serialNumber') if isinstance(device, dict) else None
                if isinstance(serial, str):
                    found.add(serial.upper().strip())
        if serials.issubset(found):
            matches.append(home_id)
    if len(matches) != 1:
        raise TadoError('Nell’account Tado non ho trovato un’unica abitazione con tutti i termostati del pannello.', 409)
    return matches[0]


class TadoActions:
    def __init__(self, home):
        self.home = home
        self.credentials_path = home.data / 'tado-quick-actions-access.json'
        self.state_path = home.data / 'tado-quick-actions-state.json'
        self.last = read_json(self.state_path, {})
        self.pending = None
        self.reconnect = False
        self.lock = asyncio.Lock()

    @property
    def configured(self):
        return self.credentials_path.is_file() and not self.reconnect

    def snapshot(self):
        latest = self.last if isinstance(self.last, dict) else {}
        action = latest.get('action')
        until = latest.get('until')
        return {'configured': self.configured, 'busy': self.lock.locked(),
                'last_action': action if action in ('boost', 'resume') else None,
                'boost_until': until if action == 'boost' and number(until) and until > time.time() else None}

    async def begin_link(self):
        if self.lock.locked():
            raise TadoError('Attendi l’operazione Tado in corso.', 409)
        async with self.lock:
            if not self.pending or self.pending['expires'] <= time.monotonic():
                async with session() as client:
                    status, reply = await auth(client, 'device_authorize', scope='offline_access')
                code = reply.get('user_code')
                device = reply.get('device_code')
                expires = reply.get('expires_in')
                interval = reply.get('interval', 5)
                if (status != 200 or not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9-]{4,16}', code)
                        or not isinstance(device, str) or not device or not number(expires) or expires <= 0
                        or not number(interval)):
                    raise TadoError('Impossibile avviare il collegamento Tado.')
                self.pending = {'code': code, 'device': device, 'expires': time.monotonic() + min(expires, 900),
                                'interval': max(interval, 5), 'retry': 0}
            return {'code': self.pending['code'], 'url': DEVICE_LOGIN}

    async def finish_link(self):
        if self.lock.locked():
            raise TadoError('Attendi l’operazione Tado in corso.', 409)
        async with self.lock:
            now = time.monotonic()
            pending = self.pending
            if not pending or pending['expires'] <= now:
                self.pending = None
                raise TadoError('Codice scaduto. Chiudi e avvia di nuovo il collegamento.', 409)
            if pending['retry'] > now:
                return {'linked': False, 'message': 'Attendi alcuni secondi e verifica di nuovo.'}
            pending['retry'] = now + pending['interval']
            serials = {
                d['serial'].upper().strip() for d in self.home.devices.values()
                if d.get('brand') == 'Tado' and d.get('kind') == 'thermostat' and d.get('serial')
            }
            if not serials:
                raise TadoError('Nessuna testa termostatica Tado associata a Casa Control.', 409)
            async with session() as client:
                status, reply = await auth(client, 'token', device_code=pending['device'],
                                           grant_type='urn:ietf:params:oauth:grant-type:device_code')
                if status != 200:
                    error = reply.get('error')
                    if error == 'slow_down':
                        pending['interval'] += 5
                        pending['retry'] = now + pending['interval']
                    if error in ('authorization_pending', 'slow_down'):
                        return {'linked': False, 'message': 'Autorizzazione in attesa. Accedi a Tado e verifica di nuovo.'}
                    self.pending = None
                    raise TadoError('Collegamento Tado scaduto o rifiutato. Avvia un nuovo collegamento.', 409)
                self.pending = None
                value = credentials(reply, None)
                value['home_id'] = await matching_home(client, value['access_token'], serials)
                write_json(self.credentials_path, value)
                self.reconnect = False
            return {'linked': True}

    async def access(self, client):
        value = read_json(self.credentials_path, {})
        if (not self.configured or not isinstance(value, dict) or not isinstance(value.get('refresh_token'), str)
                or not re.fullmatch(r'[0-9]{1,18}', str(value.get('home_id', '')))):
            self.reconnect = True
            raise TadoError('Collega il tuo account Tado per usare queste funzioni.', 409)
        if not number(value.get('expires_at')) or value['expires_at'] <= time.time() + 30 or not value.get('access_token'):
            status, reply = await auth(client, 'token', grant_type='refresh_token', refresh_token=value['refresh_token'])
            if status != 200:
                if reply.get('error') == 'invalid_grant':
                    self.reconnect = True
                    raise TadoError('Accesso Tado scaduto. Collega di nuovo l’account.', 409)
                raise TadoError('Impossibile rinnovare il collegamento Tado.')
            value = credentials(reply, value['home_id'], value['refresh_token'])
            write_json(self.credentials_path, value)
        return value

    async def command(self, action):
        if action not in QUICK_ACTIONS:
            raise ValueError('Comando Tado non valido')
        if self.lock.locked():
            raise TadoError('Attendi l’operazione Tado in corso.', 409)
        async with self.lock:
            async with session() as client:
                value = await self.access(client)
                url = f"{HOPS}/homes/{value['home_id']}/quickActions/{QUICK_ACTIONS[action]}?ngsw-bypass=true"
                status, reply = await request(client, 'POST', url, token=value['access_token'], quick_action=True)
                if status == 401:
                    self.reconnect = True
                    raise TadoError('Accesso Tado scaduto. Collega di nuovo l’account.', 409)
                confirmed = status == 204 or status == 200 and (
                    reply.get('status') == 'success' or reply.get('success') is True
                )
                if not confirmed:
                    LOGGER.warning('Tado: comando %s non confermato (HTTP %d).', action, status)
                    raise TadoError('Comando non confermato da Tado. Controlla l’app Tado prima di riprovare.')
            # This is the last action accepted from Casa Control, not a readback
            # of the room states. The schedule and end of boost belong to Tado.
            self.last = {'action': action, 'until': time.time() + BOOST_SECONDS if action == 'boost' else None}
            write_json(self.state_path, self.last)
        return self.snapshot()
