import copy
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
import asyncio

from casa_control.plug_schedule import DAYS, plug_schedule


class PlugScheduleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.plug = dict(brand='Shelly', kind='socket', serial='abc', model='Shelly Plug M Gen3')
        self.p = MagicMock()
        self.p.verify_shelly_switch = AsyncMock(return_value='192.168.1.2')
        self.p.submeter_hosts = {'abc': '192.168.1.2'}
        self.p.submeter_locks = {'abc': asyncio.Lock()}
        self.raw = {'rev': 2, 'jobs': [
            dict(id=i, enable=True, timespec=f'0 0 {h} * * {DAYS}',
                 calls=[{'method': 'Switch.Set', 'params': {'id': 0, 'on': on}}])
            for i,h,on in [(1,17,True),(2,7,False)]]}
        self.change = dict(start='16:35', end='06:47', enabled=True, rev=2)
        self.fail = None
        self.timeout = None
        async def rpc(response):
            if response is self.p.session.get.return_value.__aenter__.return_value:
                return copy.deepcopy(self.raw)
            call = self.p.session.post.call_args
            self.assertEqual(call.args[0], 'http://192.168.1.2/rpc/Schedule.Update')
            job = call.kwargs['json']
            if job['id'] == self.fail:
                raise TimeoutError()
            self.raw['jobs'][job['id']-1] = copy.deepcopy(job)
            self.raw['rev'] += 1
            if job['id'] == self.timeout:
                raise TimeoutError()
            return {'rev': self.raw['rev']}
        mock = patch('casa_control.plug_schedule.bounded_json', side_effect=rpc)
        mock.start()
        self.addCleanup(mock.stop)

    async def test_daily_overnight_and_pause(self):
        state = await plug_schedule(self.p, self.plug)
        self.assertEqual((state['start'],state['end']),('17:00','07:00'))
        self.p.session.post.assert_not_called()
        result = await plug_schedule(self.p, self.plug, self.change)
        self.assertEqual(result, dict(self.change, rev=4, mixed=False))
        result = await plug_schedule(self.p, self.plug, dict(self.change, enabled=False, rev=4))
        self.assertFalse(result['enabled'])
        self.assertTrue(all(not j['enable'] for j in self.raw['jobs']))
        self.assertEqual(self.p.session.post.call_count,4)

    async def test_reject_stale_invalid_and_other_devices(self):
        for bad in [dict(rev=1),dict(enabled=1),dict(end='24:00'),dict(start='06:47'),dict(extra=1)]:
            with self.assertRaises(ValueError):
                await plug_schedule(self.p, self.plug, dict(self.change, **bad))
        with self.assertRaises(ValueError):
            await plug_schedule(self.p, dict(self.plug,kind='submeter'), self.change)
        self.raw['jobs'][0]['calls'][0]['params']['toggle_after']=120
        with self.assertRaises(ValueError):
            await plug_schedule(self.p, self.plug, self.change)
        self.p.session.post.assert_not_called()

    async def test_partial_write_restores_first_job_and_timeout_is_not_replayed(self):
        before = copy.deepcopy(self.raw['jobs'])
        self.fail = 1
        with self.assertRaisesRegex(ValueError, 'precedenti'):
            await plug_schedule(self.p, self.plug, self.change)
        self.assertEqual(before, self.raw['jobs'])
        self.assertEqual(self.p.session.post.call_count,3)
        self.fail = None
        self.timeout = 1
        change = dict(self.change, rev=self.raw['rev'], end='07:00')
        self.assertEqual((await plug_schedule(self.p,self.plug,change))['start'],'16:35')
        self.assertEqual(self.p.session.post.call_count,4)
