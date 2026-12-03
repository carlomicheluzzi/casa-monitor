"""Moon reference dates, forecast validation and cache failures; no Internet I/O."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from casa_control.moon import phase
from casa_control.weather import Weather, normalize, ROME, URL


def fixture():
    return {'timezone':'Europe/Rome',
            'current_units':{'temperature_2m':'°C','wind_speed_10m':'km/h','relative_humidity_2m':'%'},
            'daily_units':{'temperature_2m_max':'°C','temperature_2m_min':'°C','precipitation_probability_max':'%'},
            'current':{'time':'2026-12-03T12:00','temperature_2m':-1,'relative_humidity_2m':76,
                       'wind_speed_10m':4,'is_day':1,'weather_code':0},
            'daily':{'time':['2026-12-03','2026-12-04','2026-12-05','2026-12-06'],
                     'temperature_2m_min':[-7,-4,-1,0],'temperature_2m_max':[8,7,5,4],
                     'weather_code':[0,2,61,71],'precipitation_probability_max':[0,15,70,80]}}


AT=datetime(2026,12,3,12,tzinfo=ROME).timestamp()


class MoonTests(unittest.TestCase):
    def test_nasa_2026_reference_phases(self):
        # NASA GSFC: eclipse.gsfc.nasa.gov/phase/phases2001.html, dates in UT.
        for day,target,tolerance in [('2026-12-09T00:52:00',0,.015),('2026-12-17T05:43:00',.5,.04),
                                     ('2026-12-24T01:28:00',1,.015),('2026-12-30T18:59:00',.5,.04)]:
            at=datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
            with self.subTest(day=day):self.assertAlmostEqual(phase(at)['fraction'],target,delta=tolerance)

    def test_waxing_and_waning_and_no_network_needed(self):
        before=phase(datetime(2026,12,14,tzinfo=timezone.utc).timestamp())
        after=phase(datetime(2026,12,28,tzinfo=timezone.utc).timestamp())
        self.assertTrue(before['waxing']);self.assertFalse(after['waxing'])
        self.assertIn('crescente',before['name']);self.assertIn('calante',after['name'])
        self.assertTrue(after['approximate'])


class ValidationTests(unittest.TestCase):
    def test_negative_temperature_zero_probability_and_rome_time_are_preserved(self):
        value=normalize(fixture())
        self.assertEqual(value['current']['temperature_c'],-1)
        self.assertEqual(value['current']['at'],AT)
        self.assertEqual(value['days'][0]['rain_percent'],0)
        self.assertEqual(value['days'][2]['icon'],'rain')
        self.assertEqual(value['days'][3]['icon'],'snow')

    def test_bad_units_arrays_ranges_and_unknown_codes_rejected(self):
        variants=[]
        for group,key,value in [('current_units','temperature_2m','°F'),('current','temperature_2m',True),
                                ('current','weather_code',999),('current','relative_humidity_2m',101),
                                ('current','temperature_2m',float('nan')),('current','wind_speed_10m',-2),
                                ('daily','temperature_2m_max',[8]),('daily','temperature_2m_min',[20,-4,-1,0]),
                                ('daily','time',['2026-12-03']*4)]:
            f=fixture();f[group][key]=value;variants.append(f)
        for f in variants:
            with self.subTest(f=f),self.assertRaises((ValueError,TypeError)):normalize(f)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)
        self.weather=Weather(self.path)

    def tearDown(self):self.tmp.cleanup()

    def populate(self,at=AT):
        self.weather.data=normalize(fixture());self.weather.fetched_at=at

    def test_missing_data_has_no_fake_temperature_but_moon_is_present(self):
        value=self.weather.snapshot(AT)
        self.assertEqual(value['weather']['status'],'waiting')
        self.assertIsNone(value['weather']['current'])
        self.assertIsInstance(value['moon']['illumination_percent'],int)

    def test_fresh_cached_and_expired_states(self):
        self.populate()
        self.assertEqual(self.weather.snapshot(AT+60)['weather']['status'],'fresh')
        self.weather.failed=True
        self.assertEqual(self.weather.snapshot(AT+60)['weather']['status'],'cached')
        self.assertEqual(self.weather.snapshot(AT+60)['weather']['current']['temperature_c'],-1)
        self.assertIsNone(self.weather.snapshot(AT+8000)['weather']['current'])
        expired=self.weather.snapshot(AT+86401)['weather']
        self.assertEqual(expired['status'],'unavailable')
        self.assertEqual(expired['forecast'],[])

    def test_saved_forecasts_roll_to_next_rome_day_without_relabeling_yesterday(self):
        self.populate(AT+7*3600)
        value=self.weather.snapshot(AT+13*3600)['weather']
        self.assertEqual(value['today']['date'],'2026-12-04')
        self.assertEqual(value['forecast'][0]['date'],'2026-12-05')
        self.assertIsNone(value['current'])

    def test_restart_loads_valid_cache_and_ignores_corrupt_cache(self):
        path=self.path/'weather-cache.json'
        path.write_text(json.dumps({'schema':1,'fetched_at':AT,'raw':fixture()}))
        self.assertEqual(Weather(self.path).snapshot(AT+60)['weather']['status'],'fresh')
        for data in ['null','[]','{','{"schema":1,"fetched_at":1,"raw":{}}']:
            path.write_text(data)
            self.assertIsNone(Weather(self.path).snapshot(AT)['weather']['current'])

    def test_future_clock_cache_is_not_presented_as_live_weather(self):
        self.populate(AT+600)
        self.assertIsNone(self.weather.snapshot(AT)['weather']['current'])


class Response:
    def __init__(self,body,status=200,chunk_size=200):
        self.body,self.status,self.chunk_size=body,status,chunk_size
        self.content=self
    async def read(self,limit):
        chunk,self.body=self.body[:self.chunk_size],self.body[self.chunk_size:]
        return chunk
    async def __aenter__(self):return self
    async def __aexit__(self,*args):pass


class RefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_source_chunked_reply_saved_and_restored_without_extra_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            weather=Weather(Path(tmp));source=fixture();source['untrusted_field']='<script>never exposed</script>'
            session=Mock(get=Mock(return_value=Response(json.dumps(source).encode())))
            with patch('casa_control.weather.time.time',return_value=AT):
                self.assertTrue(await weather.refresh(session))
            session.get.assert_called_once_with(URL,allow_redirects=False)
            result=Weather(Path(tmp)).snapshot(AT+60)
            self.assertNotIn('untrusted_field',json.dumps(result))
            self.assertEqual(result['weather']['current']['temperature_c'],-1)

    async def test_errors_and_oversize_responses_do_not_replace_last_good_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            weather=Weather(Path(tmp));weather.data=normalize(fixture());weather.fetched_at=AT
            for body,status in [(b'{}',503),(b'{broken',200),(b'x'*128001,200)]:
                session=Mock(get=Mock(return_value=Response(body,status,chunk_size=16384)))
                self.assertFalse(await weather.refresh(session))
                self.assertEqual(weather.fetched_at,AT)
                self.assertEqual(weather.snapshot(AT+60)['weather']['status'],'cached')

    async def test_state_api_exposes_moon_with_no_weather_network_or_device_commands(self):
        from aiohttp.test_utils import TestClient,TestServer
        from casa_control.model import Home
        from casa_control.server import create_app
        with tempfile.TemporaryDirectory() as tmp:
            async with TestClient(TestServer(create_app(Home(Path(tmp)),live=False))) as client:
                data=await(await client.get('/api/state')).json()
                self.assertEqual(data['ambient']['city'],'Bolzano')
                self.assertEqual(data['ambient']['weather']['status'],'waiting')
                self.assertIn('phase',data['ambient']['moon'])


if __name__=='__main__':unittest.main()
