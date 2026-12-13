from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from unittest.mock import AsyncMock

from casa_control.model import Home, read_json
from casa_control.morning_boilers import MorningBoilers, ROME


class MorningBoilerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.home = Home(private.name)
        self.addCleanup(self.home.history.close)
        for room in ('bagno-carlo', 'bagno-gloria', 'lavanderia'):
            self.home.add(dict(id=room, room=room, name=room, kind='submeter',
                               brand='Shelly', boiler_control=room != 'lavanderia'))
        self.switches = {room: {'output': False} for room in ('bagno-carlo', 'bagno-gloria')}
        self.writes = []
        self.providers = AsyncMock()
        self.providers.set_boiler.side_effect = self.set_boiler
        self.routine = MorningBoilers(self.home, self.providers)
        self.now = datetime(2026, 12, 14, 5, tzinfo=ROME)
        self.energy = dict(complete=True, status='normal', total_w=300, limit_w=4500)
        self.home.energy = lambda: self.energy

    async def set_boiler(self, device, on, *, authorize):
        switch = self.switches[device['id']]
        if not authorize(switch):
            return False
        self.writes.append((device['id'], on))
        switch['output'] = on
        return True

    async def check(self, offset=0):
        await self.routine.check(self.now + timedelta(minutes=offset), lambda: False)

    async def test_only_one_write_per_check_and_manual_off_is_not_replayed(self):
        await self.check(-1)
        self.assertEqual(self.writes, [])
        await self.check()
        self.assertEqual(self.writes, [('bagno-carlo', True)])
        self.energy['total_w'] = 3000
        await self.check(1)
        self.assertEqual(len(self.writes), 1)
        self.energy['total_w'] = 1700
        self.switches['bagno-carlo']['output'] = False
        self.routine = MorningBoilers(self.home, self.providers)
        await self.check(2)
        self.assertEqual(self.writes, [('bagno-carlo', True), ('bagno-gloria', True)])

    async def test_waits_for_healthy_readings_existing_timer_and_shedding(self):
        self.switches['bagno-carlo']['tag'] = 'cc-1234'
        self.switches['bagno-gloria']['timer_started_at'] = 1
        await self.check()
        await self.check(29)
        self.energy['complete'] = False
        await self.check(30)
        self.assertEqual(self.writes, [])
        self.energy['complete'] = True
        await self.check(31)
        self.assertEqual(self.writes, [('bagno-carlo', True)])

    async def test_already_on_and_unconfirmed_are_not_repeated_after_restart(self):
        self.switches['bagno-carlo']['output'] = True

        async def unconfirmed(device, on, *, authorize):
            if await self.set_boiler(device, on, authorize=authorize):
                raise TimeoutError
            return False

        self.providers.set_boiler.side_effect = unconfirmed
        await self.check()
        journal = read_json(self.routine.path, {})
        self.assertEqual(journal['boilers']['bagno-carlo']['result'], 'already_on')
        self.assertEqual(journal['boilers']['bagno-gloria']['result'], 'unconfirmed')
        self.routine = MorningBoilers(self.home, self.providers)
        await self.check(1)
        self.assertEqual(self.writes, [('bagno-gloria', True)])

    async def test_uses_rome_time_in_summer(self):
        self.now = datetime(2027, 7, 1, 3, tzinfo=timezone.utc)
        await self.check()
        self.assertEqual(self.writes, [('bagno-carlo', True)])
