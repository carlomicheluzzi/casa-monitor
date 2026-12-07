import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock

from casa_control.model import Home,write_json,read_json
from casa_control.scenes import Scenes


class SceneTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.home=Home(Path(self.tmp.name))
        async def command(d,cmd):
            key={'on':'on','setpoint':'setpoint_c','mode':'mode'}[cmd['action']]
            if d.get('boiler_control'):
                key = 'relay_on'
            self.home.update(d['id'],dict(d['state'],**{key:cmd['value']}))
        self.provider=Mock(command=AsyncMock(side_effect=command),shutters=Mock(press=AsyncMock()))
        self.engine=Scenes(self.home,self.provider)
        self.add('light','light','BTicino',{'on':True})
        self.add('socket','socket','Sonoff',{'on':True})
        self.add('t','thermostat','Tado',{'setpoint_c':21.5,'mode':'heat'})
        self.add('sensor','sensor','Tado',{'setpoint_c':20,'mode':'off'})
        self.add('blind','blind','Sonoff',{'active_direction':'up'},model='DUALR2')
        self.home.shutter_settings['blind']={'enabled':True,'up':0,'down':1}

    def add(self,did,kind,brand,state,**extra):
        self.home.add(dict(id=did,name=did,room='soggiorno',kind=kind,brand=brand,serial=did,**extra))
        self.home.update(did,state)

    async def asyncTearDown(self):
        await self.engine.close()
        self.home.history.close();self.tmp.cleanup()

    async def run_scene(self,scene,groups=None):
        preview=self.engine.preview(scene,groups)
        self.engine.start(preview['token'])
        await self.engine.task
        return self.engine.jobs[-1]

    async def test_preview_has_no_actuator_writes_and_excludes_sockets(self):
        preview=self.engine.preview('lights-off')
        self.assertEqual([p['id'] for p in preview['plan']],['light'])
        self.provider.command.assert_not_awaited()
        self.provider.shutters.press.assert_not_awaited()

    async def test_boiler_scenes_only_act_on_opted_in_boilers(self):
        self.add('carlo','submeter','Shelly',{'relay_on':False},boiler_control=True)
        self.add('gloria','submeter','Shelly',{'relay_on':True},boiler_control=True)
        self.add('laundry','submeter','Shelly',{'relay_on':True})
        self.assertTrue(self.engine.snapshot()['boilers_configured'])
        self.assertNotIn('boilers',{d['group'] for d in self.engine.plan('leave')})
        planned = self.engine.preview('boilers-off')['plan']
        self.assertEqual([d['id'] for d in planned],['carlo','gloria'])
        self.provider.command.assert_not_awaited()
        self.assertEqual((await self.run_scene('boilers-off'))['status'],'done')
        self.assertEqual(self.provider.command.await_count,2)
        self.assertTrue(self.home.devices['laundry']['state']['relay_on'])
        self.assertEqual((await self.run_scene('return',['boilers']))['status'],'done')
        self.assertTrue(self.home.devices['carlo']['state']['relay_on'])
        self.assertTrue(self.home.devices['gloria']['state']['relay_on'])

    async def test_single_boiler_preview_and_confirmation_keep_the_selected_device(self):
        self.add('carlo','submeter','Shelly',{'relay_on':False},boiler_control=True)
        self.add('gloria','submeter','Shelly',{'relay_on':False},boiler_control=True)
        self.add('laundry','submeter','Shelly',{'relay_on':False})
        for selected, other in [('carlo','gloria'), ('gloria','carlo')]:
            for scene, on in [('boilers-on',True), ('boilers-off',False)]:
                self.provider.command.reset_mock()
                preview = self.engine.preview(scene,device_id=selected)
                self.assertEqual([row['id'] for row in preview['plan']],[selected])
                self.provider.command.assert_not_awaited()
                self.engine.start(preview['token'])
                await self.engine.task
                self.provider.command.assert_awaited_once_with(self.home.devices[selected],{'action':'on','value':on})
                self.assertIs(self.home.devices[selected]['state']['relay_on'],on)
                self.assertFalse(self.home.devices[other]['state']['relay_on'])
        for scene, target in [('boilers-on','laundry'),('boilers-off','missing'),('lights-off','carlo')]:
            with self.assertRaises(ValueError):
                self.engine.preview(scene,device_id=target)

    async def test_exit_and_return_restore_previous_state_not_arbitrary_targets(self):
        job=await self.run_scene('leave')
        self.assertEqual(job['status'],'done')
        self.assertFalse(self.home.devices['light']['state']['on'])
        self.assertEqual(self.home.devices['t']['state']['setpoint_c'],5)
        self.assertEqual(self.home.devices['sensor']['state']['mode'],'heat')
        self.assertTrue(self.home.devices['socket']['state']['on'])
        job=await self.run_scene('return')
        self.assertEqual(job['status'],'done')
        self.assertTrue(self.home.devices['light']['state']['on'])
        self.assertEqual(self.home.devices['t']['state']['setpoint_c'],21.5)
        self.assertEqual(self.home.devices['sensor']['state']['mode'],'off')
        self.assertEqual(self.engine.memory['climate'],{})

    async def test_repeat_frost_keeps_original_temperature_and_respects_new_manual_change(self):
        await self.run_scene('frost')
        await self.run_scene('frost')
        self.assertEqual(self.engine.memory['climate']['t']['before']['setpoint_c'],21.5)
        self.home.update('t',{'setpoint_c':19,'mode':'heat'})
        job=await self.run_scene('climate-restore')
        self.assertEqual(self.home.devices['t']['state']['setpoint_c'],19)
        self.assertEqual(job['status'],'partial')
        self.assertIn('Modificato',next(r for r in job['results'] if r['id']=='t')['message'])

    async def test_double_confirmation_only_runs_once(self):
        p=self.engine.preview('lights-off')
        first=self.engine.start(p['token']);second=self.engine.start(p['token'])
        self.assertEqual(first,second)
        await self.engine.task
        self.provider.command.assert_awaited_once()

    async def test_changed_state_after_preview_is_not_overwritten(self):
        p=self.engine.preview('lights-off')
        self.home.update('light',{'on':False})
        self.engine.start(p['token']);await self.engine.task
        self.provider.command.assert_not_awaited()
        self.assertEqual(self.engine.jobs[-1]['status'],'partial')

    async def test_stale_devices_are_reported_not_claimed_successful(self):
        self.home.fail('light')
        job=await self.run_scene('lights-off')
        self.assertEqual(job['status'],'partial')
        self.assertEqual(job['results'][0]['status'],'skipped')
        self.provider.command.assert_not_awaited()

    async def test_unconfirmed_write_is_not_retried(self):
        self.provider.command.side_effect=TimeoutError()
        job=await self.run_scene('lights-off')
        self.provider.command.assert_awaited_once()
        self.assertEqual(job['results'][0]['status'],'unconfirmed')

    async def test_missing_light_value_does_not_create_an_unrestorable_snapshot(self):
        self.home.update('light',{})
        job=await self.run_scene('lights-off')
        self.assertEqual(job['results'][0]['status'],'skipped')
        self.provider.command.assert_not_awaited()
        self.assertEqual(self.engine.memory['lights'],{})

    async def test_shutter_macros_use_absolute_direction_not_toggle(self):
        await self.run_scene('shutters-up')
        self.provider.shutters.press.assert_awaited_once_with(self.home.devices['blind'],'up',toggle=False)

    async def test_unsupported_groups_and_expired_previews_are_rejected(self):
        for scene,groups in [('leave',['boilers']),('leave',[]),('lights-off',['climate']),('evil',None)]:
            with self.assertRaises(ValueError):self.engine.preview(scene,groups)
        p=self.engine.preview('lights-off');self.engine.previews[p['token']]['expires']=0
        with self.assertRaises(ValueError):self.engine.start(p['token'])

    async def test_restart_marks_running_jobs_interrupted_never_replays_commands(self):
        write_json(self.engine.jobs_path,[{'id':'previous','status':'running','results':[]}])
        second=Scenes(self.home,self.provider)
        self.assertEqual(second.snapshot()['jobs'][0]['status'],'interrupted')
        self.provider.command.assert_not_awaited()

    async def test_stop_cancels_running_job_and_requests_shutter_stop(self):
        started=asyncio.Event()
        async def long_command(*args):
            started.set();await asyncio.Event().wait()
        self.provider.command.side_effect=long_command
        p=self.engine.preview('leave');self.engine.start(p['token'])
        await started.wait()
        results=await self.engine.stop_shutters()
        self.assertTrue(results[0]['confirmed'])
        self.assertEqual(self.engine.jobs[-1]['status'],'interrupted')
        self.provider.shutters.press.assert_awaited_once_with(self.home.devices['blind'],'stop',toggle=False)


class SceneApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_confirmation_auth_and_update_readiness(self):
        from aiohttp.test_utils import TestClient,TestServer
        from casa_control.server import create_app,SCENES
        with tempfile.TemporaryDirectory() as tmp:
            home=Home(Path(tmp))
            home.add({'id':'light','name':'Light','room':'soggiorno','kind':'light','brand':'BTicino','serial':'s'})
            home.update('light',{'on':True})
            app=create_app(home,live=False)
            gate=asyncio.Event();started=asyncio.Event()
            async def command(*args):started.set();await gate.wait()
            fake=Mock(command=AsyncMock(side_effect=command))
            app[SCENES].providers=fake
            async with TestClient(TestServer(app)) as client:
                state=await(await client.get('/api/state')).json();headers={'X-Casa-Token':state['token']}
                self.assertEqual((await client.post('/api/scenes/start',json={'token':'invented'})).status,403)
                p=await(await client.post('/api/scenes/preview',json={'scene':'lights-off'},headers=headers)).json()
                fake.command.assert_not_awaited()
                response=await client.post('/api/scenes/start',json={'token':p['token']},headers=headers)
                self.assertEqual(response.status,202)
                await started.wait()
                self.assertFalse((await(await client.get('/api/update-readiness')).json())['ready'])
                response=await client.post('/api/devices/light/command',json={'action':'on','value':False},headers=headers)
                self.assertEqual(response.status,409)
                gate.set();await app[SCENES].task

    async def test_history_api_filter_and_csv(self):
        from aiohttp.test_utils import TestClient,TestServer
        from casa_control.server import create_app
        with tempfile.TemporaryDirectory() as tmp:
            async with TestClient(TestServer(create_app(Home(Path(tmp)),live=False))) as client:
                response=await client.get('/api/energy/history?year=2026&month=6&zone=2&compare=2025')
                self.assertEqual(response.status,200)
                data=await response.json()
                self.assertIsNone(data['total_kwh'])
                self.assertEqual(len(data['months']),12)
                self.assertEqual((await client.get('/api/energy/history?year=2026&zone=evil')).status,400)
                response=await client.get('/api/energy/export.csv?year=2026&month=6&zone=2')
                self.assertEqual(response.status,200)
                self.assertIn('2026;6;2;;',await response.text())
