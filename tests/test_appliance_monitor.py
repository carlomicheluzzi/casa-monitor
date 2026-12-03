import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock

from casa_control.appliance_monitor import ApplianceMonitor, CloudError, LAUNDRY


class ApplianceMonitorTests(unittest.IsolatedAsyncioTestCase):
    async def test_audit_and_dashboard_share_refresh_preserve_offline_semantics(self):
        with TemporaryDirectory() as tmp:
            monitor = ApplianceMonitor(Path(tmp))
            monitor.credentials.write_text(json.dumps({
                'api_key':'fake-key', 'access_token':'old', 'refresh_token':'rotating',
            }))

            async def request(session, path, headers=None, refresh_token=None):
                if path == '/appliances' and headers['Authorization'] == 'Bearer old':
                    raise CloudError(401)
                if path == '/token/refresh':
                    self.assertEqual(refresh_token, 'rotating')
                    return {'accessToken':'access'*10,'refreshToken':'refresh'*10}
                if path == '/appliances':
                    return [{'applianceId':kind,'applianceType':kind} for kind in LAUNDRY]
                kind = path.split('/')[2]
                if path.endswith('/info'):
                    return {'applianceInfo':{'model':LAUNDRY[kind][2],'pnc':LAUNDRY[kind][3]}}
                return {'connectionState':'connected' if kind=='TD' else 'disconnected',
                        'properties':{'reported':{'applianceState':'RUNNING','timeToEnd':900,
                        'applianceMainBoardSwVersion':'board\x00','networkInterface':{'swVersion':'wifi'},
                        'applianceInfo':{'serialNumber':'never-publish-this'},'alerts':[]}}}

            monitor.request = AsyncMock(side_effect=request)
            await asyncio.gather(monitor.refresh(), monitor.refresh())
            self.assertEqual(sum(call.args[1] == '/token/refresh' for call in monitor.request.await_args_list), 1)
            saved = json.loads(monitor.credentials.read_text())
            self.assertEqual(saved['refresh_token'], 'refresh'*10)
            state = monitor.snapshot()
            washer, dryer = state['devices'][:2]
            self.assertFalse(washer['fresh'])
            self.assertIsNone(washer['remaining_s'])
            self.assertTrue(dryer['fresh'])
            self.assertEqual(dryer['remaining_s'],900)
            self.assertEqual(dryer['main_board_firmware'],'board')
            self.assertNotIn('never-publish-this',json.dumps(state))
            self.assertNotIn(saved['access_token'],json.dumps(state))
