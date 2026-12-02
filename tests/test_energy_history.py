import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from casa_control.energy_history import EnergyHistory, bounds


class EnergyHistoryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.history = EnergyHistory(self.db)

    def tearDown(self): self.db.close()

    def meter(self, at, counter, mid='m1', zone=1, uptime=None):
        return {'id':mid,'zone':zone,'last_success':at,'state':{'energy_kwh':counter,'uptime_s':uptime}}

    def test_consumption_is_counter_delta_never_lifetime_total_or_watt_integration(self):
        start, _ = bounds(2026,1)
        self.history.record([self.meter(start+60,1000)])
        self.assertIsNone(self.history.report(2026)['months'][0]['kwh'])
        self.history.record([self.meter(start+120,1000.5)])
        self.assertAlmostEqual(self.history.report(2026)['months'][0]['kwh'],.5)
        self.history.record([self.meter(start+150,1000.7)])
        self.assertAlmostEqual(self.history.report(2026)['months'][0]['kwh'],.5)
        self.history.record([self.meter(start+180,1000.7)])
        self.assertAlmostEqual(self.history.report(2026)['months'][0]['kwh'],.7)

    def test_missing_month_is_distinct_from_real_zero(self):
        start, _ = bounds(2026,2)
        self.history.record([self.meter(start+60,1000)])
        self.history.record([self.meter(start+120,1000)])
        report = self.history.report(2026)
        self.assertIsNone(report['months'][0]['kwh'])
        self.assertEqual(report['months'][1]['kwh'],0)
        self.assertEqual(report['months'][1]['quality'],'partial')

    def test_four_channels_zone_sums_and_annual_comparison(self):
        for year in (2025,2026):
            start,_ = bounds(year,4)
            # Separate physical counters across years, as in first commissioning.
            for minute in (1,2):
                self.history.record([self.meter(start+minute*60,100+minute*i/10, f'{year}-{i}',1 if i<3 else 2) for i in range(1,5)])
        report = self.history.report(2026,compare=2025)
        self.assertAlmostEqual(report['months'][3]['kwh'],1)
        self.assertAlmostEqual(report['comparison'][3]['kwh'],1)
        self.assertAlmostEqual(self.history.report(2026,zone='1')['months'][3]['kwh'],.3)
        self.assertAlmostEqual(self.history.report(2026,zone='2')['months'][3]['kwh'],.7)
        self.assertEqual(report['available_years'],[2025,2026])

    def test_month_boundary_and_counter_reset_are_not_fabricated_consumption(self):
        start,end = bounds(2026,1)
        self.history.record([self.meter(end-60,1000)])
        self.history.record([self.meter(end+60,1000.5)])
        self.history.record([self.meter(end+120,2)])
        self.history.record([self.meter(end+180,2.1)])
        report=self.history.report(2026)
        self.assertIsNone(report['months'][0]['kwh'])
        self.assertAlmostEqual(report['months'][1]['kwh'],.1)
        self.assertEqual(report['months'][1]['gaps'],2)
        self.assertEqual(self.db.execute('SELECT reason,kwh FROM energy_gaps_v1 ORDER BY start').fetchall(),[('month-boundary',.5),('counter-reset',None)])

    def test_same_month_network_outage_retains_counter_delta_but_meter_restart_is_flagged(self):
        start,_=bounds(2026,1)
        self.history.record([self.meter(start+60,100,uptime=10000)])
        self.history.record([self.meter(start+3660,103,uptime=13600)])
        self.assertEqual(self.history.report(2026)['months'][0]['kwh'],3)
        self.history.record([self.meter(start+3720,104,uptime=60)])
        self.assertEqual(self.history.report(2026)['months'][0]['kwh'],3)
        self.assertEqual(self.history.report(2026)['months'][0]['gaps'],1)

    def test_invalid_counter_jumps_and_backwards_clocks_never_add_energy(self):
        start,_=bounds(2026,1)
        self.history.record([self.meter(start+60,100)])
        self.history.record([self.meter(start+120,float('nan'))])
        self.history.record([self.meter(start,200)])
        self.history.record([self.meter(start+120,1000)])
        self.assertIsNone(self.history.report(2026)['months'][0]['kwh'])
        self.assertEqual(self.history.report(2026)['months'][0]['gaps'],1)

    def test_long_gap_detects_restart_even_when_new_uptime_exceeds_previous_uptime(self):
        start,_=bounds(2026,1)
        self.history.record([self.meter(start+60,100,uptime=100)])
        self.history.record([self.meter(start+3660,101,uptime=1000)])
        self.assertIsNone(self.history.report(2026)['months'][0]['kwh'])
        self.assertEqual(self.db.execute('SELECT reason FROM energy_gaps_v1').fetchone()[0],'meter-restarted')

    def test_restart_reuses_last_baseline_and_does_not_double_count(self):
        start,_=bounds(2026,1)
        self.history.record([self.meter(start+60,100)])
        second=EnergyHistory(self.db)
        second.record([self.meter(start+120,100.1)])
        self.assertAlmostEqual(second.report(2026)['total_kwh'],.1)
        second.record([self.meter(start+120,100.1)])
        self.assertAlmostEqual(second.report(2026)['total_kwh'],.1)

    def test_rome_dst_and_leap_year_month_bounds(self):
        start,end=bounds(2026,3)
        self.assertEqual(end-start,31*86400-3600)
        start,end=bounds(2026,10)
        self.assertEqual(end-start,31*86400+3600)
        start,end=bounds(2024,2)
        self.assertEqual(end-start,29*86400)

    def test_filter_validation_and_csv_preserve_missing_values(self):
        for kwargs in [{'year':'1 OR 1=1'},{'year':2026,'zone':'3'},{'year':2026,'month':13},{'year':True},{'year':2026,'compare':2200}]:
            with self.assertRaises(ValueError):self.history.report(**kwargs)
        data=self.history.export_csv(year=2026,month=1,zone='2')
        self.assertTrue(data.startswith('\ufeffAnno;Mese;Zona;'))
        self.assertIn('2026;1;2;;',data)
        self.assertIn('2025;1;2;;',data)
        self.assertEqual(len(data.splitlines()),3)

    def test_long_term_history_is_kept_alongside_existing_short_power_history(self):
        self.db.execute('CREATE TABLE energy(at REAL PRIMARY KEY, watts REAL)')
        self.db.execute('INSERT INTO energy VALUES(1,123)')
        self.db.commit()
        EnergyHistory(self.db)
        self.assertEqual(self.db.execute('SELECT watts FROM energy').fetchone()[0],123)
