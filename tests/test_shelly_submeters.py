import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from casa_control.adapters import Providers
from casa_control.model import Home


class ShellySubmeterTests(unittest.IsolatedAsyncioTestCase):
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
