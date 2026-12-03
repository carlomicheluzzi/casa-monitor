import json
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import unittest
from casa_control.insights import Insights, departure, validate, ROME
from casa_control.model import Home


class InsightTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.home=Home(Path(self.tmp.name));self.i=Insights(self.home)
        self.now=datetime(2026,12,3,14,0,tzinfo=ROME).timestamp()
    def tearDown(self):self.home.history.close();self.tmp.cleanup()
    def state(self,power=50,valid=True):
        return {'devices':[{'id':f'{z}-{n}','kind':'meter','zone':z,'available':valid,'state':{'power_w':power}} for z in (1,2) for n in (1,2)]}
    def training(self,days=5,samples=60):
        for day in range(1,days+1):
            at=int((self.now-day*86400)//60)
            self.i.db.executemany('INSERT INTO energy_observations_v1 VALUES (?,?,?)',[(at+m,z,100) for m in range(samples) for z in (1,2)])
        self.i.db.commit()
    def test_cold_start_and_partial_hours_do_not_invent_baseline(self):
        self.training(samples=40);self.i.observe(self.state(2000),self.now)
        self.assertEqual(self.i.states[0]['status'],'learning');self.assertIsNone(self.i.states[0]['baseline_w'])
        self.assertEqual(self.i.snapshot()['alerts'],[])
    def test_only_prior_days_train_current_hour_and_sustained_alert_deduplicates(self):
        self.training()
        for minute in range(20):self.i.observe(self.state(500),self.now+minute*60)
        alerts=self.i.snapshot()['alerts'];self.assertEqual(len(alerts),2)
        self.assertEqual(alerts[0]['baseline_w'],100);self.assertEqual(alerts[0]['threshold_w'],400)
        self.assertEqual(self.i.states[0]['reference_days'],5)
    def test_missing_samples_reset_duration_and_never_clear_open_alert_as_zero(self):
        self.training()
        for minute in range(14):self.i.observe(self.state(500),self.now+minute*60)
        self.i.observe(self.state(valid=False),self.now+14*60)
        self.i.observe(self.state(500),self.now+15*60)
        self.assertEqual(self.i.snapshot()['alerts'],[])
        for minute in range(16,32):self.i.observe(self.state(500),self.now+minute*60)
        self.i.observe(self.state(valid=False),self.now+32*60)
        self.assertEqual(len(self.i.snapshot()['alerts']),2)
        self.assertTrue(all(a['cleared_at'] is None for a in self.i.snapshot()['alerts']))
        self.i.observe(self.state(50),self.now+33*60)
        self.assertTrue(all(a['cleared_at'] for a in self.i.snapshot()['alerts']))
    def test_restart_and_clock_gap_do_not_count_unobserved_minutes(self):
        self.training();self.i.observe(self.state(500),self.now)
        self.i.observe(self.state(500),self.now+20*60)
        self.assertEqual(self.i.snapshot()['alerts'],[])
        replacement=Insights(self.home);replacement.observe(self.state(500),self.now+21*60)
        self.assertEqual(replacement.snapshot()['alerts'],[])
    def test_invalid_fresh_meter_values_are_not_samples(self):
        self.i.observe(self.state(float('nan')),self.now)
        self.assertEqual(self.i.db.execute('SELECT count(*) FROM energy_observations_v1').fetchone()[0],0)
        self.assertEqual(self.i.states[0]['status'],'unknown')
    def test_settings_are_separate_and_do_not_break_old_app_rollback(self):
        self.i.configure({'extra_w':450,'enabled':False})
        self.assertFalse((self.home.data/'settings.json').exists())
        self.assertEqual(Insights(self.home).settings['extra_w'],450)
        for v in ({'enabled':1},{'ratio':float('nan')},{'duration_minutes':5.5},{'night_mode':True}):
            with self.assertRaises(ValueError):validate(v)
    def test_departure_is_read_only_and_shutter_stopped_never_means_closed(self):
        def d(kind,state,available=True,brand='Sonoff'):
            return dict(id=kind,name=kind,room='soggiorno',kind=kind,state=state,available=available,brand=brand)
        s={'devices':[d('light',{'on':True}),d('dimmer',{'on':False},False),d('blind',{'active_direction':'stopped'}),d('thermostat',{'setpoint_c':21,'mode':'heat'},brand='Tado')]}
        before=json.dumps(s);r=departure(s,{'jobs':[{'scene':'leave','at':1,'results':[{'id':'x','name':'x','status':'unconfirmed'}]}]})
        self.assertEqual(json.dumps(s),before);self.assertEqual(r['lights'][1]['status'],'unknown')
        self.assertFalse(r['shutters'][0]['position_known']);self.assertEqual(r['shutters'][0]['status'],'stopped')
        self.assertEqual(r['climate'][0]['status'],'heat');self.assertEqual(len(r['unconfirmed']),1)
    def test_expired_current_reading_is_unknown_even_with_cached_minute(self):
        self.training();self.i.observe(self.state(),self.now)
        result=self.i.snapshot(self.state(valid=False))
        self.assertEqual(result['zones'][0]['status'],'unknown');self.assertIsNone(result['zones'][0]['watts'])


class InsightApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_preferences_auth_and_private_operational_status(self):
        from aiohttp.test_utils import TestClient,TestServer
        from casa_control.server import create_app
        with tempfile.TemporaryDirectory() as tmp:
            home=Home(Path(tmp))
            (home.data/'backup-status.json').write_text(json.dumps({'enabled':True,'last_mac_copy_at':1,'recipient':'secret-recipient','password':'private'}))
            async with TestClient(TestServer(create_app(home,live=False))) as client:
                state=await(await client.get('/api/state')).json();token=state['token']
                self.assertNotIn('recipient',state['maintenance']['backup']);self.assertNotIn('password',state['maintenance']['backup'])
                r=await client.post('/api/insights/settings',json={'extra_w':600});self.assertEqual(r.status,403)
                r=await client.post('/api/insights/settings',json={'extra_w':600},headers={'X-Casa-Token':token});self.assertEqual(r.status,200)
                r=await client.post('/api/insights/settings',json={'night_mode':True},headers={'X-Casa-Token':token});self.assertEqual(r.status,400)
                self.assertFalse((home.data/'settings.json').exists())
                self.assertEqual(json.loads((home.data/'insights-settings.json').read_text())['extra_w'],600)
