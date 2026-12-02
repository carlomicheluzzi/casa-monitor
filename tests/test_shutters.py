"""Motor control tests use fake transports; no real motors are operated."""
import asyncio
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from casa_control.adapters import Providers
from casa_control.model import Home
from casa_control.shutters import direction


def relays(up=False, down=False):
    return {'switches': [{'outlet': 0, 'switch': 'on' if up else 'off'},
                         {'outlet': 1, 'switch': 'on' if down else 'off'}]}


class ShutterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Home(Path(self.tmp.name))
        self.home.add({'id': 'son-test', 'name': 'Tapparella', 'brand': 'Sonoff', 'kind': 'blind',
                       'model': 'DUALR2', 'serial': 'test', 'room': 'camera-grande'})
        self.d = self.home.devices['son-test']
        self.home.shutter_settings = {'test': {'enabled': True, 'up': 0, 'down': 1}}
        self.p = Providers(self.home)
        self.p.son_keys = {'test': {'deviceid': 'test', 'devicekey': 'private'}}
        self.p.son_endpoints = {'test': '192.168.1.77'}
        self.p.son_module = Mock()
        self.p.son_update('test', relays())
        self.control = self.p.shutters
        self.control.BREAK_SECONDS = 0
        self.trace = []
        self.motion = 'stopped'

        async def read(d, since, expected=None):
            self.trace.append(('read', self.motion))
            if expected is not None and expected != self.motion:
                raise TimeoutError()
            return self.motion

        async def send(device, command, payload, host):
            self.trace.append(('write', payload))
            self.motion = direction(payload, self.home.shutter_config(self.d))
            return {'error': 0}, payload

        self.control.read_fresh = AsyncMock(side_effect=read)
        self.p.son_request = AsyncMock(side_effect=send)

    async def asyncTearDown(self):
        await self.control.close()
        self.home.history.close()
        self.tmp.cleanup()

    def writes(self):
        return [v for k, v in self.trace if k == 'write']

    async def test_same_button_stops_and_never_energizes_two_channels(self):
        for value in ('up', 'down'):
            await self.control.press(self.d, value)
            self.assertEqual(self.motion, value)
            await self.control.press(self.d, value)
            self.assertEqual(self.motion, 'stopped')
        for payload in self.writes():
            self.assertLessEqual(sum(s['switch'] == 'on' for s in payload['switches']), 1)

    async def test_scene_direction_is_idempotent_when_motor_is_already_moving(self):
        for value in ('up','down'):
            self.motion = value
            self.trace.clear()
            await self.control.press(self.d,value,toggle=False)
            self.assertEqual(self.motion,value)
            self.assertEqual(self.writes(),[])

    async def test_scene_unknown_direction_stops_but_is_not_reported_as_started(self):
        self.motion = 'unknown'
        with self.assertRaises(ValueError):
            await self.control.press(self.d,'up',toggle=False)
        self.assertEqual(self.motion,'stopped')
        self.assertTrue(all(payload == relays() for payload in self.writes()))

    async def test_reverse_direction_requires_confirmed_off_and_break(self):
        await self.control.press(self.d, 'up')
        self.trace.clear()
        self.control.BREAK_SECONDS = .6
        with patch('casa_control.shutters.asyncio.sleep', new=AsyncMock()) as pause:
            await self.control.press(self.d, 'down')
            pause.assert_any_await(self.control.BREAK_SECONDS)
        self.assertEqual(self.writes(), [relays(), relays(down=True)])
        self.assertEqual(self.motion, 'down')

    async def test_unconfirmed_off_never_sends_on(self):
        self.motion = 'down'
        self.p.son_request.side_effect = [( {'error': 0}, None), ({'error': 0}, None)]
        self.control.read_fresh.side_effect = ['down', TimeoutError()]
        with self.assertRaises(TimeoutError):
            await self.control.press(self.d, 'up')
        for call in self.p.son_request.await_args_list:
            self.assertEqual(call.args[2], relays())

    async def test_ambiguous_start_is_not_replayed_and_requests_stop(self):
        self.p.son_request.side_effect = [({'error': 0}, relays()), TimeoutError(), ({'error': 0}, None)]
        with self.assertRaises(TimeoutError):
            await self.control.press(self.d, 'up')
        payloads = [c.args[2] for c in self.p.son_request.await_args_list]
        self.assertEqual(payloads, [relays(), relays(up=True), relays()])
        self.assertFalse(self.home.available(self.d))

    async def test_concurrent_same_button_presses_finish_stopped(self):
        await asyncio.gather(self.control.press(self.d, 'up'), self.control.press(self.d, 'up'))
        self.assertEqual(self.motion, 'stopped')
        self.assertEqual(self.writes(), [relays(), relays(up=True), relays()])

    async def test_unknown_or_conflicting_relays_only_stop(self):
        for state in ('unknown', 'conflict'):
            self.motion = state
            self.trace.clear()
            await self.control.press(self.d, 'up')
            self.assertEqual(self.writes(), [relays()])

    async def test_watchdog_and_shutdown_stop_only_commands_started_here(self):
        self.control.MAX_RUN_SECONDS = .01
        await self.control.press(self.d, 'up')
        await asyncio.sleep(.04)
        self.assertEqual(self.motion, 'stopped')
        await self.control.close()
        count = self.p.son_request.await_count
        await self.control.close()
        self.assertEqual(self.p.son_request.await_count, count)

    async def test_disabled_invalid_config_and_raw_relay_writes_rejected(self):
        self.home.shutter_settings['test']['enabled'] = False
        with self.assertRaises(ValueError):
            self.home.validate_command(self.d['id'], {'action': 'shutter', 'value': 'up'})
        self.home.shutter_settings['test'] = {'enabled': True, 'up': 0, 'down': 0}
        self.assertIsNone(self.home.shutter_config(self.d))
        self.home.shutter_settings['test']['down'] = 1
        self.home.validate_command(self.d['id'], {'action': 'shutter', 'value': 'up'})
        for command in [{'action': 'switches', 'value': relays(up=True, down=True)},
                        {'action': 'shutter', 'value': True}, {'action': 'shutter', 'value': 'up', 'outlet': 0}]:
            with self.assertRaises(ValueError):
                self.home.validate_command(self.d['id'], command)
        self.d['last_success'] = time.time() - 70
        with self.assertRaises(ValueError):
            self.home.validate_command(self.d['id'], {'action': 'shutter', 'value': 'up'})
        self.home.validate_command(self.d['id'], {'action': 'shutter', 'value': 'stop'})

    async def test_freshness_requires_received_packet_after_request(self):
        from casa_control.shutters import Shutters
        control = Shutters(self.p)
        started = time.monotonic()
        result = {'addresses': ['192.168.1.77'], 'sequence': '82', 'state': relays(up=True),
                  'received_at': started - 1}
        async def refresh(**kwargs):
            result['received_at'] = time.monotonic()
        with patch('casa_control.lan.refresh_sonoff', new=AsyncMock(side_effect=refresh)), \
             patch('casa_control.lan.read_sonoff', new=AsyncMock(return_value=result)):
            self.assertEqual(await control.read_fresh(self.d, started, 'up'), 'up')

    async def test_explicit_stop_works_with_stale_state_without_starting_motion(self):
        self.d['last_success'] = time.time() - 70
        self.home.validate_command(self.d['id'], {'action': 'shutter', 'value': 'stop'})
        await self.control.press(self.d, 'stop')
        self.assertEqual(self.writes(), [relays()])
        self.control.read_fresh.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
