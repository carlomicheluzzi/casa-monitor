"""Two-button shutter commands. No writes occur during construction or polling."""
import asyncio
import time

from .model import number


def direction(raw, config):
    states = {s.get('outlet'): s.get('switch') for s in raw.get('switches', []) if isinstance(s, dict)}
    up, down = states.get(config['up']), states.get(config['down'])
    if up not in ('on', 'off') or down not in ('on', 'off'):
        return 'unknown'
    if up == down == 'on':
        return 'conflict'
    return 'up' if up == 'on' else 'down' if down == 'on' else 'stopped'


class Shutters:
    MAX_RUN_SECONDS = 90
    BREAK_SECONDS = .6

    def __init__(self, providers):
        self.p = providers
        self.timers = {}

    async def read_fresh(self, d, since, expected=None):
        from .lan import read_sonoff, refresh_sonoff
        async def receive():
            while True:
                await refresh_sonoff(force_wire=True)
                result = await read_sonoff(self.p.son_keys[d['serial']], self.p.son_module.decrypt, force_wire=True)
                receipt = result.get('received_at')
                if number(receipt) and receipt >= since:
                    from .adapters import lan_address
                    host = next((a for a in result.get('addresses', []) if ':' not in a), '')
                    self.p.son_endpoints[d['serial']] = lan_address(host)
                    raw = result.get('state', {})
                    motion = direction(raw, self.p.home.shutter_config(d))
                    if expected is None or motion == expected:
                        self.p.son_update(d['serial'], raw)
                        self.p.son_sequences[d['serial']] = result.get('sequence')
                        self.p.son_receipts[d['serial']] = receipt
                        return motion
                await asyncio.sleep(.15)
        return await asyncio.wait_for(receive(), 5)

    async def write(self, d, target):
        config = self.p.home.shutter_config(d)
        switches = [{'outlet': config[key], 'switch': 'on' if target == key else 'off'} for key in ('up', 'down')]
        since = time.monotonic()
        response, direct = await self.p.son_request(self.p.son_keys[d['serial']], 'switches',
                                                 {'switches': switches}, self.p.son_endpoints[d['serial']])
        if response.get('error') != 0:
            raise ValueError('Comando tapparella rifiutato')
        expected = target or 'stopped'
        if isinstance(direct, dict) and direction(direct, config) == expected:
            self.p.son_update(d['serial'], direct)
        else:
            await self.read_fresh(d, since, expected)

    def cancel_timer(self, did):
        timer = self.timers.pop(did, None)
        if timer and timer is not asyncio.current_task():
            timer.cancel()

    async def best_effort_stop(self, d):
        config = self.p.home.shutter_config(d)
        try:
            await asyncio.wait_for(self.p.son_request(self.p.son_keys[d['serial']], 'switches',
                {'switches': [{'outlet': config[key], 'switch': 'off'} for key in ('up', 'down')]},
                self.p.son_endpoints[d['serial']]), 3)
        except Exception:
            pass

    def arm_timer(self, d):
        self.cancel_timer(d['id'])
        async def expire():
            try:
                await asyncio.sleep(self.MAX_RUN_SECONDS)
                async with self.p.son_locks.setdefault(d['serial'], asyncio.Lock()):
                    await self.write(d, None)
                    self.p.home.log(d['name'], 'Arresto automatico', True)
            except asyncio.CancelledError:
                raise
            except Exception:
                await self.best_effort_stop(d)
                self.p.home.fail(d['id'], 'Arresto automatico non confermato')
            finally:
                if self.timers.get(d['id']) is asyncio.current_task():
                    self.timers.pop(d['id'], None)
        self.timers[d['id']] = asyncio.create_task(expire())

    async def press(self, d, value, toggle=True):
        if value not in ('up', 'down', 'stop') or not self.p.home.shutter_config(d):
            raise ValueError('Tapparella non configurata')
        async with self.p.son_locks.setdefault(d['serial'], asyncio.Lock()):
            try:
                if value == 'stop':
                    if d['serial'] not in self.p.son_endpoints:
                        await self.read_fresh(d, time.monotonic())
                    await self.write(d, None)
                    self.cancel_timer(d['id'])
                    return
                motion = await self.read_fresh(d, time.monotonic())
                if motion == value and not toggle:
                    return  # A whole-home direction is idempotent, not a second tap.
                # The same button stops; unknown/conflicting relays only stop.
                stop_only = motion in (value, 'unknown', 'conflict')
                await self.write(d, None)
                self.cancel_timer(d['id'])
                if stop_only:
                    if not toggle and motion in ('unknown','conflict'):
                        raise ValueError('Arresto richiesto: direzione non verificata')
                    return
                # Never energize the opposite direction without confirmed OFF.
                await asyncio.sleep(self.BREAK_SECONDS)
                self.arm_timer(d)
                await self.write(d, value)
            except Exception:
                await self.best_effort_stop(d)
                self.p.home.fail(d['id'], 'Comando tapparella non confermato; arresto richiesto')
                raise

    async def close(self):
        active = list(self.timers)
        tasks = list(self.timers.values())
        for did in active:
            self.cancel_timer(did)
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*(self.best_effort_stop(self.p.home.devices[did]) for did in active))
