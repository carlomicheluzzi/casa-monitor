from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from casa_control.home_connect import APPLIANCES, MODEL, SCOPE, HomeConnect, HomeConnectError
from casa_control.model import write_json

CLIENT = 'A' * 64
DEVICE = {
    'brand':'Bosch', 'type':'Dishwasher', 'vib':MODEL, 'haId':'test-dishwasher', 'connected':True,
}
INVENTORY = {'data':{'homeappliances':[DEVICE, {'brand':'Bosch','type':'Oven','vib':MODEL}]}}
RUNNING = {'data':{'status':[
    {'key':'BSH.Common.Status.OperationState','value':'BSH.Common.EnumType.OperationState.Run'},
    {'key':'BSH.Common.Status.DoorState','value':'BSH.Common.EnumType.DoorState.Closed'},
]}}
PROGRAM = {'data':{'key':'Dishcare.Dishwasher.Program.Eco50','options':[
    {'key':'BSH.Common.Option.RemainingProgramTime','value':2460},
]}}
TOKENS = {'access_token':'my-test-access','refresh_token':'my-test-refresh','expires_in':86400}


class HomeConnectTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.bosch = HomeConnect(Path(directory.name))

    @patch('casa_control.home_connect.request', new_callable=AsyncMock)
    async def test_device_authorization_and_cycle_use_read_only_scope(self, request):
        request.side_effect = [
            (200, {'device_code':'private-code','user_code':'ABCD-EFGH',
                   'verification_uri':'https://api.home-connect.com/security/oauth/device'}, 600),
            (400, {'error':'authorization_pending'}, 600),
            (200, TOKENS, 600), (200, INVENTORY, 600),
            (200, INVENTORY, 600), (200, RUNNING, 600), (200, PROGRAM, 600),
        ]
        public = await self.bosch.begin(CLIENT)
        self.assertEqual(public['code'], 'ABCD-EFGH')
        self.assertNotIn('private-code', repr(public))
        self.assertEqual(request.await_args.kwargs['form']['scope'], SCOPE)
        self.assertEqual(SCOPE, 'IdentifyAppliance Dishwasher-Monitor')
        self.assertFalse((await self.bosch.finish())['linked'])
        self.bosch.pending['retry'] = 0
        self.assertTrue((await self.bosch.finish())['linked'])
        self.assertEqual(self.bosch.access.stat().st_mode & 0o777, 0o600)
        self.assertEqual([x.args[1] for x in request.await_args_list],
                         ['/device_authorization', '/token', '/token', APPLIANCES,
                          APPLIANCES, APPLIANCES+'/test-dishwasher/status', APPLIANCES+'/test-dishwasher/programs/active'])
        result = self.bosch.snapshot()
        self.assertTrue(result['fresh'])
        self.assertEqual((result['state'],result['program'],result['remaining_s']), ('RUNNING','Eco 50 °C',2460))
        self.assertNotIn('my-test', repr(result))

    @patch('casa_control.home_connect.request', new_callable=AsyncMock)
    async def test_refresh_rotates_credentials_and_handles_offline_device(self, request):
        write_json(self.bosch.access, {'client_id':CLIENT,'access_token':'expired',
                   'refresh_token':'old-refresh','expires_at':0})
        request.side_effect = [
            (200, TOKENS, 600),
            (200, {'data':{'homeappliances':[dict(DEVICE, connected=False)]}}, 600),
        ]
        await self.bosch.refresh()
        self.assertEqual(request.await_args_list[0].kwargs['form']['refresh_token'], 'old-refresh')
        self.assertIn('my-test-refresh', self.bosch.access.read_text())
        self.assertEqual(request.await_count, 2)
        self.assertEqual(self.bosch.snapshot()['cloud_status'], 'device_offline')
        self.assertFalse(self.bosch.snapshot()['fresh'])

    @patch('casa_control.home_connect.request', new_callable=AsyncMock)
    async def test_refuses_link_for_wrong_machine(self, request):
        request.side_effect = [
            (200, {'device_code':'private','user_code':'123456','verification_uri':'https://api.home-connect.com/device'}, 600),
            (200, TOKENS, 600),
            (200, {'data':{'homeappliances':[dict(DEVICE, vib='Other')]}}, 600),
        ]
        await self.bosch.begin(CLIENT)
        with self.assertRaises(HomeConnectError):
            await self.bosch.finish()
        self.assertFalse(self.bosch.access.exists())
