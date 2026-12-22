"""Catalog, state and validation for Casa Control. No hardware I/O in this module."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
import time
from . import VERSION

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / '.local'
DATA = PRIVATE / 'casa-control'
ROOMS = [
    ('soggiorno', 'Soggiorno', 'sofa', 1), ('cucina', 'Cucina', 'kitchen', 1),
    ('bagno-carlo', 'Bagno Carlo', 'bath', 1), ('camera-grande', 'Camera grande', 'bed', 2),
    ('camera-piccola', 'Camera piccola', 'bed', 2), ('bagno-gloria', 'Bagno Gloria', 'bath', 2),
    ('corridoio', 'Corridoio', 'door', None), ('ingresso', 'Ingresso', 'door', None),
    ('camera-da-letto', 'Camera da letto', 'bed', None), ('da-associare', 'Da associare', 'grid', None),
]
DEFAULTS = {'limit_w': 4500, 'warning_w': 4000, 'hysteresis_w': 200,
            'standby_seconds': 120, 'standby_enabled': True, 'audio_enabled': False,
            'panel_name': 'Casa', 'automatic_shedding': False}
DEFAULT_STANDBY_SCHEDULE = {'start': '00:00', 'end': '06:00'}
TTL = {'BTicino': 45, 'Sonoff': 60, 'Tado': 300, 'Shelly': 15}
SHELLY_SWITCH_MODELS = {
    'Shelly 1PM Gen4': ('shelly1pmg4', 'S4SW-001P16EU', 4),
    'Shelly Plug M Gen3': ('shellyplugmg3', 'S3PL-30110EU', 3),
}


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return deepcopy(default)


def write_json(path, value):
    from sonoff_probe import save_private
    save_private(Path(path), value)


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_settings(value):
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError('Impostazione non riconosciuta')
    result = dict(DEFAULTS, **value)
    for key, low, high in [('limit_w', 500, 20000), ('warning_w', 100, 20000),
                           ('hysteresis_w', 50, 2000), ('standby_seconds', 30, 3600)]:
        if not number(result[key]) or not low <= result[key] <= high:
            raise ValueError('Valore non valido: ' + key)
    if not 0 < result['warning_w'] < result['limit_w'] or result['hysteresis_w'] >= result['limit_w']:
        raise ValueError('Il preavviso deve precedere il limite')
    for key in ['standby_enabled', 'audio_enabled', 'automatic_shedding']:
        if type(result[key]) is not bool:
            raise ValueError('Interruttore non valido')
    if result['automatic_shedding']:
        raise ValueError('Distacco carichi non disponibile: i relè dedicati non sono associati')
    if not isinstance(result['panel_name'], str) or not 1 <= len(result['panel_name'].strip()) <= 30:
        raise ValueError('Nome pannello non valido')
    result['panel_name'] = result['panel_name'].strip()
    return result


def validate_comfort(value):
    if not isinstance(value, dict) or set(value) != {'min_c', 'max_c', 'min_rh', 'max_rh'}:
        raise ValueError('Indica i quattro limiti di comfort')
    for unit, low, high, scale in [('c', 5, 35, 2), ('rh', 0, 100, 1)]:
        a, b = value['min_' + unit], value['max_' + unit]
        if not (number(a) and number(b) and low <= a < b <= high
                and int(a * scale) == a * scale and int(b * scale) == b * scale):
            raise ValueError('Intervallo di comfort non valido')
    return value


def validate_standby_schedule(value):
    if not isinstance(value, dict) or set(value) != {'start', 'end'}:
        raise ValueError('Indica l’inizio e la fine della fascia oraria')
    if any(not isinstance(hour, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', hour)
           for hour in value.values()):
        raise ValueError('Inserisci orari validi nel formato HH:MM')
    if value['start'] == value['end']:
        raise ValueError('Scegli due orari diversi')
    return value


class Home:
    def __init__(self, private=PRIVATE, data=None):
        self.private = Path(private)
        self.data = Path(data) if data else self.private / 'casa-control'
        self.data.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.settings = validate_settings(read_json(self.data/'settings.json', DEFAULTS))
        self.standby_schedule_path = self.data/'standby-schedule.json'
        try:
            self.standby_schedule = validate_standby_schedule(
                read_json(self.standby_schedule_path, DEFAULT_STANDBY_SCHEDULE)
            )
        except ValueError:
            self.standby_schedule = DEFAULT_STANDBY_SCHEDULE.copy()
        self.assignments = read_json(self.data/'assignments.json', {})
        self.room_overrides = read_json(self.data/'rooms.json', {})
        self.shutter_settings = read_json(self.data/'shutters.json', {})
        self.submeter_hosts = {}
        self.devices = {}
        self.providers = {brand: {'status': 'waiting', 'message': 'Connessione in corso'} for brand in TTL}
        self.events = []
        self.alarm_active = False
        self.last_overload = None
        self.history = sqlite3.connect(self.data/'history.sqlite')
        self.history.execute('CREATE TABLE IF NOT EXISTS energy (at REAL PRIMARY KEY, watts REAL)')
        from .energy_history import EnergyHistory
        self.energy_history = EnergyHistory(self.history)
        self.last_power_sample = 0
        self.build_catalog()

    def build_catalog(self):
        room_map = {name: rid for rid, name, *_ in ROOMS}
        inventory = read_json(self.private/'home-inventory.json', {})
        for item in inventory.get('devices', []):
            brand = item['brand']
            room = room_map.get(item.get('room'), 'da-associare')
            if brand == 'BTicino':
                did = f"bt-{item['aid']}"
                d = {'id': did, 'brand': brand, 'name': item['name'], 'room': room,
                     'kind': 'dimmer' if item.get('dimmable') else 'light', 'model': 'Living Now',
                     'serial': item['serial_number'], 'aid': item['aid'], 'service_iid': item['service_iid']}
            elif brand == 'Sonoff':
                did = 'son-' + item['device_id']
                model = item['model']
                kind = 'blind' if model == 'DUALR2' else 'socket' if 'presa' in item['name'].lower() else 'light'
                d = {'id': did, 'brand': brand, 'name': item['name'], 'room': room, 'kind': kind,
                     'model': model, 'serial': item['device_id']}
            elif brand == 'Tado':
                did = 'tado-' + item['node_id']
                kind = 'sensor' if item['serial_number'].startswith('SU') else 'thermostat'
                d = {'id': did, 'brand': brand, 'name': 'Sensore ambiente' if kind == 'sensor' else 'Testa termostatica',
                     'room': room, 'kind': kind, 'model': 'Wireless Temperature Sensor X' if kind == 'sensor' else 'Smart Radiator Thermostat X',
                     'serial': item['serial_number'], 'node_id': item['node_id']}
            elif brand == 'Shelly':
                for ch in item.get('channels', []):
                    did = f"em-{item['device_id']}-{ch['channel']}"
                    self.add({'id': did, 'brand': brand, 'name': f"{item['zone']} · {ch['name']}",
                              'room': 'impianto', 'kind': 'meter', 'model': 'Shelly EM', 'serial': item['device_id'],
                              'channel': ch['channel'], 'zone': int(item['zone'][-1]), 'circuit': ch['name']})
                continue
            else:
                continue
            self.add(d)
        self.load_shelly_submeters()

    def load_shelly_submeters(self):
        config = read_json(self.data/'shelly-submeters.json', {})
        if not isinstance(config, dict):
            return
        existing = {d['serial'] for d in self.devices.values() if d['brand'] == 'Shelly'}
        room_ids = {room[0] for room in ROOMS}
        for serial, spec in config.items():
            if not re.fullmatch(r'[0-9a-f]{12}', serial) or serial in existing or not isinstance(spec, dict):
                continue
            name, room, host = (spec.get(key) for key in ('name', 'room', 'host'))
            if not isinstance(name, str) or not name.strip() or len(name) > 60:
                continue
            if not isinstance(room, str) or room not in room_ids or not isinstance(host, str):
                continue
            model = spec.get('model', 'Shelly 1PM Gen4')
            if not isinstance(model, str) or model not in SHELLY_SWITCH_MODELS:
                continue
            plug = model == 'Shelly Plug M Gen3'
            self.submeter_hosts[serial] = host
            self.add(dict(id=f'{"plug" if plug else "1pm"}-{serial}', brand='Shelly',
                          kind='socket' if plug else 'submeter', name=name.strip(),
                          room=room, serial=serial, model=model,
                          boiler_control=not plug and spec.get('boiler_control') is True
                          and room in ('bagno-carlo', 'bagno-gloria')))

    def add(self, device):
        saved = self.assignments.get(device['id'], {})
        device.update({k: v for k, v in saved.items() if k in ('room', 'name')})
        device.update(state={}, last_success=None, error=None)
        self.devices[device['id']] = device

    def update(self, did, state):
        if did not in self.devices:
            return
        d = self.devices[did]
        d.update(state=state, last_success=time.time(), error=None)

    def fail(self, did, message='Dispositivo non raggiungibile'):
        if did in self.devices:
            self.devices[did]['error'] = message

    def provider(self, brand, ok, message=None):
        self.providers[brand] = {'status': 'online' if ok else 'offline',
                                 'message': message or ('Collegamento locale attivo' if ok else 'Connessione locale non disponibile'),
                                 'checked_at': time.time()}

    def available(self, device, now=None):
        at = device['last_success']
        return at is not None and not device['error'] and (time.time() if now is None else now) - at < TTL[device['brand']]

    def shutter_config(self, device):
        if device.get('brand') != 'Sonoff' or device.get('kind') != 'blind' or device.get('model') != 'DUALR2':
            return None
        config = self.shutter_settings.get(device['serial'], {})
        if not isinstance(config, dict):
            return None
        if type(config.get('up')) is not int or type(config.get('down')) is not int:
            return None
        if config.get('enabled') is not True or {config['up'], config['down']} != {0, 1}:
            return None
        return config

    def validate_command(self, did, command):
        d = self.devices.get(did)
        if not d or not isinstance(command, dict):
            raise ValueError('Dispositivo non riconosciuto')
        if d['kind'] == 'blind':
            if not self.shutter_config(d):
                raise ValueError('Comandi tapparella non abilitati')
            if set(command) != {'action', 'value'} or command.get('action') != 'shutter' or command.get('value') not in ('up', 'down', 'stop'):
                raise ValueError('Comando tapparella non valido')
            if command['value'] != 'stop' and not self.available(d):
                raise ValueError('Stato non aggiornato: puoi solo fermare la tapparella')
            return d
        transport_live = d['brand'] == 'Sonoff' and time.time() - d.get('last_transport_success', 0) < TTL['Sonoff']
        if not self.available(d) and not transport_live:
            raise ValueError('Attendi una lettura locale aggiornata prima di comandare il dispositivo')
        action, value = command.get('action'), command.get('value')
        if set(command) != {'action', 'value'}:
            raise ValueError('Comando non valido')
        if action == 'on' and (d['kind'] in ('light', 'dimmer', 'socket') or d.get('boiler_control')) and type(value) is bool:
            return d
        if action == 'brightness' and d['kind'] == 'dimmer' and number(value) and int(value) == value and 1 <= value <= 100:
            return d
        if action == 'setpoint' and d['kind'] in ('sensor', 'thermostat') and number(value) and 5 <= value <= 30 and value*2 == round(value*2):
            return d
        if action == 'mode' and d['kind'] in ('sensor', 'thermostat') and value in ('heat', 'off'):
            return d
        raise ValueError('Comando o valore non supportato')

    def assign(self, did, value):
        d = self.devices.get(did)
        if not d or d['kind'] in ('meter', 'submeter') or not isinstance(value, dict) or set(value) != {'name', 'room'}:
            raise ValueError('Associazione non valida')
        if value['room'] not in {r[0] for r in ROOMS} or not isinstance(value['name'], str) or not 1 <= len(value['name'].strip()) <= 60:
            raise ValueError('Nome o stanza non validi')
        self.assignments[did] = {'name': value['name'].strip(), 'room': value['room']}
        d.update(self.assignments[did])
        write_json(self.data/'assignments.json', self.assignments)

    def room_zone(self, rid):
        return self.room_overrides.get(rid, {}).get('zone', next((r[3] for r in ROOMS if r[0] == rid), None))

    def record_energy(self):
        self.energy_history.record([d for d in self.devices.values() if d['kind'] == 'meter' and self.available(d)])
        total = self.energy()['total_w']
        if total is not None and time.time()-self.last_power_sample >= 15:
            now = time.time()
            self.last_power_sample = now
            self.history.execute('INSERT INTO energy VALUES (?,?)', (now, total))
            self.history.execute('DELETE FROM energy WHERE at < ?', (now-7*86400,))
            self.history.commit()

    def energy(self):
        meters = [d for d in self.devices.values() if d['kind'] == 'meter']
        valid = len(meters) == 4 and all(self.available(d) and number(d['state'].get('power_w')) for d in meters)
        total = sum(d['state']['power_w'] for d in meters) if valid else None
        if total is not None:
            limit = self.settings['limit_w']
            if not self.alarm_active and total > limit:
                self.alarm_active = True
                self.last_overload = {'started_at': time.time(), 'cleared_at': None,
                                      'peak_w': total, 'limit_w': limit}
            elif self.alarm_active and total <= limit - self.settings['hysteresis_w']:
                self.alarm_active = False
                self.last_overload['cleared_at'] = time.time()
            elif self.alarm_active:
                self.last_overload['peak_w'] = max(self.last_overload['peak_w'], total)
        return {'total_w': total, 'complete': valid, 'limit_w': self.settings['limit_w'],
                'margin_w': self.settings['limit_w'] - total if total is not None else None,
                'status': 'alarm' if self.alarm_active else 'unknown' if total is None else 'warning' if total >= self.settings['warning_w'] else 'normal',
                'last_overload': self.last_overload.copy() if self.last_overload else None}

    def snapshot(self):
        now = time.time()
        devices = []
        for d in self.devices.values():
            fresh = self.available(d, now)
            age = round(now-d['last_success']) if d['last_success'] else None
            enabled = bool(self.shutter_config(d))
            devices.append({**deepcopy(d), 'available': fresh, 'age_s': age, 'shutter_enabled': enabled,
                            'status': 'online' if fresh else 'offline' if d['error'] else 'stale' if d['last_success'] else 'waiting',
                            'controllable': (fresh or d['brand'] == 'Sonoff' and now-d.get('last_transport_success', 0)<TTL['Sonoff'])
                            and (d['kind'] not in ('meter', 'submeter') or d.get('boiler_control', False))
                            and (d['kind'] != 'blind' or enabled)})
        rooms = []
        for rid, name, icon, _ in ROOMS:
            members = [d for d in devices if d['room'] == rid]
            if rid in ('camera-da-letto', 'da-associare') and not members:
                continue
            lights = [d for d in members if d['kind'] in ('light', 'dimmer')]
            fresh = [d for d in lights if d['available']]
            climate = sorted([d for d in members if d['kind'] in ('sensor', 'thermostat') and d['available']
                              and number(d['state'].get('temperature_c'))], key=lambda d: d['kind'] != 'sensor')
            primary = climate[0] if climate else None
            rooms.append({'id': rid, 'name': name, 'icon': icon, 'zone': self.room_zone(rid),
                          'comfort': self.room_overrides.get(rid, {}).get('comfort'),
                          'device_count': len(members), 'lights_total': len(lights),
                          'lights_on': sum(d['state'].get('on') is True for d in fresh),
                          'lights_unknown': len(lights)-len(fresh),
                          'temperature_c': primary['state']['temperature_c'] if primary else None,
                          'humidity_percent': primary['state'].get('humidity_percent') if primary else None,
                          'climate_source': primary['kind'] if primary else None,
                          'setpoint_c': primary['state'].get('setpoint_c') if primary else None})
        samples = self.history.execute('SELECT at, watts FROM energy WHERE at >= ? ORDER BY at', (now-1800,)).fetchall()
        # Bound transfer size while retaining latest sample. Gaps remain gaps, never interpolated.
        step = max(1, len(samples)//200)
        sampled = samples[::step]
        if samples and sampled[-1] != samples[-1]: sampled.append(samples[-1])
        return {'at': now, 'version': VERSION, 'project': 'Casa Control', 'rooms': rooms, 'devices': devices,
                'providers': self.providers, 'energy': self.energy(), 'settings': self.settings,
                'standby_schedule': self.standby_schedule,
                'history': sampled, 'events': self.events[-20:][::-1], 'room_options': [{'id': r[0], 'name': r[1]} for r in ROOMS]}

    def log(self, name, action, success):
        self.events.append({'at': time.time(), 'name': name, 'action': action, 'success': success})
        self.events = self.events[-50:]
