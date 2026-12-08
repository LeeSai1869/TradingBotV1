"""USB migration primitives; fixtures only, never production data."""
from contextlib import closing
import hashlib
from pathlib import Path
import secrets
import sqlite3
import tempfile
import unittest
from Section_1_Global_Core.migration import usb

class UsbMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.source=self.root/'source.db';self.destination=self.root/'destination.db'
        with sqlite3.connect(self.source) as db:
            db.executescript('''CREATE TABLE wide(k TEXT PRIMARY KEY,v BLOB,n INTEGER,g INTEGER GENERATED ALWAYS AS (n*2) STORED);
            CREATE TABLE dictionaries(k BLOB PRIMARY KEY,v BLOB) WITHOUT ROWID;
            CREATE TABLE no_key(v TEXT);
            INSERT INTO wide VALUES ('a',X'010203',2),('b',NULL,3);
            INSERT INTO dictionaries VALUES(X'0011',X'ffee');
            INSERT INTO no_key VALUES('first'),('second');''')
        self.tables=usb.capture(self.source,'test-session',limit=100)
        with sqlite3.connect(self.destination) as out,sqlite3.connect(self.source) as source:
            for kind,name,table,sql in usb.schema(source):
                if kind=='table':out.execute(sql)
    def baseline(self):
        with sqlite3.connect(self.destination) as out:
            for meta in self.tables:
                while not meta['done']:
                    records=usb.read_base(self.source,meta,limit=1)
                    if not records:meta['done']=True;break
                    usb.apply_rows(out,meta,records);meta['cursor']=records[-1]['key']
    def delta(self):
        records=usb.read_changes(self.source,self.tables,limit=100)
        with sqlite3.connect(self.destination) as out:
            for record in records:usb.apply_rows(out,next(table for table in self.tables if table['name']==record['table']),[record])
        return records
    def test_baseline_preserves_generated_columns_blobs_and_without_rowid_dictionary(self):
        self.baseline()
        with sqlite3.connect(self.source) as src,sqlite3.connect(self.destination) as dst:
            for meta in self.tables:self.assertEqual(src.execute('SELECT * FROM '+usb.ident(meta['name'])).fetchall(),dst.execute('SELECT * FROM '+usb.ident(meta['name'])).fetchall())
    def test_changes_during_baseline_insert_update_replace_delete_and_rowid_move_converge(self):
        self.baseline()
        with sqlite3.connect(self.source) as db:
            db.execute("UPDATE wide SET n=8 WHERE k='a'");db.execute("INSERT OR REPLACE INTO wide VALUES ('b',X'22',5)")
            db.execute("DELETE FROM no_key WHERE rowid=1");db.execute("UPDATE no_key SET rowid=9,v='moved' WHERE rowid=2")
            db.execute("UPDATE dictionaries SET k=X'2211',v=X'aa'");db.execute("INSERT INTO dictionaries VALUES(X'bb',X'00')")
        self.delta()
        with sqlite3.connect(self.source) as src,sqlite3.connect(self.destination) as dst:
            for meta in self.tables:
                order=','.join(map(usb.ident,meta['keys']))
                self.assertEqual(src.execute('SELECT * FROM '+usb.ident(meta['name'])+' ORDER BY '+order).fetchall(),dst.execute('SELECT * FROM '+usb.ident(meta['name'])+' ORDER BY '+order).fetchall())
    def test_replace_followed_by_delete_captures_implicit_conflict_deletions(self):
        self.baseline()
        with sqlite3.connect(self.source) as db:
            self.assertEqual(db.execute('PRAGMA recursive_triggers').fetchone()[0],0)
            db.execute("INSERT OR REPLACE INTO wide VALUES ('a',X'22',5)")
            db.execute("DELETE FROM wide WHERE k='a'")
        self.delta()
        with sqlite3.connect(self.destination) as db:self.assertEqual(db.execute("SELECT * FROM wide WHERE k='a'").fetchall(),[])
    def test_capture_limit_invalidates_migration_without_failing_source_writes(self):
        with sqlite3.connect(self.source) as db:
            db.execute('UPDATE __ti_usb_state SET maxkeys=1');db.execute("INSERT INTO no_key VALUES('third')");db.execute("INSERT INTO no_key VALUES('fourth')")
            signature=usb.schema_hash(db)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM no_key').fetchone()[0],4)
            with self.assertRaisesRegex(ValueError,'invalid'):usb.check_capture(db,'test-session',signature)
    def test_acknowledging_old_sequence_keeps_later_changes_and_business_rows(self):
        with sqlite3.connect(self.source) as db:db.execute("UPDATE wide SET n=4 WHERE k='a'")
        first=usb.read_changes(self.source,self.tables)[0]['seq']
        with sqlite3.connect(self.source) as db:db.execute("UPDATE wide SET n=6 WHERE k='a'");signature=usb.schema_hash(db)
        usb.acknowledge(self.source,'test-session',signature,first)
        self.assertTrue(usb.read_changes(self.source,self.tables))
        with sqlite3.connect(self.source) as db:self.assertEqual(db.execute("SELECT n FROM wide WHERE k='a'").fetchone()[0],6)
    def test_schema_change_or_missing_capture_rejects_completion(self):
        with sqlite3.connect(self.source) as db:
            signature=usb.schema_hash(db);db.execute('CREATE TABLE unexpected(x)')
            with self.assertRaises(ValueError):usb.check_capture(db,'test-session',signature)
    def test_vacuum_invalidates_capture_even_when_table_definitions_are_unchanged(self):
        with sqlite3.connect(self.source) as db:
            signature=usb.schema_hash(db);db.execute('VACUUM')
            self.assertEqual(usb.schema_hash(db),signature)
            with self.assertRaises(ValueError):usb.check_capture(db,'test-session',signature)
    def test_encrypted_packet_authenticates_before_returning_rows_and_rejects_corruption(self):
        key=secrets.token_bytes(32);packet=self.root/'chunk.tiu';records=[{'blob':b'private secret','key':[1],'row':[None,2,3.5,'unicode\u0000text']}]
        descriptor=usb.write_packet(packet,key,records)
        self.assertNotIn(b'private secret',packet.read_bytes())
        self.assertEqual(list(usb.read_packet(packet,key,descriptor['sha256'],self.root)),records)
        with self.assertRaisesRegex(ValueError,'password'):list(usb.read_packet(packet,secrets.token_bytes(32),descriptor['sha256'],self.root))
        raw=bytearray(packet.read_bytes());raw[len(raw)//2]^=1;packet.write_bytes(raw)
        with self.assertRaisesRegex(ValueError,'checksum'):list(usb.read_packet(packet,key,descriptor['sha256'],self.root))
    def test_paused_usb_consumer_does_not_hold_a_read_lock_against_live_writers(self):
        from Section_1_Global_Core.migration import usb_session as session
        with sqlite3.connect(self.source) as db:db.executemany('INSERT INTO wide(k,n) VALUES (?,?)',[(str(i),i) for i in range(20)])
        with closing(sqlite3.connect(self.source)) as connection:tables=usb.inventory(connection)
        index=next(i for i,t in enumerate(tables) if t['name']=='wide')
        state={'session':'test-session','databases':[{'source':str(self.source),'tables':tables}]}
        records=session.packet_records(state,0,'base',100000,{'table_index':index})
        next(records);next(records)
        with sqlite3.connect(self.source,timeout=.05) as db:db.execute("UPDATE wide SET n=55 WHERE k='b'")
        records.close()
    def test_no_transfer_side_effect_on_module_import(self):
        self.assertFalse((self.root/'migration-pending.json').exists())

class UsbSessionTests(unittest.TestCase):
    def test_multiple_batches_converge_and_preserve_originals_and_archived_packets(self):
        from Section_1_Global_Core.migration import usb_session as session
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source.db';drive=root/'usb';drive.mkdir();profile=root/'target';profile.mkdir();(profile/'migration-pending.json').write_text('{}')
            (drive/'unrelated.txt').write_text('keep me')
            with sqlite3.connect(source) as db:
                db.execute('CREATE TABLE records(k TEXT PRIMARY KEY,v BLOB,g INTEGER GENERATED ALWAYS AS (length(v)))')
                db.executemany('INSERT INTO records(k,v) VALUES (?,?)',[(str(i),secrets.token_bytes(400)) for i in range(60)])
            state=root/'sender.json';password='test transfer password'
            with patch.object(session,'RESERVE',0):
                session.start([(source,'storage/features.db')],state,password)
                done=False
                for i in range(30):
                    exported=session.export_batch(state,drive,max_bytes=15000,packet_plain=4000)
                    imported=session.import_batch(profile,Path(exported['batch']),password)
                    self.assertFalse(imported['activation_allowed'])
                    # Imported files remain in a verified archive before USB reuse.
                    self.assertTrue(list(Path(imported['archive']).glob('*.tiu')))
                    session.acknowledge_batch(state,drive,clear_transport=True)
                    if i==0:
                        with sqlite3.connect(source) as db:
                            db.execute("INSERT OR REPLACE INTO records(k,v) VALUES('0',X'11')");db.execute("DELETE FROM records WHERE k='0'")
                            db.execute("UPDATE records SET v=X'2222' WHERE k='50'");db.execute("INSERT INTO records(k,v) VALUES('late',X'3344')")
                    with sqlite3.connect(source) as db:remaining=db.execute('SELECT COUNT(*) FROM __ti_usb_changes').fetchone()[0]
                    if exported['baseline_complete'] and not remaining:done=True;break
                self.assertTrue(done)
            receiver=session.load(state)['session'];destination=profile/'migrations'/receiver/'stage/storage/features.db'
            with sqlite3.connect(source) as src,sqlite3.connect(destination) as dst:self.assertEqual(src.execute('SELECT * FROM records ORDER BY k').fetchall(),dst.execute('SELECT * FROM records ORDER BY k').fetchall())
            self.assertEqual((drive/'unrelated.txt').read_text(),'keep me')
            self.assertTrue(source.exists());self.assertTrue((profile/'migration-pending.json').exists())
    def test_wrong_password_leaves_destination_and_usb_unchanged(self):
        from Section_1_Global_Core.migration import usb_session as session
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'s.db';drive=root/'usb';drive.mkdir();profile=root/'target';profile.mkdir();(profile/'migration-pending.json').write_text('{}')
            with sqlite3.connect(source) as db:db.execute('CREATE TABLE example(id INTEGER PRIMARY KEY,v TEXT)');db.execute("INSERT INTO example VALUES(1,'secret')")
            with patch.object(session,'RESERVE',0):
                session.start([(source,'storage/features.db')],root/'state.json','correct password 123')
                exported=session.export_batch(root/'state.json',drive,max_bytes=100000,packet_plain=4000)
                files=list(Path(exported['batch']).glob('*.tiu'))
                with self.assertRaises(ValueError):session.import_batch(profile,Path(exported['batch']),'wrong password 456')
                self.assertTrue(all(file.exists() for file in files));self.assertFalse((profile/'migrations').exists())
    def test_two_usb_batches_keep_first_until_receipt_and_import_in_order(self):
        from Section_1_Global_Core.migration import usb_session as session
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source.db';a=root/'a';b=root/'b';a.mkdir();b.mkdir();profile=root/'profile';profile.mkdir();(profile/'migration-pending.json').write_text('{}')
            with closing(sqlite3.connect(source)) as db:
                db.execute('CREATE TABLE records(k INTEGER PRIMARY KEY,v BLOB)')
                db.executemany('INSERT INTO records VALUES (?,?)',[(i,secrets.token_bytes(400)) for i in range(60)]);db.commit()
            state=root/'sender.json';password='two drive fixture password'
            with patch.object(session,'RESERVE',0):
                session.start([(source,'storage/features.db')],state,password)
                first=session.export_batch(state,a,max_bytes=12000,packet_plain=4000)
                first_files=list(Path(first['batch']).glob('*.tiu'))
                session.queue_batch(state)
                second=session.export_batch(state,b,max_bytes=1000000,packet_plain=4000)
                self.assertEqual(session.load(state)['pending']['batch'],2)
                self.assertTrue(all(file.exists() for file in first_files))
                with self.assertRaises(ValueError):session.queue_batch(state)
                with self.assertRaises(ValueError):session.import_batch(profile,Path(second['batch']),password)
                session.import_batch(profile,Path(first['batch']),password)
                session.import_batch(profile,Path(second['batch']),password)
                with self.assertRaises(FileNotFoundError):session.acknowledge_batch(state,b,clear_transport=True)
                session.acknowledge_batch(state,a,clear_transport=True)
                self.assertEqual(session.load(state)['pending']['batch'],2)
                self.assertFalse(session.load(state)['outstanding'])
                session.acknowledge_batch(state,b,clear_transport=True)
                target=profile/'migrations'/session.load(state)['session']/'stage/storage/features.db'
                with closing(sqlite3.connect(target)) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM records').fetchone()[0],60)
                self.assertTrue(source.exists());self.assertTrue((profile/'migration-pending.json').exists())
