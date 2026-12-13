"""Daily recovery of the two household boilers on the Raspberry panel."""
import asyncio
from datetime import datetime
import time
from zoneinfo import ZoneInfo

import aiohttp

from .model import read_json, write_json


ROME = ZoneInfo('Europe/Rome')
# Rated input configured for both boilers on the energy monitor.
BOILER_WATTS = {'bagno-carlo': 1500, 'bagno-gloria': 1500}


class MorningBoilers:
    def __init__(self, home, providers):
        self.home = home
        self.providers = providers
        self.path = home.data / 'morning-boilers.json'

    async def run(self, occupied, inflight):
        while True:
            now = datetime.now(ROME)
            if now.hour == 5 and not (occupied() or inflight['count']):
                inflight['count'] += 1
                try:
                    await self.check(now, lambda: occupied() or inflight['count'] > 1)
                except OSError as exc:
                    print(f'Controllo boiler: errore di accesso al registro ({type(exc).__name__})', flush=True)
                finally:
                    inflight['count'] -= 1
            await asyncio.sleep(60)

    async def check(self, now, occupied):
        now = now.astimezone(ROME)
        if now.hour != 5:
            return
        day = now.date().isoformat()
        journal = read_json(self.path, {})
        if not isinstance(journal, dict) or journal.get('date') != day:
            journal = {'date': day, 'boilers': {}}
        records = journal['boilers']
        for device in self.home.devices.values():
            room = device['room']
            if not device.get('boiler_control') or room not in BOILER_WATTS:
                continue
            record = records.setdefault(device['id'], {})
            if record.get('result'):
                continue

            def authorize(switch):
                if switch['output']:
                    record['result'] = 'already_on'
                    write_json(self.path, journal)
                    return False
                if occupied() or switch.get('errors') or 'timer_started_at' in switch:
                    return False
                tag = switch.get('tag')
                if isinstance(tag, str) and tag.startswith('cc-'):
                    # The other monitor owns the first 30 minutes after a shed.
                    # The tag has no timestamp, so count from the first observation.
                    if record.get('hold_tag') != tag:
                        record.update(hold_tag=tag, first_seen_at=now.timestamp())
                        write_json(self.path, journal)
                    if now.timestamp() - record['first_seen_at'] < 30 * 60:
                        return False
                energy = self.home.energy()
                limit = energy['limit_w'] - self.home.settings['hysteresis_w']
                if not energy['complete'] or energy['status'] == 'alarm' or energy['total_w'] + BOILER_WATTS[room] > limit:
                    return False
                # Persist the attempt before sending: an unseen reply or a
                # restart must not replay a possibly applied command.
                record['result'] = 'unconfirmed'
                record['attempted_at'] = now.timestamp()
                write_json(self.path, journal)
                return True

            try:
                sent = await self.providers.set_boiler(device, True, authorize=authorize)
            except (aiohttp.ClientError, OSError, ValueError):
                if record.get('result') == 'unconfirmed':
                    self.home.log(device['name'], 'boiler-05:00', False)
                    return
                continue
            if sent:
                record['result'] = 'turned_on'
                self.home.log(device['name'], 'boiler-05:00', True)
                write_json(self.path, journal)
                # Let the regular meter poll see the new load before the next boiler.
                return
