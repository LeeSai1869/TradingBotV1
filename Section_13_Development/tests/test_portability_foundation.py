"""Read-only profile auditing and relocatable paper ledger defaults."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import portable_app

ROOT=Path(portable_app.__file__).resolve().parent
spec=importlib.util.spec_from_file_location('profile_audit_tool',ROOT/'packaging/profile_audit.py')
audit=importlib.util.module_from_spec(spec);spec.loader.exec_module(audit)


class PortabilityFoundation(unittest.TestCase):
    def test_missing_profile_is_reported_without_creating_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'missing'
            self.assertEqual(audit.inspect_profile(path)['status'],'needs_attention')
            self.assertFalse(path.exists())

    def test_normal_audit_is_read_only_and_does_not_scan_rows(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile=portable_app.initialize(Path(temporary)/'Profile with spaces')
            db=profile/'storage/klines.db'
            with sqlite3.connect(db) as conn:conn.executescript('CREATE TABLE evidence(value); INSERT INTO evidence VALUES(42)')
            before=db.read_bytes()
            result=audit.inspect_profile(profile)
            self.assertEqual(result['status'],'checks_passed')
            self.assertEqual(result['databases'][0]['table_count'],1)
            self.assertNotIn('integrity',result['databases'][0])
            self.assertEqual(audit.inspect_profile(profile,deep=True)['databases'][0]['integrity'],'ok')
            self.assertEqual(db.read_bytes(),before)

    def test_absolute_paths_and_host_configuration_are_reported_without_secrets(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile=portable_app.initialize(temporary)
            (profile/'accounts/android_push.json').write_text(json.dumps({'private_key_file':'C:\\private\\token.json','secret':'secret-value'}))
            result=audit.inspect_profile(profile)
            self.assertEqual(result['status'],'needs_attention')
            self.assertIn('accounts/android_push.json',result['machine_configuration'])
            self.assertTrue(any(i['code']=='absolute_path_references' for i in result['issues']))
            self.assertNotIn('secret-value',json.dumps(result));self.assertNotIn('token.json',json.dumps(result))

    def test_corrupt_database_and_wal_are_reported(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile=portable_app.initialize(temporary)
            (profile/'storage/features.db').write_bytes(b'not a database')
            (profile/'storage/features.db-wal').write_bytes(b'pending')
            codes={i['code'] for i in audit.inspect_profile(profile)['issues']}
            self.assertIn('database_unreadable',codes)
            self.assertIn('wal_present_use_sqlite_backup_or_stopped_checkpoint',codes)

    def test_paper_bot_profile_and_legacy_defaults(self):
        with tempfile.TemporaryDirectory() as temporary:
            profile=Path(temporary)/'Moved profile'
            env={**os.environ,'TRADINGBOT_DATA_DIR':str(profile)}
            command=[sys.executable,'-c','from Section_15_Execution_Bot.__main__ import DEFAULT_DB; print(DEFAULT_DB)']
            result=subprocess.run(command,cwd=ROOT,env=env,text=True,capture_output=True,check=True)
            self.assertEqual(Path(result.stdout.strip()),profile/'accounts/paper-bot.sqlite3')
            env.pop('TRADINGBOT_DATA_DIR')
            result=subprocess.run(command,cwd=ROOT,env=env,text=True,capture_output=True,check=True)
            self.assertEqual(Path(result.stdout.strip()),Path.home()/'.tradingindicator/paper-bot.sqlite3')

    def test_measurement_does_not_merge_reused_pids_or_double_count_cpu(self):
        spec=importlib.util.spec_from_file_location('measure_tool',ROOT/'packaging/measure_processes.py')
        tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)
        def snap(t,created,cpu,rss):
            return {'elapsed_seconds':t,'unreadable':0,'processes':[{'pid':1,'created':created,'cpu_seconds':cpu,'rss_bytes':rss}]}
        result=tool.summarize([snap(0,1,10,100),snap(2,1,11,110),snap(4,2,50,90)])
        self.assertEqual(result['observed_cpu_seconds'],1)
        self.assertEqual(result['average_cpu_one_core_percent'],25)
        self.assertEqual(result['distinct_processes_observed'],2)
        self.assertEqual(result['rss_bytes_peak_sampled'],110)
        self.assertIsNone(tool.summarize([])['average_cpu_one_core_percent'])
