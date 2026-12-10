"""Real SQLite/byte handover fixtures, crash retry, producer and startup contracts."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from Section_1_Global_Core.migration import handover, raw_snapshot, raw_transfer, raw_verify, usb_session as session
from Section_1_Global_Core.migration import raw_recovery
from portable_service import Supervisor, login_document


class HandoverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.drive = self.root / 'usb'; self.drive.mkdir()
        self.profile = self.root / 'intel'; self.profile.mkdir(); (self.profile / 'migration-pending.json').write_text('{}')
        self.db = self.root / 'source.db'; self.state = self.root / 'sender.json'; self.final = self.root / 'handover.json'
        self.password = 'test handover password'
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript('CREATE TABLE sample(k INTEGER PRIMARY KEY,v BLOB);')
            db.executemany('INSERT INTO sample VALUES (?,?)', [(i, os.urandom(20000)) for i in range(80)]); db.commit()
        self.config = self.root / 'config.json'; self.config.write_text('{"test":1}')
        raw_snapshot.prepare(self.root, self.state, self.password, [(self.db, 'storage/klines.db')],
                             [(self.config, 'config/ui_config.json')], clone=shutil.copy2, manage_services=False, minimum_free=0)
        self.addCleanup(patch.stopall); patch.object(raw_transfer, 'MIN_SOURCE_FREE', 0).start()
        raw_transfer.export(self.state, self.drive, max_bytes=10000000, chunk_size=65536)
        self.baseline = session.load(self.state)['session']
        batch = self.drive / 'TradingIndicator-RawTransfer' / self.baseline / 'batch-00001'
        raw_transfer.receive(self.profile, batch, self.password)
        report = raw_verify.verify(self.profile, self.baseline, self.password)
        session.save(self.drive / handover.ROOT / 'baseline-verified.json', report)
        self.before = self.db.read_bytes()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('UPDATE sample SET v=? WHERE k=1', (b'final exact bytes',)); db.commit()
        self.config.write_text('{"test":2}')

    def export(self):
        handover.freeze(self.root, self.state, self.final, self.drive, [(self.db, 'storage/klines.db')],
                        [(self.config, 'config/ui_config.json')], clone=shutil.copy2, manage_services=False, minimum_free=0)
        return handover.export(self.final, self.drive, check_services=False)

    def test_exact_round_trip_and_authorized_activation_keep_all_original_data(self):
        result = self.export(); self.assertGreater(result['changed_bytes'], 0)
        # Frozen snapshot does not change when production files are subsequently altered.
        expected = self.db.read_bytes()
        handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2)
        with self.assertRaises(FileNotFoundError):
            handover.activate(self.profile, self.drive, self.password, compatibility=lambda _: None)
        handover.authorize(self.final, self.drive, check_services=False)
        with self.assertRaisesRegex(ValueError, 'authorized'):
            handover.restore(self.final)
        seen = []
        handover.activate(self.profile, self.drive, self.password, compatibility=lambda p: seen.append(p))
        self.assertEqual(seen, [self.profile])
        self.assertEqual((self.profile / 'storage/klines.db').read_bytes(), expected)
        self.assertEqual(self.db.read_bytes(), expected)
        self.assertFalse((self.profile / 'migration-pending.json').exists())
        self.assertEqual((self.profile / 'raw-migrations' / self.baseline / 'parts/storage/klines.db').read_bytes(), self.before)
        self.assertTrue((self.profile / 'raw-migrations' / self.baseline / 'archive/batch-00001/manifest.json').exists())
        self.assertEqual(json.loads((self.profile / 'config/ui_config.json').read_text()), {'test': 2})

    def test_corrupt_packet_or_wrong_password_cannot_apply_or_activate(self):
        self.export()
        with self.assertRaises(ValueError): handover.receive(self.profile, self.drive, 'wrong long password', clone=shutil.copy2)
        state = session.load(self.final); packet = state['manifest']['packets'][0]
        path = self.drive / handover.ROOT / state['session'] / packet['file']
        with path.open('r+b') as stream: stream.seek(100); stream.write(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2)
        self.assertTrue((self.profile / 'migration-pending.json').exists())
        self.assertEqual((self.profile / 'raw-migrations' / self.baseline / 'parts/storage/klines.db').read_bytes(), self.before)

    def test_receipt_tampering_cannot_authorize_and_changed_candidate_cannot_activate(self):
        self.export(); handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2)
        state = session.load(self.final); folder = self.drive / handover.ROOT / state['session']
        saved = session.load(folder / 'receipt.json'); broken = json.loads(json.dumps(saved)); broken['receipt']['destination'] = '0' * 32
        session.save(folder / 'receipt.json', broken)
        with self.assertRaises(ValueError): handover.authorize(self.final, self.drive, check_services=False)
        session.save(folder / 'receipt.json', saved); handover.authorize(self.final, self.drive, check_services=False)
        candidate = self.profile / 'final-migrations' / state['session'] / 'candidate/storage/klines.db'
        with candidate.open('r+b') as stream: stream.write(b'bad')
        with self.assertRaisesRegex(ValueError, 'changed after verification'):
            handover.activate(self.profile, self.drive, self.password, compatibility=lambda _: None)
        self.assertTrue((self.profile / 'migration-pending.json').exists())

    def test_interrupted_verification_resumes_without_rehashing_completed_file(self):
        self.export(); state = session.load(self.final)
        def progress(info):
            if info['phase'] == 'Applying final changes': raise RuntimeError('simulated interruption')
        with self.assertRaisesRegex(RuntimeError, 'simulated'):
            handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2, progress=progress)
        handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2)
        home = self.profile / 'final-migrations' / state['session']
        before = session.load(home / 'receive.json')
        handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2)
        self.assertEqual(session.load(home / 'receive.json'), before)

    def test_compatibility_failure_retains_hold_and_retry_finishes_deployment(self):
        self.export(); handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2)
        handover.authorize(self.final, self.drive, check_services=False)
        def incompatible(_): raise ValueError('formula mismatch')
        with self.assertRaisesRegex(ValueError, 'formula mismatch'):
            handover.activate(self.profile, self.drive, self.password, compatibility=incompatible)
        self.assertTrue((self.profile / 'migration-pending.json').exists())
        handover.activate(self.profile, self.drive, self.password, compatibility=lambda _: None)
        self.assertFalse((self.profile / 'migration-pending.json').exists())

    def test_restarted_original_prevents_authorization(self):
        self.export(); handover.receive(self.profile, self.drive, self.password, clone=shutil.copy2)
        with patch.object(handover, 'assert_stopped', side_effect=ValueError('Original service is running')):
            with self.assertRaisesRegex(ValueError, 'Original service'):
                handover.authorize(self.final, self.drive)
        self.assertEqual(session.load(self.final)['phase'], 'exported')

    def test_archived_baseline_recovery_code_unlocks_final_session(self):
        code=raw_recovery.create(self.state,self.drive)
        batch=self.drive/'TradingIndicator-RawTransfer'/self.baseline/'batch-00001'
        raw_transfer.receive(self.profile,batch,self.password)
        self.export()
        handover.receive(self.profile,self.drive,code,clone=shutil.copy2)
        handover.authorize(self.final,self.drive,check_services=False)
        handover.activate(self.profile,self.drive,code,compatibility=lambda _:None)
        self.assertTrue((self.profile/'handover-complete.json').is_file())

    def test_source_changes_after_freeze_are_detected_before_authorization(self):
        self.export();state=session.load(self.final)
        with closing(sqlite3.connect(self.db)) as db:db.execute('INSERT INTO sample VALUES (?,?)',(999,b'late write'));db.commit()
        # No loaded agents and no open DB handles still must not hide a late write.
        from types import SimpleNamespace
        with patch.object(handover.subprocess,'run',return_value=SimpleNamespace(returncode=1,stdout='',stderr='')):
            with self.assertRaisesRegex(ValueError,'changed after the final freeze'):handover.assert_stopped(state)

    def test_export_retry_reuses_frozen_session_and_packet_bytes(self):
        first=self.export();state=session.load(self.final)
        packet=state['manifest']['packets'][0]
        path=self.drive/handover.ROOT/state['session']/packet['file'];before=path.read_bytes()
        second=handover.export(self.final,self.drive,check_services=False)
        self.assertEqual(second['changed_bytes'],first['changed_bytes']);self.assertEqual(path.read_bytes(),before)

    def test_active_copy_stops_obsolete_tracking_without_deleting_business_or_journal_rows(self):
        from Section_1_Global_Core.migration import usb
        with self.assertRaisesRegex(ValueError,'activated profile'):handover.retire_capture(self.profile)
        self.export();handover.receive(self.profile,self.drive,self.password,clone=shutil.copy2)
        handover.authorize(self.final,self.drive,check_services=False)
        handover.activate(self.profile,self.drive,self.password,compatibility=lambda _:None)
        path=self.profile/'storage/klines.db';usb.capture(path,'obsolete-fixture',limit=10)
        with closing(sqlite3.connect(path)) as db:
            db.execute('UPDATE sample SET v=? WHERE k=1',(b'before retire',));db.commit()
            count=db.execute('SELECT count(*) FROM __ti_usb_changes').fetchone()[0]
        handover.retire_capture(self.profile)
        with closing(sqlite3.connect(path)) as db:
            db.execute('UPDATE sample SET v=? WHERE k=1',(b'after retire',));db.commit()
            self.assertEqual(db.execute('SELECT count(*) FROM __ti_usb_changes').fetchone()[0],count)
            self.assertEqual(db.execute('SELECT v FROM sample WHERE k=1').fetchone()[0],b'after retire')
        self.assertEqual(self.db.read_bytes(),Path(session.load(session.load(self.final)['snapshot_state'])['files'][0]['path']).read_bytes())

    def test_freeze_failure_has_durable_restore_record_before_disabling_agents(self):
        agent={'label':'fixture','domain':'gui/123/fixture','plist':'unused'};calls=[]
        def disabled(items,flag):
            saved=session.load(self.final)
            self.assertEqual(saved['disabled'],[agent]);calls.append(flag)
        with patch.object(raw_snapshot,'services',return_value=[agent]),patch.object(raw_snapshot,'configured_services',return_value=[agent]),patch.object(handover,'set_disabled',side_effect=disabled),patch.object(raw_snapshot,'prepare',side_effect=ValueError('clone failed')),patch.object(raw_snapshot,'resume_services') as resume:
            with self.assertRaisesRegex(ValueError,'clone failed'):
                handover.freeze(self.root,self.state,self.final,self.drive,[(self.db,'storage/klines.db')],minimum_free=0)
            self.assertEqual(calls,[True,False]);resume.assert_called_once_with([agent])
        self.assertEqual(session.load(self.final)['phase'],'aborted')
        self.assertTrue(self.db.is_file())

    def test_restore_keeps_previously_disabled_legacy_agent_disabled(self):
        active={'label':'active','domain':'gui/1/active'}
        legacy={'label':'legacy','domain':'gui/1/legacy','was_disabled':True}
        state={'services':[active],'disabled':[active,legacy]}
        with patch.object(handover,'set_disabled') as disabled,patch.object(raw_snapshot,'resume_services') as resume:
            handover.restore_original(state)
            self.assertEqual(disabled.call_args_list[0].args,([active],False))
            self.assertEqual(disabled.call_args_list[1].args,([legacy],True))
            resume.assert_called_once_with([active])

    def test_configured_agents_include_unloaded_legacy_and_preserve_disabled_flag(self):
        import plistlib
        from types import SimpleNamespace
        agents=self.root/'Library/LaunchAgents';agents.mkdir(parents=True)
        for name in ('com.tradingindicator.liverunner','com.scalp.liverunner'):
            (agents/(name+'.plist')).write_bytes(plistlib.dumps({'Label':name,'ProgramArguments':['fixture']}))
        with patch.object(raw_snapshot.Path,'home',return_value=self.root),patch.object(raw_snapshot.subprocess,'run',return_value=SimpleNamespace(stdout='disabled services = { "com.scalp.liverunner" => true }')):
            values=raw_snapshot.configured_services()
        self.assertEqual([v['label'] for v in values],['com.tradingindicator.liverunner','com.scalp.liverunner'])
        self.assertFalse(values[0]['was_disabled']);self.assertTrue(values[1]['was_disabled'])

    def test_cleanup_removes_only_verified_transport_packets_and_retains_all_databases(self):
        from Section_1_Global_Core.migration import storage_cleanup
        self.export();handover.receive(self.profile,self.drive,self.password,clone=shutil.copy2)
        handover.authorize(self.final,self.drive,check_services=False)
        handover.activate(self.profile,self.drive,self.password,compatibility=lambda _:None)
        active=self.profile/'storage/klines.db';before=active.read_bytes()
        baseline=self.profile/'raw-migrations'/self.baseline/'parts/storage/klines.db'
        before_baseline=baseline.read_bytes()
        with self.assertRaises(ValueError):storage_cleanup.clean(self.profile,'wrong long password')
        plan=storage_cleanup.plan(self.profile,self.password);self.assertGreater(plan['bytes'],0)
        result=storage_cleanup.clean(self.profile,self.password)
        self.assertEqual(result['bytes_removed'],plan['bytes']);self.assertEqual(active.read_bytes(),before)
        self.assertEqual(baseline.read_bytes(),before_baseline);self.assertEqual(self.db.read_bytes(),before)
        self.assertTrue((baseline.parents[2]/'archive/batch-00001/manifest.json').exists())
        self.assertEqual(storage_cleanup.clean(self.profile,self.password)['files_removed'],0)
        from Section_1_Global_Core.migration import feature_backup
        source=self.profile/'storage/features.db'
        with closing(sqlite3.connect(source)) as db:db.execute('CREATE TABLE sample(v)');db.execute('INSERT INTO sample VALUES (42)');db.commit()
        partial=source.with_name('features.pre-pine-v3.db');partial.write_bytes(b'interrupted old copy')
        with patch('builtins.print'):feature_backup.prepare(self.profile,clone=shutil.copy2)
        result=storage_cleanup.clean_old_feature_backup(self.profile,self.password)
        self.assertEqual(result['bytes_removed'],len(b'interrupted old copy'))
        self.assertTrue(partial.is_file());self.assertTrue(source.is_file());self.assertTrue(baseline.is_file())

    def test_cleanup_refuses_symlink_packets_and_inactive_profile(self):
        from Section_1_Global_Core.migration import storage_cleanup
        with self.assertRaisesRegex(ValueError,'activation'):storage_cleanup.plan(self.profile,self.password)
        self.export();handover.receive(self.profile,self.drive,self.password,clone=shutil.copy2)
        handover.authorize(self.final,self.drive,check_services=False)
        handover.activate(self.profile,self.drive,self.password,compatibility=lambda _:None)
        home=self.profile/'raw-migrations'/self.baseline
        packet=next((home/'archive').glob('batch-*/*.tiu'));packet.unlink();packet.symlink_to(self.profile/'storage/klines.db')
        with self.assertRaisesRegex(ValueError,'symlink'):storage_cleanup.plan(self.profile,self.password)
        self.assertTrue((self.profile/'storage/klines.db').is_file())


class SupervisorTests(unittest.TestCase):
    def test_login_uses_exact_profile_and_one_supervisor(self):
        doc = login_document('/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator', '/tmp/profile with spaces')
        self.assertTrue(doc['RunAtLoad']); self.assertTrue(doc['KeepAlive']); self.assertEqual(doc['ThrottleInterval'], 30)
        self.assertEqual(doc['ProgramArguments'][-3:], ['--data-dir', '/tmp/profile with spaces', '--no-browser'])

    def test_worker_restarts_with_backoff_without_restarting_healthy_worker(self):
        class Process:
            def __init__(self, pid): self.pid = pid; self.returncode = None; self.terminated = False
            def poll(self): return self.returncode
            def terminate(self): self.terminated = True; self.returncode = 0
            def wait(self, timeout=None): return self.returncode
        with tempfile.TemporaryDirectory() as temp:
            profile = Path(temp); (profile / 'logs').mkdir(); now = [100.]; children = []
            def spawn(*args, **kwargs):
                process = Process(len(children) + 1000); children.append(process); return process
            supervisor = Supervisor(profile, {'runner': ['runner'], 'backend': ['backend']}, popen=spawn, clock=lambda: now[0])
            try:
                supervisor.start(); self.assertEqual(len(children), 2)
                children[0].returncode = 1; supervisor.tick(); self.assertEqual(len(children), 2)
                now[0] += 1; supervisor.tick(); self.assertEqual(len(children), 2)
                now[0] += 1; supervisor.tick(); self.assertEqual(len(children), 3)
                self.assertIs(supervisor.workers['backend']['process'], children[1])
                status = json.loads((profile / 'state/supervisor.json').read_text())
                self.assertEqual(status['profile'], str(profile)); self.assertEqual(status['status'], 'running')
            finally: supervisor.close()
            self.assertTrue(children[1].terminated); self.assertTrue(children[2].terminated)
            self.assertEqual(json.loads((profile / 'state/supervisor.json').read_text())['status'], 'stopped')


if __name__ == '__main__': unittest.main()
