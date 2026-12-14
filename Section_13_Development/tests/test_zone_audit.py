"""Diagnostic summaries tolerate null/legacy optional values and stay read-only."""
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'diagnostics/zone_audit.py'

class ZoneAudit(unittest.TestCase):
    def check(self,zones,event,job_columns):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'profile.json').write_text('{}');(root/'storage').mkdir()
            with sqlite3.connect(root/'storage/klines.db') as conn:
                conn.execute('CREATE TABLE klines(symbol,interval,open_time,close)');conn.execute("INSERT INTO klines VALUES ('ENAUSDT','4h',1000,1)")
            with sqlite3.connect(root/'storage/features.db') as conn:
                conn.execute('CREATE TABLE feature_engine_state(symbol,interval,last_open_time,state)')
                conn.execute('CREATE TABLE features(symbol,interval,open_time,sr_zone_events)')
                conn.execute('CREATE TABLE feature_replay_jobs(symbol,interval,last_time,target,columns)')
                conn.execute('INSERT INTO feature_engine_state VALUES (?,?,?,?)',('ENAUSDT','4h',1000,json.dumps({'epoch':[0,0],'state':{'persistent':{'srDisplayPrevious':zones}}})))
                conn.execute('INSERT INTO features VALUES (?,?,?,?)',('ENAUSDT','4h',1000,event))
                conn.execute('INSERT INTO feature_replay_jobs VALUES (?,?,?,?,?)',('ENAUSDT','4h',None,1000,job_columns))
            before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'storage').iterdir()}
            result=subprocess.run([sys.executable,SCRIPT,'--data-dir',root],capture_output=True,text=True,check=True)
            after={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'storage').iterdir()}
            self.assertEqual(before,after)
            return json.loads(result.stdout)

    def test_null_bounds_and_optional_job_columns_do_not_abort_the_report(self):
        value=self.check({'a':{'low':None,'high':1},'b':{'low':.9,'high':1,'side':'support','institutional':True}},'[null]',None)
        self.assertEqual(value['active_snapshot_zone_count'],2)
        self.assertEqual(value['unavailable_snapshot_bounds_count'],1)
        self.assertEqual(value['nearest_snapshot_zones'][0]['id'],'b')
        self.assertIsNone(value['pending_feature_repair']['columns'])
        self.assertEqual(value['recent_lifecycle']['unreadable_event_values'],1)

    def test_missing_snapshot_and_legacy_scalar_events_are_reported(self):
        value=self.check(None,'1','null')
        self.assertEqual(value['active_snapshot_zone_count'],0)
        self.assertEqual(value['recent_lifecycle']['unreadable_event_values'],1)
        self.assertTrue(value['source_coverage']['4h']['checkpoint_matches_latest'])

    def test_nan_and_infinity_are_unavailable_in_strict_json_not_fabricated_prices(self):
        value=self.check({'a':{'low':float('nan'),'high':1},'b':{'low':.9,'high':float('inf')}},
            '[{"id":"retired","removed":true,"before":{"low":NaN,"high":Infinity}},{"id":"other","low":-Infinity,"high":2}]',None)
        self.assertEqual(value['unavailable_snapshot_bounds_count'],2)
        self.assertGreaterEqual(value['non_finite_values_count'],4)
        self.assertTrue(value['recent_lifecycle']['nonstandard_json_event_rows'])
        self.assertIsNone(value['unavailable_snapshot_zones'][0]['low'])
        self.assertTrue(any(item['kind']=='NaN' for item in value['non_finite_values']))
        json.dumps(value,allow_nan=False)
