from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from casa_control.tado_actions import ACCOUNT, HOPS, LOGIN, TadoActions, TadoError, request
from casa_control.model import write_json


class TadoQuickActionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = SimpleNamespace(data=Path(directory.name), devices={
            'valve': {'brand': 'Tado', 'kind': 'thermostat', 'serial': 'VA01-TEST'},
        })
        self.actions = TadoActions(home)

    @patch('casa_control.tado_actions.request', new_callable=AsyncMock)
    async def test_link_matches_valve_and_never_acts(self, request):
        request.side_effect = [
            (200, {'device_code': 'private-code', 'user_code': 'AB12CD', 'expires_in': 300}),
            (400, {'error': 'authorization_pending'}),
            (200, {'access_token': 'access-test', 'refresh_token': 'refresh-test', 'expires_in': 600}),
            (200, {'homes': [{'id': 42}, {'id': 58}]}),
            (200, {'rooms': [{'devices': [{'serialNumber': 'VA01-TEST'}]}]}),
            (200, {'rooms': []}),
        ]
        self.assertEqual(await self.actions.begin_link(), {'code': 'AB12CD', 'url': LOGIN+'/device'})
        self.assertFalse((await self.actions.finish_link())['linked'])
        self.assertFalse(self.actions.configured)
        self.actions.pending['retry'] = 0
        self.assertTrue((await self.actions.finish_link())['linked'])
        self.assertTrue(self.actions.configured)
        self.assertEqual(self.actions.credentials_path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn('refresh-test', repr(self.actions.snapshot()))
        urls = [call.args[2] for call in request.await_args_list]
        self.assertEqual(urls[-3:], [ACCOUNT, HOPS+'/homes/42/roomsAndDevices', HOPS+'/homes/58/roomsAndDevices'])

    @patch('casa_control.tado_actions.time.time', return_value=1000)
    @patch('casa_control.tado_actions.request', new_callable=AsyncMock)
    async def test_refresh_then_native_timer_and_restore(self, request, clock):
        write_json(self.actions.credentials_path, {'home_id': '42', 'refresh_token': 'old', 'expires_at': 500})
        request.side_effect = [
            (200, {'access_token': 'new', 'refresh_token': 'rotated', 'expires_in': 600}),
            (200, {'status': 'success'}), (200, {'status': 'success'}), (204, {})
        ]
        self.assertEqual((await self.actions.command('boost'))['boost_until'], 2800)
        clock.return_value = 1100
        self.assertEqual((await self.actions.command('boost'))['boost_until'], 2900)
        self.assertEqual(TadoActions(self.actions.home).snapshot()['boost_until'], 2900)
        self.assertIsNone((await self.actions.command('resume'))['boost_until'])
        self.assertEqual(self.actions.snapshot()['last_action'], 'resume')
        self.assertEqual([x.args[2] for x in request.await_args_list],
                         [LOGIN+'/token', HOPS+'/homes/42/quickActions/boost?ngsw-bypass=true',
                          HOPS+'/homes/42/quickActions/boost?ngsw-bypass=true', HOPS+'/homes/42/quickActions/resumeSchedule?ngsw-bypass=true'])
        self.assertIn('rotated', self.actions.credentials_path.read_text())

    @patch('casa_control.tado_actions.request', new_callable=AsyncMock)
    async def test_failed_action_not_replayed_or_shown_as_active(self, request):
        write_json(self.actions.credentials_path, {'home_id': '42', 'access_token': 'access',
                   'refresh_token': 'refresh', 'expires_at': 4000000000})
        request.return_value = (401, {})
        with self.assertRaises(TadoError):
            await self.actions.command('boost')
        self.assertEqual(request.await_count, 1)
        self.assertFalse(self.actions.configured)
        self.assertIsNone(self.actions.snapshot()['boost_until'])


class TadoResponseTests(unittest.IsolatedAsyncioTestCase):
    async def response(self, status, content, *, quick_action):
        async def chunks(size):
            yield content

        @asynccontextmanager
        async def send(method, url, **kwargs):
            if quick_action:
                self.assertEqual(kwargs['headers']['Content-Type'], 'application/json')
            yield SimpleNamespace(status=status, content=SimpleNamespace(iter_chunked=chunks))

        return await request(SimpleNamespace(request=send), 'POST', HOPS, quick_action=quick_action)

    async def test_empty_200_is_a_quick_action_confirmation_only(self):
        for body in (b'', b' \r\n'):
            self.assertEqual(await self.response(200, body, quick_action=True), (200, {'status': 'success'}))
        self.assertEqual(await self.response(200, b'', quick_action=False), (200, {}))

    async def test_unexpected_content_and_http_errors_are_not_success(self):
        with self.assertLogs('casa_control.tado_actions', 'WARNING'):
            with self.assertRaises(TadoError):
                await self.response(200, b'<html>Unexpected response</html>', quick_action=True)
        self.assertEqual(await self.response(401, b'Unauthorized', quick_action=True), (401, {}))
        self.assertEqual(await self.response(204, b'', quick_action=True), (204, {}))


if __name__ == '__main__':
    unittest.main()
