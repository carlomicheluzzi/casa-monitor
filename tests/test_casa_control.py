"""Boundary tests: no live device I/O is performed by this suite."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock

from casa_control.model import Home, DEFAULTS, validate_settings


class HomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Home(Path(self.tmp.name))

    def tearDown(self):
        self.home.history.close()
        self.tmp.cleanup()

    def add(self, did, kind, brand='BTicino'):
        self.home.add({'id': did, 'name': did, 'kind': kind, 'brand': brand, 'room': 'soggiorno', 'serial': 'test'})
        return self.home.devices[did]

    def test_missing_meter_does_not_become_zero_and_alarm_survives_stale_data(self):
        for i in range(4):
            d = self.add(str(i), 'meter', 'Shelly')
            self.home.update(str(i), {'power_w': 1200})
        self.assertEqual(self.home.energy()['total_w'], 4800)
        self.assertEqual(self.home.energy()['status'], 'alarm')
        self.home.fail('0')
        self.assertIsNone(self.home.energy()['total_w'])
        self.assertEqual(self.home.energy()['status'], 'alarm')
        self.home.update('0', {'power_w': 100})
        self.assertEqual(self.home.energy()['status'], 'normal')

    def test_latest_overload_retains_peak_and_recovery(self):
        for i in range(4):
            self.add(str(i), 'meter', 'Shelly')
            self.home.update(str(i), {'power_w': 1000})
        self.assertIsNone(self.home.energy()['last_overload'])
        self.home.update('0', {'power_w': 1700})
        first = self.home.energy()['last_overload']
        self.assertEqual(first['peak_w'], 4700)
        self.assertIsNone(first['cleared_at'])
        self.home.update('0', {'power_w': 2000})
        self.assertEqual(self.home.energy()['last_overload']['peak_w'], 5000)
        self.assertEqual(first['peak_w'], 4700)
        self.home.fail('0')
        self.assertIsNone(self.home.energy()['last_overload']['cleared_at'])
        self.home.update('0', {'power_w': 100})
        recovered = self.home.energy()['last_overload']
        self.assertEqual(recovered['started_at'], first['started_at'])
        self.assertGreaterEqual(recovered['cleared_at'], first['started_at'])
        self.assertEqual(recovered['peak_w'], 5000)
        self.home.update('0', {'power_w': 1600})
        latest = self.home.energy()['last_overload']
        self.assertIsNone(latest['cleared_at'])
        self.assertEqual(latest['peak_w'], 4600)

    def test_commands_require_fresh_state_and_exact_capabilities(self):
        d = self.add('light', 'light')
        with self.assertRaises(ValueError): self.home.validate_command('light', {'action': 'on', 'value': True})
        self.home.update('light', {'on': False})
        self.assertIs(self.home.validate_command('light', {'action': 'on', 'value': True}), d)
        for cmd in [{'action': 'on', 'value': 1}, {'action': 'brightness', 'value': 10}, {'action': 'on', 'value': True, 'host': 'evil'}]:
            with self.assertRaises(ValueError): self.home.validate_command('light', cmd)
        d['last_success'] = time.time()-100
        with self.assertRaises(ValueError): self.home.validate_command('light', {'action': 'on', 'value': True})

    def test_blind_motor_commands_are_never_inferred_from_relays(self):
        self.add('blind', 'blind', 'Sonoff')
        self.home.update('blind', {'relay_states': [{'outlet': 0, 'switch': 'on'}]})
        for action in ['on', 'open', 'close', 'switches', 'stop']:
            with self.assertRaises(ValueError): self.home.validate_command('blind', {'action': action, 'value': True})

    def test_reachable_legacy_sonoff_does_not_present_stale_state_as_fresh(self):
        d=self.add('mini', 'light', 'Sonoff')
        self.home.update('mini', {'on': False})
        d['last_success']=time.time()-100
        d['last_transport_success']=time.time()
        self.assertFalse(self.home.available(d))
        self.home.validate_command('mini', {'action':'on','value':True})
        snapshot=next(d for d in self.home.snapshot()['devices'] if d['id']=='mini')
        self.assertFalse(snapshot['available'])
        self.assertTrue(snapshot['controllable'])
        d['last_transport_success']=time.time()-100
        with self.assertRaises(ValueError): self.home.validate_command('mini', {'action':'on','value':True})

    def test_temperature_range_boolean_rejection_and_half_degree_steps(self):
        self.add('t', 'thermostat', 'Tado')
        self.home.update('t', {'temperature_c': 21})
        self.home.validate_command('t', {'action': 'setpoint', 'value': 21.5})
        for value in [True, 0, 31, float('nan'), 21.3, '22']:
            with self.assertRaises(ValueError): self.home.validate_command('t', {'action': 'setpoint', 'value': value})

    def test_assignment_is_private_and_independent_of_original_monitor(self):
        original = self.home.private/'config.json'
        original.write_text('{"monitor":"original"}')
        self.add('light', 'light')
        self.home.assign('light', {'name': 'Armadio', 'room': 'camera-grande'})
        self.assertEqual(json.loads(original.read_text()), {'monitor': 'original'})
        self.assertEqual(json.loads((self.home.data/'assignments.json').read_text())['light']['room'], 'camera-grande')

    def test_settings_do_not_enable_uncommissioned_load_shedding(self):
        with self.assertRaises(ValueError): validate_settings({'automatic_shedding': True})
        with self.assertRaises(ValueError): validate_settings({'warning_w': 5000})
        with self.assertRaises(ValueError): validate_settings({'limit_w': True})
        with self.assertRaises(ValueError): validate_settings({'devicekey': 'secret'})

    def test_primary_room_temperature_uses_ambient_sensor_not_hot_radiator(self):
        self.add('v', 'thermostat', 'Tado')
        self.add('s', 'sensor', 'Tado')
        self.home.update('v', {'temperature_c': 28})
        self.home.update('s', {'temperature_c': 21})
        room=next(r for r in self.home.snapshot()['rooms'] if r['id']=='soggiorno')
        self.assertEqual(room['temperature_c'], 21)


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp.test_utils import TestClient, TestServer
        from casa_control.server import create_app, PROVIDERS
        self.tmp=tempfile.TemporaryDirectory()
        self.home=Home(Path(self.tmp.name))
        self.home.add({'id':'light','name':'Test','kind':'light','brand':'BTicino','room':'soggiorno','serial':'test'})
        self.home.update('light', {'on': False})
        self.app=create_app(self.home, live=False)
        self.fake=type('FakeProviders', (), {'command':AsyncMock()})()
        self.app[PROVIDERS]=self.fake
        self.client=TestClient(TestServer(self.app))
        await self.client.start_server()
        response=await self.client.get('/api/state')
        self.token=(await response.json())['token']

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    async def test_network_check_requires_token_and_coalesces_taps(self):
        from casa_control.server import MONITOR
        path = '/api/network/check'
        self.assertEqual((await self.client.post(path, json={})).status, 403)
        self.assertFalse(self.app[MONITOR].request.is_set())
        for _ in range(2):
            res = await self.client.post(path, json={}, headers={'X-Casa-Token': self.token})
            self.assertEqual(res.status, 202)
        state = await (await self.client.get('/api/state')).json()
        self.assertTrue(state['network']['checking'])
        self.fake.command.assert_not_awaited()

    async def test_mutation_requires_token_and_same_origin(self):
        path='/api/devices/light/command'
        data={'action':'on','value':True}
        self.assertEqual((await self.client.post(path,json=data)).status,403)
        response=await self.client.post(path,json=data,headers={'X-Casa-Token':self.token,'Origin':'https://external.example'})
        self.assertEqual(response.status,403)
        self.fake.command.assert_not_awaited()

    async def test_forged_host_and_files_outside_asset_allowlist_rejected(self):
        self.assertEqual((await self.client.get('/api/state',headers={'Host':'external.example'})).status,403)
        self.assertEqual((await self.client.get('/assets/device-keys.json')).status,404)

    async def test_room_comfort_persists_without_zone_or_device_changes(self):
        headers = {'X-Casa-Token': self.token}
        path = '/api/rooms/cucina'
        limits = dict(min_c=18.5, max_c=23, min_rh=35, max_rh=60)
        async def post(data, expected=200):
            response = await self.client.post(path, json=data, headers=headers)
            self.assertEqual(response.status, expected)
        self.assertEqual((await self.client.post(path, json={'comfort': limits})).status, 403)
        await post({'zone': 2})
        await post({'comfort': limits})
        self.assertEqual(self.home.room_zone('cucina'), 2)
        await post({'zone': 1})
        for invalid in [None, {}, dict(limits, max_c=18.5), dict(limits, min_c=18.1),
                        dict(limits, max_rh=101), dict(limits, min_rh=True), dict(limits, min_rh=65)]:
            await post({'comfort': invalid}, 400)
        await post({'comfort': limits, 'zone': 2}, 400)
        reloaded = Home(Path(self.tmp.name))
        try:
            rooms = {r['id']: r for r in reloaded.snapshot()['rooms']}
            self.assertEqual(rooms['cucina']['comfort'], limits)
            self.assertEqual(rooms['cucina']['zone'], 1)
            self.assertIsNone(rooms['soggiorno']['comfort'])
            self.fake.command.assert_not_awaited()
        finally:
            reloaded.history.close()

    async def test_schedule_api_is_separate_from_switch_commands(self):
        path = '/api/devices/light/schedule'
        self.assertEqual((await self.client.get(path)).status, 400)
        self.assertEqual((await self.client.post(path, json={})).status, 403)
        headers = {'X-Casa-Token': self.token}
        change = dict(start='17:00', end='07:00', rev=2, enabled=True)
        self.assertEqual((await self.client.post(path, json=change, headers=headers)).status, 400)
        self.fake.command.assert_not_awaited()

    async def test_standby_schedule_defaults_validation_and_persistence(self):
        state = await (await self.client.get('/api/state')).json()
        self.assertEqual(state['standby_schedule'], {'start': '00:00', 'end': '06:00'})
        path = '/api/settings/standby'
        schedule = {'start': '22:30', 'end': '07:15'}
        self.assertEqual((await self.client.post(path, json=schedule)).status, 403)
        headers = {'X-Casa-Token': self.token}
        self.assertEqual((await self.client.post(path, json=schedule, headers=headers)).status, 200)
        for invalid in ('24:00', '7:15', '07:60', '07:15', True):
            with self.subTest(start=invalid):
                result = await self.client.post(path, json=dict(schedule, start=invalid), headers=headers)
                self.assertEqual(result.status, 400)
        state = await (await self.client.get('/api/state')).json()
        self.assertEqual(state['standby_schedule'], schedule)
        reloaded = Home(Path(self.tmp.name))
        try:
            self.assertEqual(reloaded.standby_schedule, schedule)
            self.assertEqual(reloaded.settings, DEFAULTS)
        finally:
            reloaded.history.close()

    async def test_ambiguous_actuation_is_not_retried_or_claimed_successful(self):
        self.fake.command.side_effect=asyncio.TimeoutError()
        response=await self.client.post('/api/devices/light/command',json={'action':'on','value':True},headers={'X-Casa-Token':self.token})
        self.assertEqual(response.status,502)
        self.fake.command.assert_awaited_once()
        self.assertFalse(self.home.events[-1]['success'])


if __name__=='__main__': unittest.main()
