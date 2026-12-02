"""Append-only meter readings and monthly counter differences, in Europe/Rome.

No integration of watts, invented past months or allocation of ambiguous gaps.
New tables leave the original seven-day power chart usable by older releases.
"""
import csv
from datetime import datetime
import io
import math
from zoneinfo import ZoneInfo

ROME = ZoneInfo('Europe/Rome')


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def month_at(at):
    return datetime.fromtimestamp(at, ROME).strftime('%Y-%m')


def bounds(year, month):
    start = datetime(year, month, 1, tzinfo=ROME).timestamp()
    end = datetime(year+1 if month == 12 else year, 1 if month == 12 else month+1, 1, tzinfo=ROME).timestamp()
    return start, end


class EnergyHistory:
    def __init__(self, connection):
        self.db = connection
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS energy_readings_v1 (
                meter TEXT, at REAL, zone INTEGER, counter_kwh REAL, uptime REAL,
                PRIMARY KEY(meter, at));
            CREATE INDEX IF NOT EXISTS energy_readings_time_v1 ON energy_readings_v1(at);
            CREATE TABLE IF NOT EXISTS energy_months_v1 (
                period TEXT, meter TEXT, zone INTEGER, kwh REAL DEFAULT 0,
                covered_s REAL DEFAULT 0, intervals INTEGER DEFAULT 0,
                PRIMARY KEY(period,meter));
            CREATE TABLE IF NOT EXISTS energy_gaps_v1 (
                meter TEXT, zone INTEGER, start REAL, end REAL, reason TEXT, kwh REAL);
            CREATE INDEX IF NOT EXISTS energy_gaps_time_v1 ON energy_gaps_v1(start,end);
        ''')
        self.last = {}
        for row in self.db.execute('SELECT r.meter,r.at,r.counter_kwh,r.uptime FROM energy_readings_v1 r JOIN (SELECT meter,MAX(at) AS at FROM energy_readings_v1 GROUP BY meter) x ON r.meter=x.meter AND r.at=x.at'):
            self.last[row[0]] = row[1:]

    def record(self, meters):
        """One observation per minute/channel. Shelly EM counters are already kWh."""
        changed = False
        for d in meters:
            at, counter = d.get('last_success'), d.get('state', {}).get('energy_kwh')
            uptime = d.get('state', {}).get('uptime_s')
            if not finite(at) or not finite(counter) or counter < 0 or d.get('zone') not in (1, 2):
                continue
            previous = self.last.get(d['id'])
            if previous and at-previous[0] < 60:
                continue  # Includes repeated cached timestamps and backwards clocks.
            zone, meter, period = d['zone'], d['id'], month_at(at)
            with self.db:
                self.db.execute('INSERT INTO energy_readings_v1 VALUES (?,?,?,?,?)', (meter, at, zone, counter, uptime))
                self.db.execute('INSERT OR IGNORE INTO energy_months_v1(period,meter,zone) VALUES(?,?,?)', (period, meter, zone))
                if previous:
                    before, old_counter, old_uptime = previous
                    delta, seconds = counter-old_counter, at-before
                    reason = None
                    if delta < 0:
                        reason = 'counter-reset'
                    elif finite(uptime) and finite(old_uptime) and (uptime < old_uptime or uptime-old_uptime < seconds-120):
                        reason = 'meter-restarted'
                    elif delta > seconds*100/3600:  # >100 kW per channel is implausible here.
                        reason = 'counter-jump'
                    elif month_at(before) != period:
                        reason = 'month-boundary'
                    if reason:
                        known = delta if reason == 'month-boundary' else None
                        self.db.execute('INSERT INTO energy_gaps_v1 VALUES(?,?,?,?,?,?)', (meter, zone, before, at, reason, known))
                    else:
                        self.db.execute('UPDATE energy_months_v1 SET kwh=kwh+?,covered_s=covered_s+?,intervals=intervals+1 WHERE period=? AND meter=?', (delta, seconds, period, meter))
            self.last[meter] = (at, counter, uptime)
            changed = True
        return changed

    @staticmethod
    def selection(year, compare=None, zone='all', month=None):
        try:
            if isinstance(year, bool) or isinstance(compare, bool) or isinstance(month, bool):
                raise ValueError()
            year = int(year)
            compare = int(compare) if compare not in (None, '') else year-1
            month = int(month) if month not in (None, '', 'all') else None
            if not 2000 <= year <= 2100 or not 2000 <= compare <= 2100 or zone not in ('all', '1', '2') or month is not None and not 1 <= month <= 12:
                raise ValueError()
            return year, compare, zone, month
        except (ValueError, TypeError):
            raise ValueError('Seleziona anno, mese e zona validi') from None

    def annual(self, year, zone):
        rows = self.db.execute('SELECT period,zone,SUM(kwh),SUM(covered_s),SUM(intervals),COUNT(*) FROM energy_months_v1 WHERE period>=? AND period<=? GROUP BY period,zone', (f'{year}-01', f'{year}-12')).fetchall()
        indexed = {(r[0], r[1]): r[2:] for r in rows}
        result = []
        for month in range(1, 13):
            start, end = bounds(year, month)
            zones = [1, 2] if zone == 'all' else [int(zone)]
            values = [indexed.get((f'{year}-{month:02}', z), (0, 0, 0, 0)) for z in zones]
            valid = sum(v[2] for v in values) > 0
            coverage = min(100, 100*sum(v[1] for v in values)/((end-start)*2*len(zones)))
            gaps = self.db.execute('SELECT COUNT(*) FROM energy_gaps_v1 WHERE start<? AND end>? AND zone IN ('+','.join('?'*len(zones))+')', (end,start,*zones)).fetchone()[0]
            complete = coverage >= 99.99 and not gaps and all(v[3] == 2 for v in values)
            parts = {str(z): indexed.get((f'{year}-{month:02}', z), (None,0,0,0))[0] for z in (1,2)}
            # A baseline alone is not a measured zero consumption.
            for z in (1,2):
                if indexed.get((f'{year}-{month:02}', z), (0,0,0,0))[2] == 0:
                    parts[str(z)] = None
            result.append(dict(month=month, kwh=round(sum(v[0] for v in values),6) if valid else None,
                               zones=parts, coverage_percent=round(coverage,3), gaps=gaps,
                               quality='complete' if complete else 'partial' if valid else 'missing'))
        return result

    def report(self, year, compare=None, zone='all', month=None):
        year, compare, zone, month = self.selection(year, compare, zone, month)
        current, previous = self.annual(year, zone), self.annual(compare, zone)
        selected = [r for r in current if month is None or r['month'] == month]
        values = [r['kwh'] for r in selected if r['kwh'] is not None]
        years = [int(r[0]) for r in self.db.execute('SELECT DISTINCT substr(period,1,4) FROM energy_months_v1 ORDER BY 1')]
        return dict(year=year, compare_year=compare, zone=zone, month=month, timezone='Europe/Rome',
                    months=current, comparison=previous, total_kwh=round(sum(values),6) if values else None,
                    complete=all(r['quality']=='complete' for r in selected), available_years=years,
                    note='Differenze dei contatori Shelly EM. I dati mancanti non valgono zero. Intervalli a cavallo di un mese o di un riavvio del misuratore sono segnalati e non attribuiti arbitrariamente.')

    def export_csv(self, **selection):
        report = self.report(**selection)
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')
        writer.writerow(['Anno','Mese','Zona','kWh registrati','Copertura percentuale','Qualita','Intervalli incerti'])
        for year, rows in [(report['year'],report['months']), (report['compare_year'],report['comparison'])]:
            for row in rows:
                if report['month'] is not None and row['month'] != report['month']:
                    continue
                writer.writerow([year,row['month'],report['zone'],'' if row['kwh'] is None else str(round(row['kwh'],3)).replace('.',','),str(row['coverage_percent']).replace('.',','),row['quality'],row['gaps']])
        return '\ufeff'+output.getvalue()
