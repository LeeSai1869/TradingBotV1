"""Direct file transfer: byte identity, isolated staging and service restoration."""
from contextlib import closing
from pathlib import Path
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from Section_1_Global_Core.migration import raw_snapshot as snapshot,raw_transfer as raw,usb_session as state

class RawMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.source=self.root/'source.db'
        with closing(sqlite3.connect(self.source)) as conn:
            conn.execute('CREATE TABLE sample(k TEXT PRIMARY KEY,v BLOB,g INTEGER GENERATED ALWAYS AS (length(v)))');conn.executemany('INSERT INTO sample(k,v) VALUES (?,?)',[(str(i),os.urandom(1000)) for i in range(100)]);conn.commit()
        self.original=self.source.read_bytes();self.a=self.root/'a';self.a.mkdir();self.b=self.root/'b';self.b.mkdir();self.profile=self.root/'receiver';self.profile.mkdir();(self.profile/'migration-pending.json').write_text('{}')
        self.sender=self.root/'sender.json';self.password='raw fixture password'
        self.addCleanup(patch.stopall);patch.object(raw,'MIN_SOURCE_FREE',0).start()
    def prepare(self):
        return snapshot.prepare(self.root,self.sender,self.password,[(self.source,'storage/features.db')],clone=shutil.copy2,manage_services=False,minimum_free=0)
    def export(self,drive,maximum=60000):
        # Tiny fixtures alone override the 2 GB USB reserve.
        with patch.object(raw.shutil,'disk_usage',return_value=type('Usage',(),{'free':10**12})()):
            return raw.export(self.sender,drive,max_bytes=maximum,chunk_size=16000)
    def batch_path(self,drive,number):return drive/'TradingIndicator-RawTransfer'/state.load(self.sender)['session']/f'batch-{number:05d}'
    def test_raw_bytes_roundtrip_rotation_and_later_source_changes_are_isolated(self):
        self.prepare()
        with closing(sqlite3.connect(self.source)) as conn:conn.execute("UPDATE sample SET v=X'01' WHERE k='0'");conn.commit()
        first=self.export(self.a);raw.queue(self.sender);second=self.export(self.b)
        with self.assertRaises(ValueError):raw.receive(self.profile,self.batch_path(self.b,2),self.password)
        raw.receive(self.profile,self.batch_path(self.a,1),self.password)
        raw.receive(self.profile,self.batch_path(self.b,2),self.password)
        raw.acknowledge(self.sender,self.a);raw.acknowledge(self.sender,self.b)
        number=3
        while not second['baseline_complete']:
            second=self.export(self.a);raw.receive(self.profile,self.batch_path(self.a,number),self.password);raw.acknowledge(self.sender,self.a);number+=1
        target=self.profile/'raw-migrations'/state.load(self.sender)['session']/'stage/storage/features.db'
        self.assertEqual(target.read_bytes(),self.original)
        self.assertNotEqual(self.source.read_bytes(),self.original)
        self.assertTrue((self.profile/'migration-pending.json').exists())
        self.assertTrue(list((self.profile/'raw-migrations').rglob('*.tiu')))
    def test_snapshot_failure_retains_original_and_restores_stopped_agents(self):
        service={'label':'fixture','domain':'fixture','plist':'fixture'}
        with patch.object(snapshot,'probe'),patch.object(snapshot,'services',return_value=[service]),patch.object(snapshot,'resume_services') as restore,patch.object(snapshot.subprocess,'run') as run:
            run.return_value.returncode=1;run.return_value.stdout='';run.return_value.stderr=''
            with self.assertRaises(RuntimeError):snapshot.prepare(self.root,self.sender,self.password,[(self.source,'storage/features.db')],clone=lambda *args:(_ for _ in ()).throw(RuntimeError('clone failure')),minimum_free=0)
            restore.assert_called_once_with([service])
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertEqual(state.load(self.sender)['phase'],'preparation_failed')
    def test_wrong_password_corruption_replay_and_unchanged_originals(self):
        self.prepare();self.export(self.a,maximum=1000000);folder=self.batch_path(self.a,1)
        with self.assertRaises(ValueError):raw.receive(self.profile,folder,'wrong raw password')
        self.assertFalse((self.profile/'raw-migrations').exists())
        raw.receive(self.profile,folder,self.password);raw.receive(self.profile,folder,self.password)
        packet=next(folder.glob('*.tiu'));packet.write_bytes(b'corrupt')
        with self.assertRaises(ValueError):raw.acknowledge(self.sender,self.a)
        self.assertTrue(packet.exists());self.assertEqual(self.source.read_bytes(),self.original)
    def test_changed_snapshot_is_rejected_before_export(self):
        self.prepare();frozen=Path(state.load(self.sender)['files'][0]['path']);frozen.write_bytes(b'changed')
        with self.assertRaises(ValueError):self.export(self.a)
    def test_wal_is_checkpointed_and_clone_is_independently_readable(self):
        with closing(sqlite3.connect(self.source)) as conn:
            conn.execute('PRAGMA journal_mode=WAL');conn.execute("INSERT INTO sample(k,v) VALUES('wal',X'1122')");conn.commit()
        self.prepare();frozen=Path(state.load(self.sender)['files'][0]['path'])
        with closing(sqlite3.connect(frozen.as_uri()+'?mode=ro',uri=True)) as conn:
            self.assertEqual(conn.execute("SELECT hex(v) FROM sample WHERE k='wal'").fetchone()[0],'1122')
            self.assertEqual(conn.execute('PRAGMA quick_check').fetchone()[0],'ok')
    def test_hot_journal_recovery_uses_sqlite_before_file_cloning(self):
        import subprocess,sys
        code="""import sqlite3,os,sys
c=sqlite3.connect(sys.argv[1]);c.execute('PRAGMA cache_size=1');c.execute('BEGIN IMMEDIATE')
c.execute("UPDATE sample SET v=zeroblob(200000) WHERE k='0'")
os._exit(0)
"""
        subprocess.run([sys.executable,'-c',code,str(self.source)],check=True)
        # SQLite itself reports the user's exact error for a hot journal opened RO.
        with self.assertRaises(sqlite3.OperationalError) as failure:
            with closing(sqlite3.connect(self.source.as_uri()+'?mode=ro',uri=True)) as conn:conn.execute('SELECT count(*) FROM sample').fetchone()
        self.assertEqual(getattr(failure.exception,'sqlite_errorname',None),'SQLITE_READONLY_ROLLBACK')
        self.prepare()
        frozen=Path(state.load(self.sender)['files'][0]['path'])
        with closing(sqlite3.connect(frozen.as_uri()+'?mode=ro',uri=True)) as conn:
            self.assertEqual(conn.execute("SELECT length(v) FROM sample WHERE k='0'").fetchone()[0],1000)
            self.assertEqual(conn.execute('PRAGMA quick_check').fetchone()[0],'ok')
    def test_encrypted_recovery_code_unlocks_same_bytes_and_original_password_remains_valid(self):
        from Section_1_Global_Core.migration import raw_recovery as recovery
        self.prepare();self.export(self.a,maximum=1000000);folder=self.batch_path(self.a,1)
        before={p.name:p.read_bytes() for p in folder.iterdir()}
        code=recovery.create(self.sender,self.a)
        envelope=(folder.parent/'unlock.json').read_text()
        self.assertNotIn(state.load(self.sender)['key'],envelope)
        self.assertNotIn(code,envelope)
        with self.assertRaises(ValueError):raw.receive(self.profile,folder,'TI-AAAAA-AAAAA-AAAAA-AAAAA')
        self.assertFalse((self.profile/'raw-migrations').exists())
        raw.receive(self.profile,folder,code.lower())
        self.assertTrue(list((self.profile/'raw-migrations').rglob('unlock-*.json')))
        raw.receive(self.profile,folder,self.password)
        target=self.profile/'raw-migrations'/state.load(self.sender)['session']/'stage/storage/features.db'
        self.assertEqual(target.read_bytes(),self.original)
        for name,data in before.items():self.assertEqual((folder/name).read_bytes(),data)
    def test_recovery_refuses_different_or_changed_manifest(self):
        from Section_1_Global_Core.migration import raw_recovery as recovery
        self.prepare();self.export(self.a,maximum=1000000);folder=self.batch_path(self.a,1)
        envelope=state.load(folder/'manifest.json');envelope['manifest']['batch']=123;state.save(folder/'manifest.json',envelope)
        with self.assertRaises(ValueError):recovery.create(self.sender,self.a)
        self.assertFalse((folder.parent/'unlock.json').exists())
    def test_archived_recovery_unlocks_following_usb_without_a_new_code(self):
        from Section_1_Global_Core.migration import raw_recovery as recovery
        self.prepare();self.export(self.a,maximum=60000);raw.queue(self.sender);self.export(self.b,maximum=1000000)
        code=recovery.create(self.sender,self.a)
        raw.receive(self.profile,self.batch_path(self.a,1),code)
        self.assertFalse((self.batch_path(self.b,2).parent/'unlock.json').exists())
        raw.receive(self.profile,self.batch_path(self.b,2),code)
        target=self.profile/'raw-migrations'/state.load(self.sender)['session']/'stage/storage/features.db'
        self.assertEqual(target.read_bytes(),self.original)
    def test_verified_receipt_allows_missing_transport_chunks_without_touching_other_files(self):
        self.prepare();self.export(self.a,maximum=1000000);folder=self.batch_path(self.a,1)
        raw.receive(self.profile,folder,self.password)
        packets=list(folder.glob('*.tiu'));packets[0].unlink()
        unrelated=folder/'keep.txt';unrelated.write_text('unrelated data')
        result=raw.acknowledge(self.sender,self.a)
        self.assertEqual(result['already_missing_transport_chunks'],1)
        self.assertEqual(unrelated.read_text(),'unrelated data')
        self.assertIsNone(state.load(self.sender)['pending'])
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertTrue(list((self.profile/'raw-migrations').rglob('*.tiu')))
    def test_missing_usb_chunk_never_bypasses_receipt_authentication(self):
        self.prepare();self.export(self.a,maximum=1000000);folder=self.batch_path(self.a,1)
        raw.receive(self.profile,folder,self.password)
        packets=list(folder.glob('*.tiu'));packets[0].unlink()
        receipt=state.load(folder/'receipt.json');receipt['receipt']['batch']=99;state.save(folder/'receipt.json',receipt)
        with self.assertRaises(ValueError):raw.acknowledge(self.sender,self.a)
        self.assertTrue(all(packet.exists() for packet in packets[1:]))
        self.assertIsNotNone(state.load(self.sender)['pending'])
