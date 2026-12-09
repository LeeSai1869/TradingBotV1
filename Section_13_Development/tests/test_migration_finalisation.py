"""Finalisation preflight: authenticated baseline health and binary change estimates."""
from contextlib import closing
import hashlib
from pathlib import Path
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from Section_1_Global_Core.migration import raw_snapshot,raw_transfer,raw_verify,final_plan,usb,usb_session as session

class FinalisationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.db=self.root/'source.db'
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript('CREATE TABLE example(k INTEGER PRIMARY KEY,v BLOB);')
            conn.executemany('INSERT INTO example VALUES (?,?)',[(i,os.urandom(2000)) for i in range(80)]);conn.commit()
        self.state=self.root/'sender.json';self.drive=self.root/'drive';self.drive.mkdir();self.profile=self.root/'receiver';self.profile.mkdir();(self.profile/'migration-pending.json').write_text('{}');self.password='baseline test password'
        raw_snapshot.prepare(self.root,self.state,self.password,[(self.db,'storage/klines.db')],clone=shutil.copy2,manage_services=False,minimum_free=0)
        self.addCleanup(patch.stopall);patch.object(raw_transfer,'MIN_SOURCE_FREE',0).start()
        with patch.object(raw_transfer.shutil,'disk_usage',return_value=type('Usage',(),{'free':10**12})()):raw_transfer.export(self.state,self.drive,max_bytes=1000000,chunk_size=65536)
        self.identity=session.load(self.state)['session'];self.batch=self.drive/'TradingIndicator-RawTransfer'/self.identity/'batch-00001'
    def test_verified_report_is_authenticated_and_workers_stay_on_hold(self):
        raw_transfer.receive(self.profile,self.batch,self.password)
        result=raw_verify.verify(self.profile,self.identity,self.password)
        usb.verify(bytes.fromhex(session.load(self.state)['key']),result['report'],result['mac'])
        self.assertTrue(result['report']['complete']);self.assertTrue(result['report']['integrity_ok']);self.assertFalse(result['report']['activation_allowed'])
        self.assertEqual(result['report']['files'][0]['sha256'],hashlib.sha256(self.db.read_bytes()).hexdigest())
        self.assertTrue((self.profile/'migration-pending.json').exists())
    def test_missing_final_batch_or_modified_bytes_cannot_pass_verification(self):
        raw_transfer.receive(self.profile,self.batch,self.password)
        path=self.profile/'raw-migrations'/self.identity/'parts/storage/klines.db'
        with path.open('r+b') as stream:stream.seek(4096);stream.write(b'damage')
        with self.assertRaises(ValueError):raw_verify.verify(self.profile,self.identity,self.password)
        self.assertFalse((path.parents[2]/'baseline-verified.json').exists())
        manifest=self.profile/'raw-migrations'/self.identity/'archive/batch-00001/manifest.json'
        envelope=session.load(manifest);envelope['manifest']['baseline_complete']=False;envelope['mac']=usb.sign(bytes.fromhex(session.load(self.state)['key']),envelope['manifest']);session.save(manifest,envelope)
        with self.assertRaisesRegex(ValueError,'final baseline batch'):raw_verify.verify(self.profile,self.identity,self.password)
    def test_binary_change_plan_keeps_baseline_and_does_not_stop_production_after_scan(self):
        original=self.db.read_bytes()
        with closing(sqlite3.connect(self.db)) as conn:conn.execute("UPDATE example SET v=X'00112233' WHERE k=1");conn.commit()
        plan_file=self.root/'plan.json'
        report=final_plan.plan(self.root,self.state,plan_file,[(self.db,'storage/klines.db')],clone=shutil.copy2,manage_services=False,minimum_free=0)
        self.assertGreater(report['changed_bytes'],0);self.assertTrue(report['source_services_resumed']);self.assertTrue(report['final_freeze_required']);self.assertFalse(report['activation_allowed'])
        self.assertEqual(report['files'][0]['base_sha256'],hashlib.sha256(original).hexdigest())
        self.assertEqual(report['files'][0]['final_sha256'],hashlib.sha256(self.db.read_bytes()).hexdigest())
        self.assertEqual(Path(session.load(self.state)['files'][0]['path']).read_bytes(),original)
        self.assertEqual(final_plan.plan(self.root,self.state,plan_file,[],manage_services=False),report)
