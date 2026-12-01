"""Linux discovery boundaries, without sending traffic to real devices."""
import json
import unittest
from unittest.mock import Mock, patch

from casa_control import lan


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
