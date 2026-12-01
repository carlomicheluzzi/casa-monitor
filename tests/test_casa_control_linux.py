"""Linux discovery boundaries, without sending traffic to real devices."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from casa_control import lan


class ReconnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_late_wifi_connection_recovers_once_and_clears_stale_fields(self):
        from casa_control.server import NETWORK, PROVIDERS, refresh_network
        providers = Mock(network_changed=AsyncMock())
        app = {NETWORK: {'status': 'waiting'}, PROVIDERS: providers}
        online = {'ipv4': '192.168.1.164', 'interface': 'wlan0', 'gateway': '192.168.1.1'}
        with patch('casa_control.lan.network', side_effect=[RuntimeError(), online, online, RuntimeError()]):
            await refresh_network(app)
            providers.network_changed.assert_not_awaited()
            self.assertEqual(app[NETWORK]['status'], 'offline')
            await refresh_network(app)
            providers.network_changed.assert_awaited_once()
            self.assertNotIn('message', app[NETWORK])
            await refresh_network(app)
            providers.network_changed.assert_awaited_once()
            await refresh_network(app)
            self.assertEqual(providers.network_changed.await_count, 2)
            self.assertNotIn('ipv4', app[NETWORK])

    async def test_reconnect_invalidates_old_transports_without_replaying_commands(self):
        from casa_control.adapters import Providers
        from casa_control.model import Home
        with tempfile.TemporaryDirectory() as directory:
            home = Home(Path(directory))
            try:
                home.add({'id': 'light', 'name': 'Light', 'kind': 'light', 'brand': 'BTicino',
                          'room': 'soggiorno', 'serial': 'test'})
                home.update('light', {'on': True})
                home.add({'id': 'son-mini', 'name': 'Mini', 'kind': 'light', 'brand': 'Sonoff',
                          'room': 'soggiorno', 'serial': 'mini'})
                home.devices['son-mini']['last_transport_success'] = 9999999999
                providers = Providers(home)
                pairing = Mock(close=AsyncMock(side_effect=OSError('Network lost')))
                providers.bt_pairing = pairing
                providers.bt_verified.add('light')
                providers.son_endpoints['mini'] = '192.168.0.23'
                providers.son_sequences['mini'] = '41'
                providers.matter = Mock(returncode=None)
                providers.command = AsyncMock()
                with patch('casa_control.lan.close') as close:
                    await providers.network_changed()
                close.assert_called_once()
                pairing.close.assert_awaited_once()
                self.assertIsNone(providers.bt_pairing)
                self.assertFalse(providers.bt_verified)
                self.assertTrue(providers.bt_needs_discovery)
                self.assertFalse(providers.son_endpoints)
                self.assertEqual(providers.son_sequences, {'mini': '41'})
                self.assertFalse(home.available(home.devices['light']))
                with self.assertRaises(ValueError):
                    home.validate_command('son-mini', {'action': 'on', 'value': True})
                providers.matter.terminate.assert_called_once()
                providers.command.assert_not_awaited()
            finally:
                home.history.close()


class LinuxNetworkTests(unittest.TestCase):
    @patch('casa_control.lan.platform.system', return_value='Linux')
    @patch('casa_control.lan.run')
    def test_selects_private_address_on_lowest_metric_default_route(self, run, system):
        run.side_effect = [json.dumps([{'dev': 'wlan0', 'metric': 600, 'gateway': '192.168.1.1'},
                                      {'dev': 'eth0', 'metric': 100, 'gateway': '192.168.0.1'}]),
                           json.dumps([{'addr_info': [{'family': 'inet', 'scope': 'global',
                                                      'local': '192.168.0.149', 'prefixlen': 24}]}])]
        self.assertEqual(lan.network(), {'interface': 'eth0', 'ipv4': '192.168.0.149',
                                         'subnet': '192.168.0.0/24', 'gateway': '192.168.0.1'})

    @patch('casa_control.lan.platform.system', return_value='Linux')
    @patch('casa_control.lan.run', return_value='[]')
    def test_missing_default_route_is_offline(self, run, system):
        with self.assertRaises(RuntimeError):
            lan.network()

    @patch('casa_control.lan.platform.system', return_value='Linux')
    @patch('casa_control.lan.network', return_value={'subnet': '192.168.1.0/24'})
    @patch('casa_control.lan.discovery')
    def test_gateway_must_match_identity_model_and_local_subnet(self, discovery, network, system):
        gateway = {'properties': {'id': 'expected', 'md': 'Legrand gateway'},
                   'addresses': ['192.168.0.39'], 'port': 5001}
        discovery.return_value.gateways.return_value = [gateway]
        with self.assertRaises(ValueError):
            lan.gateway_record('expected')
        gateway['addresses'] = ['192.168.1.39']
        self.assertEqual(lan.gateway_record('expected')['addresses'], ['192.168.1.39'])
        gateway['properties']['id'] = 'another-device'
        with self.assertRaises(ValueError):
            lan.gateway_record('expected')


class SonoffLinuxTests(unittest.IsolatedAsyncioTestCase):
    async def test_identical_sequence_needs_new_wire_receipt_to_renew_state(self):
        from casa_control.adapters import Providers
        from casa_control.model import Home
        with tempfile.TemporaryDirectory() as directory:
            home = Home(Path(directory))
            try:
                home.add({'id': 'son-mini', 'name': 'Ingresso', 'kind': 'light', 'brand': 'Sonoff',
                          'room': 'ingresso', 'serial': 'mini'})
                providers = Providers(home)
                providers.son_module = Mock()
                providers.son_request = AsyncMock(return_value=({'error': 404}, None))
                device = {'deviceid': 'mini', 'devicekey': 'private'}
                result = {'addresses': ['192.168.1.24'], 'sequence': '41',
                          'received_at': time.monotonic() - 2, 'state': {'switch': 'on'}}
                with patch('casa_control.lan.read_sonoff', new=AsyncMock(return_value=result)):
                    await providers.son_read(device)
                    self.assertTrue(home.devices['son-mini']['state']['on'])
                    self.assertTrue(home.available(home.devices['son-mini']))
                    # The cache still contains the same packet after state expiry.
                    expired = time.time() - 70
                    home.devices['son-mini']['last_success'] = expired
                    await providers.son_read(device)
                    self.assertEqual(home.devices['son-mini']['last_success'], expired)
                    self.assertFalse(home.available(home.devices['son-mini']))
                    # An actual new response with unchanged seq confirms unchanged ON.
                    result['received_at'] = time.monotonic()
                    await providers.son_read(device)
                    self.assertTrue(home.available(home.devices['son-mini']))
                    # Previously unconsumed but old wire data cannot refresh the state.
                    home.devices['son-mini']['last_success'] = expired
                    providers.son_receipts.clear()
                    result['received_at'] = time.monotonic() - 120
                    result['sequence'] = '42'
                    await providers.son_read(device)
                    self.assertFalse(home.available(home.devices['son-mini']))
            finally:
                home.history.close()

    def test_receipt_must_belong_to_the_exact_cached_payload(self):
        instance = lan.Discovery.__new__(lan.Discovery)
        instance.condition = threading.Condition()
        instance.receipts = {'device._ewelink._tcp.local.': (b'new payload', 123.0)}
        info = Mock(properties={b'id': b'device'}, port=8081, text=b'old payload')
        info.parsed_scoped_addresses.return_value = ['192.168.1.24']
        instance.zc = Mock()
        instance.zc.get_service_info.return_value = info
        self.assertIsNone(instance.info('_ewelink._tcp.local.', 'device._ewelink._tcp.local.')['received_at'])
        info.text = b'new payload'
        self.assertEqual(instance.info('_ewelink._tcp.local.', 'device._ewelink._tcp.local.')['received_at'], 123.0)

    @patch('casa_control.lan.platform.system', return_value='Linux')
    @patch('casa_control.lan.discovery')
    async def test_wrong_device_id_is_rejected_before_decrypting(self, discovery, system):
        discovery.return_value.info.return_value = {'properties': {'id': 'other'}, 'port': 8081}
        decrypt = Mock()
        with self.assertRaises(ValueError):
            await lan.read_sonoff({'deviceid': 'expected', 'devicekey': 'private'}, decrypt)
        decrypt.assert_not_called()

    @patch('casa_control.lan.platform.system', return_value='Linux')
    @patch('casa_control.lan.discovery')
    async def test_encrypted_state_keeps_sequence_and_never_exposes_key(self, discovery, system):
        discovery.return_value.info.return_value = {
            'properties': {'id': 'expected', 'encrypt': 'true', 'data1': 'cipher', 'iv': 'iv', 'seq': '41'},
            'port': 8081, 'addresses': ['192.168.1.23']}
        decrypt = Mock(return_value='{"switch":"off","secret":"vendor-extra"}')
        result = await lan.read_sonoff({'deviceid': 'expected', 'devicekey': 'private'}, decrypt)
        self.assertEqual(result['sequence'], '41')
        self.assertEqual(result['state'], {'switch': 'off'})
        self.assertNotIn('private', json.dumps(result))
        self.assertNotIn('vendor-extra', json.dumps(result))


if __name__ == '__main__':
    unittest.main()
