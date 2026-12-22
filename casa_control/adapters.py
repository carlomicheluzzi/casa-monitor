"""Local providers. Starting/polling never sends actuator or firmware writes."""
import asyncio
import ipaddress
import json
import logging
from pathlib import Path
import secrets
import shutil
import time

import aiohttp
from .model import ROOT, SHELLY_SWITCH_MODELS, TTL, number, read_json, write_json


def lan_address(host):
    ip = ipaddress.ip_address(host)
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_multicast or ':' in host:
        raise ValueError('Endpoint LAN non valido')
    return str(ip)


async def bounded_json(response):
    body = await response.content.read(1_000_001)
    if response.status != 200 or len(body) > 1_000_000:
        raise ValueError('Risposta locale non valida')
    return json.loads(body)


class Providers:
    def __init__(self, home):
        self.home = home
        self.session = None
        self.tasks = []
        self.bt_lock = asyncio.Lock()
        self.bt_pairing = None
        self.bt_verified = set()
        self.son_locks = {}
        self.son_endpoints = {}
        self.son_sequences = {}
        self.son_receipts = {}
        self.matter = None
        self.pending = {}
        self.request_id = 0
        self.closing = False
        self.shelly_hosts = read_json(home.data/'shelly-hosts.json', {})
        self.submeter_hosts = dict(home.submeter_hosts)
        self.submeter_locks = {serial: asyncio.Lock() for serial in self.submeter_hosts}
        self.shelly_switches = {
            d['serial']: d for d in home.devices.values()
            if d['brand'] == 'Shelly' and d['serial'] in self.submeter_hosts
        }
        self.bt_needs_discovery = False
        from .shutters import Shutters
        self.shutters = Shutters(self)

    async def network_changed(self):
        """Refresh transports after a late Wi-Fi connection; never replay writes."""
        await self.shutters.close()
        for d in self.home.devices.values():
            self.home.fail(d['id'], 'Rete cambiata; riconnessione in corso')
            d.pop('last_transport_success', None)
        for brand in self.home.providers:
            self.home.provider(brand, False, 'Rete cambiata; riconnessione in corso')
        async with self.bt_lock:
            if self.bt_pairing:
                try:
                    await self.bt_pairing.close()
                except Exception:
                    pass  # The old network may already have disappeared.
            self.bt_pairing = None
            self.bt_verified.clear()
            self.bt_needs_discovery = True
        self.son_endpoints.clear()
        # A cached announcement from the old connection is not a fresh reading.
        from .lan import close
        await asyncio.to_thread(close)
        if self.matter and self.matter.returncode is None:
            # The existing supervisor restarts it with the current interfaces.
            try:
                self.matter.terminate()
            except ProcessLookupError:
                pass

    async def start(self):
        logging.disable(logging.CRITICAL)
        self.session = aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=7))
        self.son_keys = {d['deviceid']: d for d in read_json(self.home.private/'sonoff/device-keys.json', {}).get('devices', [])}
        from sonoff_probe import provider_modules
        _, self.son_module = provider_modules()
        for brand, interval, poll in [('Shelly', 4, self.shelly_poll), ('BTicino', 5, self.bticino_poll),
                                      ('Sonoff', 15, self.sonoff_poll)]:
            self.tasks.append(asyncio.create_task(self.loop(brand, interval, poll)))
        if self.submeter_hosts:
            self.tasks.append(asyncio.create_task(self.loop('Shelly', 4, self.shelly_submeters_poll, kind='submeter')))
        self.tasks.append(asyncio.create_task(self.start_matter()))

    async def loop(self, brand, interval, poll, kind=None):
        while not self.closing:
            try:
                await poll()
            except asyncio.CancelledError:
                raise
            except Exception:
                if kind is None:
                    self.home.provider(brand, False)
                for d in self.home.devices.values():
                    if d['brand'] == brand and (d['kind'] == kind or kind is None and d['kind'] != 'submeter'):
                        self.home.fail(d['id'])
            await asyncio.sleep(interval)

    async def shelly_poll(self):
        async def one(serial):
            group = [d for d in self.home.devices.values() if d['kind'] == 'meter' and d['serial'] == serial]
            try:
                if serial not in self.shelly_hosts:
                    from .lan import addresses
                    found = await asyncio.to_thread(addresses, f'shellyem-{serial.upper()}.local.')
                    self.shelly_hosts[serial] = next(lan_address(a) for a in found if ':' not in a)
                host = lan_address(self.shelly_hosts[serial])
                async with self.session.get(f'http://{host}/shelly', allow_redirects=False) as response:
                    identity = await bounded_json(response)
                if identity.get('mac', '').lower() != serial or identity.get('type') != 'SHEM':
                    raise ValueError('Identità misuratore inattesa')
                write_json(self.home.data/'shelly-hosts.json', self.shelly_hosts)
                async with self.session.get(f'http://{host}/status', allow_redirects=False) as response:
                    status = await bounded_json(response)
                for d in group:
                    ch = status['emeters'][d['channel']]
                    if ch.get('is_valid') is not True or not number(ch.get('power')):
                        self.home.fail(d['id'], 'Misura non valida')
                        continue
                    self.home.update(d['id'], {'power_w': ch['power'], 'energy_kwh': ch['total']/1000 if number(ch.get('total')) else None,
                                               'voltage_v': ch.get('voltage'), 'uptime_s': status.get('uptime')})
                return True
            except Exception:
                self.shelly_hosts.pop(serial, None)
                for d in group: self.home.fail(d['id'])
                return False
        meters = {d['serial'] for d in self.home.devices.values() if d['kind'] == 'meter'}
        results = await asyncio.gather(*(one(serial) for serial in meters))
        self.home.provider('Shelly', bool(results) and all(results), None if all(results) else 'Uno o più misuratori non rispondono in LAN')
        self.home.record_energy()

    async def shelly_submeters_poll(self):
        await asyncio.gather(*(self.poll_shelly_submeter(serial) for serial in self.submeter_hosts))

    async def verify_shelly_switch(self, device, endpoint):
        host = lan_address(endpoint)
        prefix, model, generation = SHELLY_SWITCH_MODELS[device['model']]
        async with self.session.get(f'http://{host}/shelly', allow_redirects=False) as response:
            identity = await bounded_json(response)
        if (not isinstance(identity, dict) or identity.get('gen') != generation or identity.get('model') != model
                or identity.get('id') != f"{prefix}-{device['serial']}"):
            raise ValueError('Identità Shelly inattesa')
        return host

    async def read_shelly_switch(self, host):
        async with self.session.get(f'http://{host}/rpc/Switch.GetStatus?id=0',
                                    allow_redirects=False) as response:
            switch = await bounded_json(response)
        if (not isinstance(switch, dict) or switch.get('id') != 0
                or type(switch.get('output')) is not bool or not number(switch.get('apower'))):
            raise ValueError('Lettura del canale Shelly non valida')
        return switch

    @staticmethod
    def shelly_switch_state(device, switch):
        energy = switch.get('aenergy')
        wh = energy.get('total') if isinstance(energy, dict) else None
        state_key = 'on' if device['kind'] == 'socket' else 'relay_on'
        return {'power_w': switch['apower'], state_key: switch['output'],
                'energy_kwh': wh/1000 if number(wh) and wh >= 0 else None}

    async def read_shelly_switch_at(self, device, endpoint):
        host = await self.verify_shelly_switch(device, endpoint)
        return self.shelly_switch_state(device, await self.read_shelly_switch(host))

    async def poll_shelly_submeter(self, serial):
        async with self.submeter_locks[serial]:
            await self.refresh_shelly_submeter(serial)

    async def refresh_shelly_submeter(self, serial):
        device = self.shelly_switches[serial]
        did = device['id']
        current = self.submeter_hosts[serial]
        try:
            state = await self.read_shelly_switch_at(device, current)
        except (aiohttp.ClientError, OSError, ValueError):
            from .lan import addresses
            prefix, _, _ = SHELLY_SWITCH_MODELS[device['model']]
            candidates = await asyncio.to_thread(addresses, f'{prefix}-{serial}.local.')
            host = next((address for address in candidates if ':' not in address and address != current), None)
            if not host:
                self.home.fail(did)
                return
            try:
                state = await self.read_shelly_switch_at(device, host)
            except (aiohttp.ClientError, OSError, ValueError):
                self.home.fail(did)
                return
            self.submeter_hosts[serial] = host
        self.home.update(did, state)

    async def set_boiler(self, device, on, *, authorize=None):
        return await self.set_shelly_switch(device, on, authorize=authorize)

    async def set_shelly_switch(self, device, on, *, authorize=None):
        serial = device['serial']
        async with self.submeter_locks[serial]:
            try:
                host = await self.verify_shelly_switch(device, self.submeter_hosts[serial])
                before = await self.read_shelly_switch(host)
                if authorize is not None and not authorize(before):
                    self.home.update(device['id'], self.shelly_switch_state(device, before))
                    return False
                tag = 'rpi-' + secrets.token_hex(6)
                params = {'id': 0, 'on': on}
                if 'tag' in before:
                    params['tag'] = tag
                async with self.session.post(f'http://{host}/rpc/Switch.Set', allow_redirects=False,
                                             json=params) as response:
                    result = await bounded_json(response)
                if not isinstance(result, dict) or type(result.get('was_on')) is not bool:
                    raise ValueError('Risposta al comando Shelly non valida')
                switch = await self.read_shelly_switch(host)
                if switch['output'] is not on or ('tag' in params and switch.get('tag') != tag) or switch.get('errors'):
                    raise ValueError('Il relè Shelly non ha confermato il comando')
            except (aiohttp.ClientError, OSError, ValueError):
                self.home.fail(device['id'], 'Comando non confermato dallo Shelly')
                raise
            self.home.update(device['id'], self.shelly_switch_state(device, switch))
            return True

    async def bt_connect(self):
        from aiohomekit.characteristic_cache import CharacteristicCacheMemory
        from aiohomekit.controller.ip.controller import IpController
        saved = read_json(self.home.private/'bticino/pairing.json', {})
        if saved.get('gateway_id') != '8a:27:a0:fe:f9:e8': raise ValueError('Gateway non associato')
        data = dict(saved['pairing'])
        last = read_json(self.home.private/'bticino/last-readings.json', {})
        hint = read_json(self.home.data/'bticino-host.json', {'address': last.get('address'), 'port': 5001})
        if self.bt_needs_discovery:
            from .lan import gateway_record
            record = await asyncio.to_thread(gateway_record, saved['gateway_id'])
            hint = {'address': record['addresses'][0], 'port': record['port']}
        host = lan_address(hint.get('address', ''))
        data.update(AccessoryIP=host, AccessoryIPs=[host], AccessoryPort=hint['port'])
        self.bt_controller = IpController(CharacteristicCacheMemory(), zeroconf_instance=None)
        self.bt_pairing = self.bt_controller.load_pairing('casa-control', data)
        accessories = await asyncio.wait_for(self.bt_pairing.list_accessories_and_characteristics(), 15)
        write_json(self.home.data/'bticino-host.json', hint)
        self.bt_needs_discovery = False
        from bticino_probe import short_type
        self.bt_verified = set()
        for d in self.home.devices.values():
            if d['brand'] != 'BTicino': continue
            a = next((a for a in accessories if a['aid'] == d['aid']), None)
            if not a: continue
            serial = [c.get('value') for s in a['services'] if short_type(s['type']) == '3E'
                      for c in s['characteristics'] if short_type(c['type']) == '30']
            s = next((s for s in a['services'] if s['iid'] == d['service_iid'] and short_type(s['type']) == '43'), None)
            on = next((c for c in s['characteristics'] if c['iid'] == 10 and short_type(c['type']) == '25' and 'pw' in c['perms']), None) if s else None
            if serial == [d['serial']] and on: self.bt_verified.add(d['id'])

    async def bt_read(self):
        devices = [d for d in self.home.devices.values() if d['brand'] == 'BTicino' and d['id'] in self.bt_verified]
        paths = [(d['aid'], iid) for d in devices for iid in ([10, 11] if d['kind'] == 'dimmer' else [10])]
        values = await asyncio.wait_for(self.bt_pairing.get_characteristics(paths), 10)
        for d in devices:
            value = values.get((d['aid'], 10), {})
            if type(value.get('value')) is not bool:
                self.home.fail(d['id'], 'Stato non disponibile')
                continue
            state = {'on': value['value']}
            if d['kind'] == 'dimmer': state['brightness_percent'] = values.get((d['aid'], 11), {}).get('value')
            self.home.update(d['id'], state)

    async def bticino_poll(self):
        async with self.bt_lock:
            try:
                if not self.bt_pairing: await self.bt_connect()
                await self.bt_read()
                self.home.provider('BTicino', bool(self.bt_verified))
            except Exception:
                if self.bt_pairing: await self.bt_pairing.close()
                self.bt_pairing = None
                self.bt_needs_discovery = True
                raise

    async def son_request(self, device, command, data, host):
        payload = self.son_module.encrypt({'sequence': str(time.time_ns()//1_000_000), 'deviceid': device['deviceid'],
                                           'selfApikey': '123', 'data': data}, device['devicekey'])
        async with self.session.post(f'http://{lan_address(host)}:8081/zeroconf/{command}', json=payload,
                                      headers={'Connection': 'close'}, allow_redirects=False) as response:
            result = await bounded_json(response)
        if result.get('iv') and result.get('data'):
            return result, json.loads(self.son_module.decrypt(result, device['devicekey']))
        return result, None

    def son_update(self, did, raw):
        if raw.get('switch') in ('on', 'off'):
            self.home.update('son-'+did, {'on': raw['switch'] == 'on'})
        elif isinstance(raw.get('switches'), list):
            # Raw relays are observations, not a verified shutter position.
            d = self.home.devices['son-'+did]
            config = self.home.shutter_config(d)
            from .shutters import direction
            self.home.update('son-'+did, {'position_percent': None, 'relay_states': raw['switches'],
                'configured': bool(config), 'active_direction': direction(raw, config) if config else 'unknown'})
        else:
            raise ValueError('Stato Sonoff non riconosciuto')

    async def son_read(self, device):
        did = device['deviceid']
        async with self.son_locks.setdefault(did, asyncio.Lock()):
            from .lan import read_sonoff
            result = await read_sonoff(device, self.son_module.decrypt)
            if 'state' not in result: raise ValueError('Sonoff non risponde')
            host = next((a for a in result.get('addresses', []) if ':' not in a), None)
            self.son_endpoints[did] = lan_address(host)
            try:
                response, direct = await self.son_request(device, 'getState', {}, host)
                if response.get('error') in (0, 404):
                    # Some original MINIs return 404 for the read command. This
                    # confirms reachability, not the cached switch value. The UI
                    # then offers explicit ON/OFF, never a guessed toggle.
                    self.home.devices['son-'+did]['last_transport_success'] = time.time()
                if response.get('error') == 0 and isinstance(direct, dict) and ('switch' in direct or 'switches' in direct):
                    self.son_update(did, direct)
                    return
            except Exception:
                pass
            # A cached Bonjour record cannot indefinitely renew freshness.
            seq = result.get('sequence')
            receipt = result.get('received_at')
            receipt_age = time.monotonic() - receipt if number(receipt) else None
            wire_fresh = receipt_age is not None and 0 <= receipt_age < TTL['Sonoff'] and receipt > self.son_receipts.get(did, 0)
            sequence_changed = receipt is None and (did not in self.son_sequences or seq != self.son_sequences[did])
            if wire_fresh or sequence_changed:
                self.son_update(did, result['state'])
                self.son_sequences[did] = seq
                if wire_fresh:
                    self.son_receipts[did] = receipt
                    self.home.devices['son-'+did]['last_success'] = time.time() - receipt_age

    async def sonoff_poll(self):
        from .lan import refresh_sonoff
        await refresh_sonoff()
        async def one(device):
            try:
                await self.son_read(device)
                return True
            except Exception:
                self.home.fail('son-'+device['deviceid'])
                return False
        selected = [d for did, d in self.son_keys.items() if 'son-'+did in self.home.devices]
        results = await asyncio.gather(*(one(d) for d in selected))
        self.home.provider('Sonoff', bool(results) and all(results), 'Letture LAN; dati non rinnovati indicati come scaduti')

    async def matter_session(self):
        try:
            import fcntl
            self.matter_lock = (self.home.private/'tado/guided-test.lock').open('a')
            fcntl.flock(self.matter_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            node = shutil.which('node')
            if not node: raise ValueError('Node non installato')
            self.matter = await asyncio.create_subprocess_exec(node, str(ROOT/'casa_control/matter_worker.cjs'),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                cwd=ROOT, limit=1_000_000)
            while line := await self.matter.stdout.readline():
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if message.get('type') == 'ready':
                    self.home.provider('Tado', False, 'Controller Matter attivo; in attesa dei dispositivi di casa')
                elif message.get('type') == 'reading':
                    self.home.update('tado-'+message['node_id'], message['state'])
                    self.home.provider('Tado', True, 'Matter su Thread · accesso locale')
                elif message.get('type') == 'offline':
                    self.home.fail('tado-'+message['node_id'], 'Il dispositivo Matter non risponde')
                elif message.get('type') == 'reply':
                    waiter = self.pending.pop(message['request_id'], None)
                    if waiter and not waiter.done(): waiter.set_result(message)
            raise ValueError('Controller Matter terminato')
        except asyncio.CancelledError:
            raise
        except Exception:
            self.home.provider('Tado', False, 'Controller Matter non disponibile; controlla il servizio locale')
            for d in self.home.devices.values():
                if d['brand'] == 'Tado': self.home.fail(d['id'])

    async def start_matter(self):
        while not self.closing:
            try:
                await self.matter_session()
            finally:
                if self.matter and self.matter.returncode is None:
                    self.matter.terminate()
                    try: await asyncio.wait_for(self.matter.wait(), 8)
                    except asyncio.TimeoutError:
                        self.matter.kill()
                        await self.matter.wait()
                if hasattr(self, 'matter_lock'): self.matter_lock.close()
                for waiter in self.pending.values():
                    if not waiter.done(): waiter.set_result({'ok': False, 'message': 'Controller in riconnessione; nessun comando verrà ripetuto automaticamente'})
                self.pending.clear()
            await asyncio.sleep(15)

    async def command(self, d, command):
        action, value = command['action'], command['value']
        if d['brand'] == 'Shelly' and (d['kind'] == 'socket' or d.get('boiler_control')):
            self.home.validate_command(d['id'], command)
            await self.set_shelly_switch(d, value)
        elif d['brand'] == 'BTicino':
            async with self.bt_lock:
                if not self.bt_pairing or d['id'] not in self.bt_verified: raise ValueError('Identità HomeKit non verificata')
                iid = 10 if action == 'on' else 11
                reply = await asyncio.wait_for(self.bt_pairing.put_characteristics([(d['aid'], iid, value)]), 10)
                if any(v.get('status', 0) for v in reply.values()): raise ValueError('Comando rifiutato dal gateway')
                await self.bt_read()
            actual = d['state'].get('on' if action == 'on' else 'brightness_percent')
            if actual != value: raise ValueError('Comando inviato, ma lo stato richiesto non è stato confermato')
        elif d['brand'] == 'Sonoff':
            if d['kind'] == 'blind':
                return await self.shutters.press(d, value)
            device = self.son_keys[d['serial']]
            async with self.son_locks.setdefault(d['serial'], asyncio.Lock()):
                response, direct = await self.son_request(device, 'switch', {'switch': 'on' if value else 'off'}, self.son_endpoints[d['serial']])
                if response.get('error') != 0: raise ValueError('Comando Sonoff rifiutato')
                if direct and direct.get('switch') in ('on', 'off'):
                    self.son_update(d['serial'], direct)
                else:
                    from .lan import read_sonoff
                    after = await read_sonoff(device, self.son_module.decrypt)
                    if 'state' not in after: raise ValueError('Comando inviato; conferma locale non disponibile')
                    if after.get('sequence') == self.son_sequences.get(d['serial']):
                        raise ValueError('Comando inviato; annuncio aggiornato non ancora ricevuto')
                    self.son_sequences[d['serial']] = after.get('sequence')
                    self.son_update(d['serial'], after['state'])
                if d['state'].get('on') != value: raise ValueError('Comando inviato; stato richiesto non confermato')
        elif d['brand'] == 'Tado':
            if not self.matter or self.matter.returncode is not None: raise ValueError('Controller Matter non disponibile')
            self.request_id += 1
            rid = self.request_id
            future = asyncio.get_running_loop().create_future()
            self.pending[rid] = future
            message = {'request_id': rid, 'node_id': d['node_id'], 'serial': d['serial'], 'action': action, 'value': value}
            self.matter.stdin.write((json.dumps(message)+'\n').encode())
            await self.matter.stdin.drain()
            try:
                reply = await asyncio.wait_for(future, 45)
            finally:
                self.pending.pop(rid, None)
            if not reply.get('ok'): raise ValueError(reply.get('message', 'Comando Matter non confermato'))
        else:
            raise ValueError('Dispositivo di sola lettura')

    async def firmware_inspect(self,d,check=False):
        """Version reads only; check=True asks the Shelly server for availability."""
        brand=d['brand']
        if brand=='Shelly':
            host=lan_address(self.shelly_hosts.get(d['serial'],''))
            async with self.session.get(f'http://{host}/shelly',allow_redirects=False) as response:identity=await bounded_json(response)
            if identity.get('type')!='SHEM' or identity.get('mac','').lower()!=d['serial']:raise ValueError('Identità Shelly inattesa')
            if check:
                async with self.session.get(f'http://{host}/ota/check',allow_redirects=False) as response:await bounded_json(response)
                await asyncio.sleep(2)
            async with self.session.get(f'http://{host}/ota',allow_redirects=False) as response:ota=await bounded_json(response)
            return {'version':identity.get('fw'),'has_update':ota.get('has_update') if type(ota.get('has_update')) is bool else None,
                    'offered_version':ota.get('new_version'),'state':ota.get('status'),'source':'Shelly · API locale'}
        if brand=='BTicino':
            async with self.bt_lock:
                if not self.bt_pairing:await self.bt_connect()
                from bticino_probe import short_type
                accessories=await asyncio.wait_for(self.bt_pairing.list_accessories_and_characteristics(),20)
                a=next((a for a in accessories if a['aid']==d['aid']),None)
                if not a:raise ValueError('Accessorio non disponibile')
                values={short_type(c['type']):c.get('value') for s in a['services'] if short_type(s['type'])=='3E' for c in s['characteristics']}
                if not d.get('is_gateway') and values.get('30')!=d['serial']:raise ValueError('Seriale HomeKit inatteso')
                return {'version':values.get('52'),'source':'HomeKit · lettura locale'}
        if brand=='Tado':
            if not self.matter or self.matter.returncode is not None:raise ValueError('Matter non disponibile')
            self.request_id+=1;rid=self.request_id;future=asyncio.get_running_loop().create_future();self.pending[rid]=future
            self.matter.stdin.write((json.dumps({'request_id':rid,'node_id':d['node_id'],'serial':d['serial'],'action':'firmware'})+'\n').encode());await self.matter.stdin.drain()
            try:reply=await asyncio.wait_for(future,60)
            finally:self.pending.pop(rid,None)
            if not reply.get('ok'):raise ValueError('Versione Matter non disponibile')
            return {'version':reply.get('firmware'),'source':'Matter · lettura locale'}
        raise ValueError('Verifica locale non disponibile per questo produttore')

    async def firmware_update(self,d,before,expected):
        # Only the two commissioned Gen1 EMs; no URL, beta or arbitrary RPC payload.
        if d['brand']!='Shelly' or d.get('model')!='Shelly EM':raise ValueError('Aggiornamento locale non supportato')
        current=await self.firmware_inspect(d,check=True)
        if current.get('version')!=before or current.get('offered_version')!=expected or current.get('has_update') is not True or current.get('state')=='updating':
            raise ValueError('La versione proposta è cambiata: ripeti la verifica')
        host=lan_address(self.shelly_hosts[d['serial']])
        async with self.session.get(f'http://{host}/ota?update=true',allow_redirects=False) as response:
            return await bounded_json(response)


    async def close(self):
        self.closing = True
        await self.shutters.close()
        for task in self.tasks: task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        if self.matter and self.matter.returncode is None:
            self.matter.terminate()
            try: await asyncio.wait_for(self.matter.wait(), 10)
            except asyncio.TimeoutError:
                self.matter.kill()
                await self.matter.wait()
        if self.bt_pairing: await self.bt_pairing.close()
        if self.session: await self.session.close()
        if hasattr(self, 'matter_lock'): self.matter_lock.close()
        from .lan import close
        await asyncio.to_thread(close)
