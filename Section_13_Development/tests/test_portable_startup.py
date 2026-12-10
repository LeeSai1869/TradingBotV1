"""First replay startup, writable audit paths and retained migration archives."""
from contextlib import closing,redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from Section_1_Global_Core.migration import feature_backup


class PortableStartupTests(unittest.TestCase):
    def test_backup_preserves_previous_partial_and_is_independent_and_idempotent(self):
        with tempfile.TemporaryDirectory() as root:
            profile=Path(root);storage=profile/'storage';storage.mkdir();source=storage/'features.db'
            with closing(sqlite3.connect(source)) as conn:
                conn.executescript('CREATE TABLE features(formula_version INTEGER,v BLOB); INSERT INTO features VALUES(2,X\'001122\');')
            backup=storage/'features.pre-pine-v3.db';backup.write_bytes(b'previous interrupted copy')
            with redirect_stdout(io.StringIO()):result=feature_backup.prepare(profile,clone=shutil.copy2)
            self.assertEqual(Path(result['preserved_previous']).read_bytes(),b'previous interrupted copy')
            self.assertEqual(backup.read_bytes(),source.read_bytes());self.assertFalse(backup.samefile(source))
            with closing(sqlite3.connect(source)) as conn:conn.execute('UPDATE features SET formula_version=3');conn.commit()
            self.assertEqual(feature_backup.prepare(profile,clone=shutil.copy2)['status'],'CLONE_ALREADY_RETAINED')
            with closing(sqlite3.connect(backup)) as conn:self.assertEqual(conn.execute('SELECT formula_version FROM features').fetchone()[0],2)

    def test_clone_failure_retains_existing_backup_and_original(self):
        with tempfile.TemporaryDirectory() as root:
            profile=Path(root);storage=profile/'storage';storage.mkdir();source=storage/'features.db'
            with closing(sqlite3.connect(source)) as conn:conn.execute('CREATE TABLE features(formula_version INTEGER)')
            backup=storage/'features.pre-pine-v3.db';backup.write_bytes(b'keep previous')
            before=source.read_bytes()
            def fail(*_):raise OSError('clone unavailable; no full copy fallback')
            with self.assertRaises(OSError):feature_backup.prepare(profile,clone=fail)
            self.assertEqual(backup.read_bytes(),b'keep previous');self.assertEqual(source.read_bytes(),before)

    def test_audit_paths_use_profile_and_legacy_default_stays_unchanged(self):
        code='from Section_1_Global_Core.memory_storage.Audit import audit_config as c; print(c.KLINES_DB);print(c.METADATA_DB);print(c.LOG_DIR);print(c.KNOWN_GAPS)'
        with tempfile.TemporaryDirectory() as root:
            env={**os.environ,'TRADINGBOT_DATA_DIR':root}
            result=subprocess.run([sys.executable,'-c',code],env=env,capture_output=True,text=True,check=True)
            self.assertEqual(result.stdout.splitlines(),[str(Path(root)/p) for p in ('storage/klines.db','storage/metadata.db','logs/audit','config/known_gaps.json')])
            env.pop('TRADINGBOT_DATA_DIR');result=subprocess.run([sys.executable,'-c',code],env=env,capture_output=True,text=True,check=True)
            self.assertTrue(result.stdout.splitlines()[2].endswith('/Audit/audit_log'))

    def test_window_frame_stays_inside_available_screen(self):
        from portable_window import frame_for_screen
        x,y,w,h=frame_for_screen(-1440,40,1440,860)
        self.assertGreaterEqual(x,-1440);self.assertGreaterEqual(y,40)
        self.assertLessEqual(x+w,0);self.assertLessEqual(y+h,900)

    def test_wal_checkpoint_makes_backup_readable_without_source_sidecars(self):
        with tempfile.TemporaryDirectory() as root:
            profile=Path(root);(profile/'storage').mkdir();source=profile/'storage/features.db'
            with closing(sqlite3.connect(source)) as writer:
                writer.execute('PRAGMA journal_mode=WAL');writer.execute('CREATE TABLE features(formula_version INTEGER)')
                writer.execute('INSERT INTO features VALUES(2)');writer.commit()
                with redirect_stdout(io.StringIO()):feature_backup.prepare(profile,clone=shutil.copy2)
                with closing(sqlite3.connect(profile/'storage/features.pre-pine-v3.db')) as backup:
                    self.assertEqual(backup.execute('SELECT formula_version FROM features').fetchone()[0],2)


if __name__=='__main__':unittest.main()
