"""Read-only departure review and conservative, zone-level energy observations."""
from datetime import datetime
import statistics
import time
from zoneinfo import ZoneInfo
from .model import number, read_json, write_json

ROME = ZoneInfo('Europe/Rome')
DEFAULTS = {'enabled': True, 'ratio': 2.5, 'extra_w': 300, 'duration_minutes': 15}


def validate(value):
    if not isinstance(value, dict) or set(value)-set(DEFAULTS):
        raise ValueError('Impostazioni avvisi non valide')
    result = dict(DEFAULTS, **value)
    if type(result['enabled']) is not bool:
        raise ValueError('Interruttore avvisi non valido')
    for key, lo, hi in [('ratio',1.5,10),('extra_w',100,5000),('duration_minutes',5,120)]:
        if not number(result[key]) or not lo <= result[key] <= hi:
            raise ValueError('Soglia avvisi non valida')
    if int(result['duration_minutes']) != result['duration_minutes']:
        raise ValueError('Durata avvisi non valida')
    return result


def departure(snapshot, scenes):
    """Never infer a physical shutter position from relay state."""
    groups = {'lights': [], 'climate': [], 'shutters': []}
    for d in snapshot['devices']:
        kind, state = d['kind'], d['state']
        base = {k:d[k] for k in ('id','name','room')}
        known = d['available']
        if kind in ('light','dimmer'):
            status = 'unknown' if not known or type(state.get('on')) is not bool else 'on' if state['on'] else 'off'
            groups['lights'].append(dict(base,status=status))
        elif d['brand']=='Tado' and kind in ('thermostat','sensor'):
            mode, target = state.get('mode'), state.get('setpoint_c')
            status = ('unknown' if not known or mode not in ('heat','off') or not number(target) else
                      'off' if mode=='off' else 'frost' if target==5 else 'heat')
            groups['climate'].append(dict(base,status=status,target_c=target if status!='unknown' else None))
        elif kind=='blind':
            direction = state.get('active_direction')
            status = direction if known and direction in ('stopped','up','down') else 'unknown'
            groups['shutters'].append(dict(base,status=status,position_known=False))
    last = next((j for j in scenes.get('jobs',[]) if j.get('scene')=='leave'), None)
    unresolved = [dict(id=r['id'], name=r['name'], status=r['status'], message=r.get('message'))
                  for r in (last or {}).get('results',[]) if r.get('status')!='confirmed']
    return dict(**groups, unconfirmed=unresolved, last_leave_at=(last or {}).get('at'),
                active=bool(scenes.get('active') or scenes.get('stopping')), boilers_configured=False)


class Insights:
    """Sample once/minute, compare preceding days at the same local hour.

    Never turn gaps into zero or use the current day to train its own threshold.
    Alerts need >=5 distinct reference dates and sustained complete readings.
    Tables are additive so code rollback can keep the same SQLite database.
    """
    def __init__(self, home):
        self.home, self.db = home, home.history
        self.path = home.data/'insights-settings.json'
        try: self.settings = validate(read_json(self.path, {}))
        except ValueError: self.settings = dict(DEFAULTS)
        self.db.execute('CREATE TABLE IF NOT EXISTS energy_observations_v1 (minute INTEGER, zone INTEGER, watts REAL, PRIMARY KEY(minute,zone))')
        self.db.execute('CREATE TABLE IF NOT EXISTS energy_alerts_v1 (id INTEGER PRIMARY KEY, at REAL, zone INTEGER, watts REAL, baseline_w REAL, threshold_w REAL, cleared_at REAL)')
        self.db.commit()
        self.since = {}
        self.last = None
        self.states = []

    def configure(self, value):
        result = validate(dict(self.settings, **value))
        write_json(self.path, result)
        self.settings = result
        self.since.clear()
        self.last = None

    def observe(self, snapshot, now=None):
        now = time.time() if now is None else now
        minute = int(now//60)
        if self.last == minute: return
        gap = self.last is None or minute != self.last+1
        self.last = minute
        if gap: self.since.clear()
        local = datetime.fromtimestamp(now, ROME)
        self.states = []
        for zone in (1,2):
            meters = [d for d in snapshot['devices'] if d['kind']=='meter' and d.get('zone')==zone]
            valid = len(meters)==2 and all(d['available'] and number(d['state'].get('power_w')) for d in meters)
            watts = sum(d['state']['power_w'] for d in meters) if valid else None
            if watts is not None:
                self.db.execute('INSERT OR IGNORE INTO energy_observations_v1 VALUES (?,?,?)',(minute,zone,watts))
            # Bound the rolling learning set; monthly kWh history is untouched.
            rows = self.db.execute('SELECT minute, watts FROM energy_observations_v1 WHERE zone=? AND minute>=? AND minute<?',
                (zone,minute-28*1440,minute)).fetchall()
            by_day = {}
            for m,w in rows:
                d = datetime.fromtimestamp(m*60, ROME)
                if d.date()<local.date() and d.hour==local.hour:
                    by_day.setdefault(d.date(),[]).append(w)
            # At least 45 minute samples in an hour before that day can train.
            days = [statistics.median(ws) for ws in by_day.values() if len(ws)>=45]
            baseline = statistics.median(days) if len(days)>=5 else None
            threshold = max(baseline*self.settings['ratio'], baseline+self.settings['extra_w']) if baseline is not None else None
            over = self.settings['enabled'] and watts is not None and threshold is not None and watts>threshold
            if over:
                self.since.setdefault(zone,minute)
            else:
                self.since.pop(zone,None)
            sustained = over and minute-self.since[zone]>=self.settings['duration_minutes']
            active = self.db.execute('SELECT id FROM energy_alerts_v1 WHERE zone=? AND cleared_at IS NULL ORDER BY id DESC LIMIT 1',(zone,)).fetchone()
            # A gap is unknown: preserve the last open alert until a good low reading.
            if active and watts is not None and (not self.settings['enabled'] or threshold is not None and watts<=threshold):
                self.db.execute('UPDATE energy_alerts_v1 SET cleared_at=? WHERE id=?',(now,active[0]))
                active = None
            if sustained and not active:
                self.db.execute('INSERT INTO energy_alerts_v1(at,zone,watts,baseline_w,threshold_w) VALUES (?,?,?,?,?)',(now,zone,watts,baseline,threshold))
                active = True
            self.states.append(dict(zone=zone,watts=watts,baseline_w=baseline,threshold_w=threshold,reference_days=len(days),
                                    status='disabled' if not self.settings['enabled'] else 'unknown' if watts is None else 'alert' if active else 'learning' if baseline is None else 'observing' if over else 'normal'))
        self.db.execute('DELETE FROM energy_observations_v1 WHERE minute<?',(minute-29*1440,))
        self.db.commit()

    def snapshot(self, current=None):
        rows = self.db.execute('SELECT id,at,zone,watts,baseline_w,threshold_w,cleared_at FROM energy_alerts_v1 ORDER BY id DESC LIMIT 20').fetchall()
        keys = ('id','at','zone','watts','baseline_w','threshold_w','cleared_at')
        states=[dict(s) for s in self.states]
        if current is not None:
            for s in states:
                meters=[d for d in current['devices'] if d['kind']=='meter' and d.get('zone')==s['zone']]
                if len(meters)!=2 or not all(d['available'] and number(d['state'].get('power_w')) for d in meters):
                    s.update(watts=None,status='unknown' if self.settings['enabled'] else 'disabled')
                    self.since.pop(s['zone'],None)
        return {'settings':self.settings,'zones':states,'alerts':[dict(zip(keys,r)) for r in rows],
                'note':'Confronto con almeno 5 giorni alla stessa ora, con almeno 45 minuti validi per ora. Solo avvisi: nessun distacco automatico.'}
