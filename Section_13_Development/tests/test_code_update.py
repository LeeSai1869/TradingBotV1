import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

FILE=Path(__file__).resolve().parents[2]/'Section_14_Operations/updates/apply_code_update.py'
spec=importlib.util.spec_from_file_location('apply_code_update',FILE)
update=importlib.util.module_from_spec(spec);spec.loader.exec_module(update)


class CodePlan(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.root=self.base/'source';self.root.mkdir()
        self.app=self.base/'TradingIndicator.app'
        self.resources=self.app/'Contents/Resources'
        (self.resources/'Section_1_Global_Core/migration').mkdir(parents=True)
        (self.resources/'Section_1_Global_Core/migration/status.py').write_text('original')

    def manifest(self,name='Section_1_Global_Core/live_ingest.py'):
        path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('new source')
        return {'files':[{'path':name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}]}

    def test_plan_checks_source_without_changing_installed_code(self):
        manifest=self.manifest();result=update.plan(self.root,self.app,manifest)
        self.assertEqual(len(result),1);self.assertFalse(result[0][1].exists())
        self.assertEqual((self.resources/'Section_1_Global_Core/migration/status.py').read_text(),'original')

    def test_changed_source_and_private_payloads_are_refused(self):
        manifest=self.manifest();manifest['files'][0]['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'checksum'):update.plan(self.root,self.app,manifest)
        for name in ('../outside.py','Section_1_Global_Core/storage/features.db','accounts/users.json','portable_app.py'):
            with self.assertRaisesRegex(ValueError,'path'):update.plan(self.root,self.app,{'files':[{'path':name,'sha256':'x'}]})

    def test_research_update_allows_only_its_explicit_code_paths(self):
        for name in ('Section_8_Decision_Engine/strategy_analyzer.py','Section_8_Decision_Engine/strategy_memory.py','Section_12_Research/cli/strategy_analyzer_workspace.py','Section_12_Research/ui/strategy_analyzer/builder.js'):
            self.assertEqual(len(update.plan(self.root,self.app,self.manifest(name))),1)
        with self.assertRaisesRegex(ValueError,'path'):
            update.plan(self.root,self.app,{'files':[{'path':'Section_8_Decision_Engine/rules/di_turning_point.py','sha256':'x'}]})

    def test_target_cannot_escape_app_bundle_through_symlinks(self):
        outside=self.base/'outside';outside.mkdir()
        (self.resources/'Section_1_Global_Core/escape').symlink_to(outside,target_is_directory=True)
        manifest=self.manifest('Section_1_Global_Core/escape/module.py')
        with self.assertRaisesRegex(ValueError,'escapes'):update.plan(self.root,self.app,manifest)
        self.assertEqual(list(outside.iterdir()),[])

    def test_settings_backup_retains_all_rows_and_leaves_source_untouched(self):
        import sqlite3
        profile=self.base/'profile';accounts=profile/'accounts';accounts.mkdir(parents=True)
        source=accounts/'chart_preferences.sqlite3';backup=self.base/'backup';backup.mkdir()
        with sqlite3.connect(source) as conn:
            conn.execute('CREATE TABLE preferences (account TEXT,value TEXT)')
            conn.execute('INSERT INTO preferences VALUES (?,?)',('alice','{"hiddenFeatures":["EMA"]}'))
        before=source.read_bytes();saved=update.backup_preferences(profile,backup)
        self.assertEqual(source.read_bytes(),before)
        with sqlite3.connect(saved) as conn:self.assertEqual(conn.execute('SELECT account,value FROM preferences').fetchone(),('alice','{"hiddenFeatures":["EMA"]}'))
        self.assertEqual(saved.stat().st_mode&0o777,0o600)


if __name__=='__main__':unittest.main()
