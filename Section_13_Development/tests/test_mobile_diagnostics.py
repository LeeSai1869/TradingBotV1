import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from Section_13_Development.diagnostics import check_notifications as check


class MobileDiagnostics(unittest.TestCase):
    def setUp(self):
        folder=self.enterContext(tempfile.TemporaryDirectory());self.path=Path(folder)/'alerts.db'
        self.enterContext(patch.object(check.android_push,'status',return_value={'ready':True,'reason':''}))
        self.enterContext(patch.object(check.mobile_push,'status',return_value={'ready':False,'reason':'not configured','public_key':'PUBLIC'}))

    def test_missing_database_is_not_created(self):
        result=check.inspect(self.path)
        self.assertFalse(self.path.exists())
        self.assertTrue(result['issues'])
        self.assertNotIn('public_key',result['web_push'])

    def test_reports_delivery_failure_without_tokens_and_does_not_write(self):
        with sqlite3.connect(self.path) as conn:
            conn.executescript('''CREATE TABLE signal_preferences(owner,spec);
                CREATE TABLE android_devices(owner,token,cursor,failures,next_try,last_error,enabled,sound);
                CREATE TABLE events(owner,seq,created);
                CREATE TABLE rules(owner,spec,status,cursor);''')
            conn.execute('INSERT INTO signal_preferences VALUES (?,?)',('user',json.dumps({'mobile':False})))
            conn.execute('INSERT INTO android_devices VALUES (?,?,?,?,?,?,?,?)',('user','SECRET_TOKEN',1,2,1010,'Android delivery failed (403)',1,1))
            conn.execute('INSERT INTO events VALUES (?,?,?)',('user',2,999000))
            conn.execute('INSERT INTO rules VALUES (?,?,?,?)',('user',json.dumps({'enabled':True,'symbol':'BTCUSDT','interval':'15m'}),'Evaluation error: TypeError',100))
        before=self.path.read_bytes()
        report=check.inspect(self.path,now=1000)
        self.assertEqual(report['accounts'][0]['rules']['enabled_statuses'],{'Evaluation error: TypeError':1})
        self.assertTrue(any('1 enabled alert rules are failing' in issue for issue in report['issues']))
        self.assertEqual(report['devices'][0]['retry_in_seconds'],10)
        self.assertEqual(report['devices'][0]['recent_events_after_cursor'],1)
        self.assertTrue(any('disabled' in issue for issue in report['issues']))
        self.assertNotIn('SECRET_TOKEN',json.dumps(report))
        self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(check.inspect(self.path,owner='other',now=1000)['devices'],[])
