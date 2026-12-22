import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from casa_control.adapters import Providers
from casa_control.model import Home


class ShellySubmeterTests(unittest.IsolatedAsyncioTestCase):
    async def test_plug_m_is_a_controllable_socket_with_confirmed_identity(self):
        serial = 'aabbccddeeff'
        did = f'plug-{serial}'
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)/'casa-control'
            data.mkdir()
            (data/'shelly-submeters.json').write_text(json.dumps({
                serial: {'name': 'Albero', 'room': 'soggiorno', 'host': '192.168.1.169',
                         'model': 'Shelly Plug M Gen3'},
            }))
            home = Home(Path(temporary))
            self.addCleanup(home.history.close)
            providers = Providers(home)
            providers.session = MagicMock()
            identity = {'gen': 3, 'model': 'S3PL-30110EU', 'id': f'shellyplugmg3-{serial}'}
            status = {'id': 0, 'output': False, 'apower': 0}
            with patch('casa_control.adapters.bounded_json', AsyncMock(side_effect=[identity, status])):
                await providers.shelly_submeters_poll()
            plug = home.devices[did]
            self.assertEqual((plug['kind'], plug['room']), ('socket', 'soggiorno'))
            self.assertFalse(plug['state']['on'])
            self.assertFalse(plug['boiler_control'])
            active = dict(status, output=True, apower=6)
            command = {'action': 'on', 'value': True}
            with patch('casa_control.adapters.bounded_json',
                       AsyncMock(side_effect=[identity, status, {'was_on': False}, active])):
                await providers.command(plug, command)
            providers.session.post.assert_called_once_with('http://192.168.1.169/rpc/Switch.Set',
                allow_redirects=False, json={'id': 0, 'on': True})
            self.assertTrue(plug['state']['on'])
            with patch('casa_control.adapters.bounded_json', AsyncMock(return_value=dict(identity, gen=4))):
                with self.assertRaisesRegex(ValueError, 'Identità'):
                    await providers.command(plug, command)
            self.assertEqual(providers.session.post.call_count, 1)

    async def test_boiler_reading_is_identity_checked_and_never_part_of_the_main_total(self):
        serial = 'aabbccddeeff'
        did = f'1pm-{serial}'
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)/'casa-control'
            data.mkdir()
            (data/'shelly-submeters.json').write_text(json.dumps({
                serial: {'name': 'Boiler Gloria', 'room': 'bagno-gloria', 'host': '192.168.1.166'},
            }))
            home = Home(Path(temporary))
            self.addCleanup(home.history.close)
            for idx in range(4):
                meter = f'em-{idx}'
                home.add(dict(id=meter, name=meter, kind='meter', brand='Shelly', room='impianto', serial=meter))
                home.update(meter, {'power_w': 500})
            providers = Providers(home)
            providers.session = MagicMock()
            identity = {'gen': 4, 'model': 'S4SW-001P16EU', 'id': f'shelly1pmg4-{serial}'}
            status = {'id': 0, 'output': True, 'apower': 1498.3, 'aenergy': {'total': 1234}}
            with patch('casa_control.adapters.bounded_json', AsyncMock(side_effect=[identity, status])):
                await providers.shelly_submeters_poll()
            row = next(item for item in home.snapshot()['devices'] if item['id'] == did)
            self.assertEqual(row['room'], 'bagno-gloria')
            self.assertEqual(row['state'], {'relay_on': True, 'power_w': 1498.3, 'energy_kwh': 1.234})
            self.assertTrue(row['available'])
            self.assertFalse(row['controllable'])
            self.assertEqual(home.energy()['total_w'], 2000)
            with self.assertRaises(ValueError):
                home.validate_command(did, {'action': 'on', 'value': False})
            self.assertEqual(providers.session.get.call_count, 2)
            providers.session.post.assert_not_called()

            wrong_identity = dict(identity, id='shelly1pmg4-000000000000')
            with patch('casa_control.adapters.bounded_json', AsyncMock(return_value=wrong_identity)), \
                    patch('casa_control.lan.addresses', return_value=[]):
                await providers.shelly_submeters_poll()
            self.assertFalse(home.available(home.devices[did]))
            self.assertEqual(providers.session.get.call_count, 3)
            self.assertEqual(home.energy()['total_w'], 2000)

    async def test_boiler_commands_require_opt_in_and_confirm_origin_even_when_already_off(self):
        serial = 'aabbccddeeff'
        did = f'1pm-{serial}'
        other = '112233445566'
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)/'casa-control'
            data.mkdir()
            (data/'shelly-submeters.json').write_text(json.dumps({
                serial: {'name': 'Boiler Carlo', 'room': 'bagno-carlo', 'host': '192.168.1.168', 'boiler_control': True},
                other: {'name': 'Lavanderia', 'room': 'bagno-gloria', 'host': '192.168.1.170'},
            }))
            home = Home(Path(temporary))
            self.addCleanup(home.history.close)
            home.update(did, {'relay_on': False})
            home.update(f'1pm-{other}', {'relay_on': True})
            command = {'action': 'on', 'value': False}
            boiler = home.validate_command(did, command)
            with self.assertRaises(ValueError):
                home.validate_command(f'1pm-{other}', command)
            providers = Providers(home)
            providers.session = MagicMock()
            identity = {'gen': 4, 'model': 'S4SW-001P16EU', 'id': f'shelly1pmg4-{serial}'}
            status = {'id': 0, 'output': False, 'apower': 0, 'tag': 'rpi-aaaaaaaaaaaa'}
            with patch('casa_control.adapters.secrets.token_hex', return_value='aaaaaaaaaaaa'), \
                    patch('casa_control.adapters.bounded_json', AsyncMock(side_effect=[identity, status, {'was_on': False}, status])):
                await providers.command(boiler, command)
            providers.session.post.assert_called_once_with('http://192.168.1.168/rpc/Switch.Set', allow_redirects=False,
                json={'id': 0, 'on': False, 'tag': 'rpi-aaaaaaaaaaaa'})
            self.assertTrue(home.available(boiler))
            with patch('casa_control.adapters.bounded_json', AsyncMock(side_effect=[identity, status, {'was_on': True}, status])):
                with self.assertRaisesRegex(ValueError, 'non ha confermato'):
                    await providers.command(boiler, command)
            self.assertFalse(home.available(boiler))
            self.assertEqual(providers.session.post.call_count, 2)

            legacy = {'id': 0, 'output': True, 'apower': 1500}
            home.update(did, {'relay_on': False})
            with patch('casa_control.adapters.bounded_json', AsyncMock(side_effect=[identity, dict(legacy, output=False, apower=0), {'was_on': False}, legacy])):
                await providers.command(boiler, {'action':'on','value':True})
            self.assertEqual(providers.session.post.call_args.kwargs['json'], {'id': 0, 'on': True})
            self.assertTrue(boiler['state']['relay_on'])

            home.update(did, {'relay_on': False})
            with patch('casa_control.adapters.bounded_json', AsyncMock(return_value=dict(identity, id=f'shelly1pmg4-{other}'))):
                with self.assertRaisesRegex(ValueError, 'Identità'):
                    await providers.command(boiler, {'action':'on','value':True})
            self.assertEqual(providers.session.post.call_count, 3)
