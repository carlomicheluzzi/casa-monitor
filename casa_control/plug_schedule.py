"""Edit an existing daily Shelly Plug pair. Never create jobs or operate the relay."""
import re

import aiohttp

from .adapters import bounded_json
from .model import validate_standby_schedule

DAYS = 'SUN,MON,TUE,WED,THU,FRI,SAT'
UNSUPPORTED = 'Controlla le regole nell’app Shelly. Servono una sola accensione e un solo spegnimento giornalieri.'
UNCERTAIN = 'Salvataggio non confermato. Rileggi gli orari sulla presa prima di riprovare.'


def daily_pair(raw):
    """Recognize only a simple, unambiguous pair for output 0."""
    jobs = raw.get('jobs') if isinstance(raw, dict) else None
    if not isinstance(jobs, list) or len(jobs) != 2 or type(raw.get('rev')) is not int:
        raise ValueError(UNSUPPORTED)
    pair = {}
    for job in jobs:
        if (not isinstance(job, dict) or type(job.get('id')) is not int or
                type(job.get('enable')) is not bool or not isinstance(job.get('timespec'), str)):
            raise ValueError(UNSUPPORTED)
        match = re.fullmatch(r'0 ([0-5]?[0-9]) ([01]?[0-9]|2[0-3]) [*] [*] (?:[*]|' + DAYS + ')', job['timespec'])
        if not match:
            raise ValueError(UNSUPPORTED)
        for key, on in [('start', True), ('end', False)]:
            if job.get('calls') == [{'method': 'Switch.Set', 'params': {'id': 0, 'on': on}}]:
                if job['calls'][0]['params']['on'] is not on:
                    raise ValueError(UNSUPPORTED)
                pair[key] = job
                break
    if len(pair) != 2 or pair['start']['id'] == pair['end']['id']:
        raise ValueError(UNSUPPORTED)
    return pair


def summary(pair, revision):
    def hour(job):
        _, minute, hour, *_ = job['timespec'].split()
        return f'{int(hour):02}:{int(minute):02}'
    start, end = pair['start'], pair['end']
    return dict(start=hour(start), end=hour(end), rev=revision, enabled=start['enable'] and end['enable'],
                mixed=start['enable'] != end['enable'])


def changed_job(job, value, enabled):
    hour, minute = map(int, value.split(':'))
    return dict(id=job['id'], enable=enabled, calls=job['calls'],
                timespec=f"0 {minute} {hour} * * {job['timespec'].split()[-1]}")


async def plug_schedule(providers, device, change=None):
    if (not device or device.get('kind') != 'socket' or device.get('brand') != 'Shelly'
            or device.get('model') != 'Shelly Plug M Gen3' or device['serial'] not in providers.submeter_hosts):
        raise ValueError('Presa non configurata')
    if change is not None:
        if (not isinstance(change, dict) or set(change) != {'start', 'end', 'enabled', 'rev'}
                or type(change['rev']) is not int or type(change['enabled']) is not bool):
            raise ValueError('Programmazione non valida')
        validate_standby_schedule({k: change[k] for k in ('start', 'end')})
    serial = device['serial']
    async with providers.submeter_locks[serial]:
        host = await providers.verify_shelly_switch(device, providers.submeter_hosts[serial])
        base = f'http://{host}/rpc/Schedule.'

        async def read():
            async with providers.session.get(base+'List', allow_redirects=False) as response:
                raw = await bounded_json(response)
            return daily_pair(raw), raw['rev']

        async def update(job):
            async with providers.session.post(base+'Update', allow_redirects=False, json=job) as response:
                return await bounded_json(response)

        current, rev = await read()
        if change is None:
            return summary(current, rev)
        if rev != change['rev']:
            raise ValueError('Gli orari sono cambiati. Riapri la programmazione.')
        target = {key: changed_job(job, change[key], change['enabled']) for key, job in current.items()}
        # Change the off rule first, except when switching off the schedule.
        order = ('end', 'start') if change['enabled'] else ('start', 'end')
        changed = [key for key in order if target[key] != current[key]]
        if not changed:
            return summary(current, rev)
        errors = (aiohttp.ClientError, OSError, ValueError)
        for key in changed:
            try:
                result = await update(target[key])
                if not isinstance(result, dict) or result.get('rev') != rev + 1:
                    break
                rev += 1
            except errors:
                break  # A timeout may mean the write succeeded. Never replay it.
        try:
            actual, revision = await read()
            if actual == target:
                return summary(actual, revision)
            # Restore the first change only when the exact intermediate pair remains.
            first = changed[0]
            if (len(changed) == 2 and revision == change['rev'] + 1
                    and actual == {**current, first: target[first]}):
                await update(current[first])
                actual, _ = await read()
        except errors:
            raise ValueError(UNCERTAIN) from None
        if actual == current:
            raise ValueError('Salvataggio non riuscito. Gli orari precedenti sono confermati.')
        raise ValueError(UNCERTAIN)
