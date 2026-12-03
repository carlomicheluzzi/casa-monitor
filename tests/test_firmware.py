import asyncio,json,tempfile,time
from pathlib import Path
import unittest
from unittest.mock import AsyncMock,patch
from casa_control.firmware import Firmware
from casa_control.model import Home
from casa_control.adapters import Providers


class Fake:
    def __init__(self):self.updates=[];self.version='old';self.reads=0
    async def firmware_inspect(self,d,check=False):
        self.reads+=1
        return {'version':self.version if d['brand']=='Shelly' else '72.0.0','has_update':self.version!='new' if d['brand']=='Shelly' else None,'offered_version':'new','source':'test'}
    async def firmware_update(self,d,before,expected):self.updates.append(d['serial']);self.version=expected


class FirmwareTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.home=Home(self.root)
        for n in (0,1):self.home.add({'id':f'em-{n}','brand':'Shelly','serial':'s1','kind':'meter','zone':1,'channel':n,'name':'meter','room':'impianto','model':'Shelly EM'})
        self.home.add({'id':'bt-3','aid':3,'brand':'BTicino','serial':'b1','kind':'light','name':'Luce','room':'cucina','model':'Living Now'})
        self.home.add({'id':'son-s2','brand':'Sonoff','serial':'s2','kind':'light','name':'Led','room':'soggiorno','model':'MINI'})
        self.p=Fake();self.f=Firmware(self.home,self.p,self.root/'updater/update.lock')
    async def asyncTearDown(self):await self.f.close();self.home.history.close() if self.home.history else None;self.tmp.cleanup()
    async def test_audit_deduplicates_channels_includes_gateway_and_never_updates(self):
        self.f.audit();task=self.f.task;self.f.audit();self.assertIs(task,self.f.task);await task
        r=self.f.snapshot();self.assertEqual(len(r['devices']),4);self.assertEqual(self.p.updates,[])
        self.assertEqual(self.p.reads,3);self.assertEqual(r['phase'],'done')
    async def test_vendor_and_unknown_targets_cannot_get_update_tokens(self):
        for key in ('BTicino:b1','Sonoff:s2','Tado:missing','Shelly:unknown'):
            with self.assertRaises(ValueError):await self.f.preview(key)
        self.assertEqual(self.p.updates,[])
    async def test_confirmation_is_single_use_and_updates_one_physical_meter(self):
        p=await self.f.preview('Shelly:s1')
        with patch('casa_control.firmware.asyncio.sleep',new=AsyncMock()):
            self.f.start_update(p['token']);self.f.start_update(p['token']);await self.f.task
        self.assertEqual(self.p.updates,['s1']);self.assertEqual(self.f.records['Shelly:s1']['version'],'new')
        self.assertEqual(self.f.phase,'done')
    async def test_expired_confirmation_and_changed_settings_cannot_flash(self):
        p=await self.f.preview('Shelly:s1');self.f.tokens[p['token']]['until']=time.time()-1
        with self.assertRaises(ValueError):self.f.start_update(p['token'])
        self.assertEqual(self.p.updates,[])
    async def test_backup_or_updater_lock_prevents_flash(self):
        import fcntl
        p=await self.f.preview('Shelly:s1')
        self.f.lock_path.parent.mkdir(parents=True,exist_ok=True)
        with self.f.lock_path.open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(ValueError):self.f.start_update(p['token'])
        self.assertEqual(self.p.updates,[])
    async def test_timeout_after_acceptance_never_replays_flash(self):
        async def accepted(d,before,expected):self.p.updates.append(d['serial']);self.p.version=expected;raise TimeoutError()
        self.p.firmware_update=accepted;p=await self.f.preview('Shelly:s1')
        with patch('casa_control.firmware.asyncio.sleep',new=AsyncMock()):self.f.start_update(p['token']);await self.f.task
        self.assertEqual(self.p.updates,['s1']);self.assertEqual(self.f.phase,'done')
    async def test_restart_does_not_repeat_an_unknown_update(self):
        self.f.records={'Shelly:s1':{'status':'updating','expected_version':'new'}};self.f.save()
        replacement=Firmware(self.home,self.p,self.f.lock_path)
        self.assertEqual(replacement.records['Shelly:s1']['status'],'unconfirmed');self.assertEqual(self.p.updates,[])
    async def test_cloud_observation_keeps_its_original_date(self):
        path=self.home.data/'firmware-cloud-observations.json';path.write_text(json.dumps({'Sonoff':{'s2':{'version':'3.8.1','offered_version':'3.8.1','observed_at':123}}}))
        self.f.audit();await self.f.task
        r=next(r for r in self.f.snapshot()['devices'] if r['brand']=='Sonoff')
        self.assertEqual(r['version_at'],123);self.assertFalse(r['can_update']);self.assertEqual(self.p.updates,[])
    async def test_failed_audit_retains_last_version_without_claiming_latest(self):
        self.f.records={'Shelly:s1':{'version':'old','version_at':1,'status':'available','offer_at':time.time()}}
        self.p.firmware_inspect=AsyncMock(side_effect=TimeoutError());self.f.audit();await self.f.task
        r=next(r for r in self.f.snapshot()['devices'] if r['brand']=='Shelly')
        self.assertEqual(r['version'],'old');self.assertFalse(r['can_update']);self.assertEqual(r['status'],'unreachable')
    async def test_adapter_rejects_non_em_and_changed_offer_before_any_write(self):
        p=Providers(self.home);p.session=object()
        d=self.home.devices['em-0'];p.firmware_inspect=AsyncMock(return_value={'version':'old','offered_version':'changed','has_update':True})
        with self.assertRaises(ValueError):await p.firmware_update(d,'old','new')
        with self.assertRaises(ValueError):await p.firmware_update(self.home.devices['bt-3'],'old','new')
    async def test_api_auth_and_free_form_ota_urls_are_rejected(self):
        from aiohttp.test_utils import TestClient,TestServer
        from casa_control.server import create_app,FIRMWARE
        app=create_app(self.home,live=False);app[FIRMWARE].providers=self.p
        async with TestClient(TestServer(app)) as client:
            state=await(await client.get('/api/state')).json();token=state['token']
            self.assertEqual((await client.post('/api/firmware/audit',json={})).status,403)
            headers={'X-Casa-Token':token}
            self.assertEqual((await client.post('/api/firmware/preview',json={'key':'Shelly:s1','url':'http://evil'},headers=headers)).status,400)
            self.assertEqual((await client.post('/api/firmware/start',json={'token':'invented'},headers=headers)).status,400)
            self.assertEqual((await client.post('/api/firmware/audit',json={},headers=headers)).status,202)
            await app[FIRMWARE].task
        # create_app cleanup closes the shared fixture DB.
        self.home.history=None
