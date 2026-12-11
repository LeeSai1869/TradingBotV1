"""Test the cleanup's preservation stage without executing any deletion."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT=Path(__file__).resolve().parents[2]/'Section_14_Operations/updates/retire-original.command'
CODE=SCRIPT.read_text().split("<<'BACKUPPY'\n",1)[1].split('\nBACKUPPY',1)[0]
NAME='.migration-file-snapshots/88858e464eeb46e29351305efa735870/accounts/users.json'


class RetirementMetadata(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.project=self.base/'project';self.project.mkdir()
        self.record=self.base/'record';self.record.mkdir()
        subprocess.run(['git','init','-q',str(self.project)],check=True)

    def run_preservation(self):
        return subprocess.run([sys.executable,'-c',CODE,str(self.project),str(self.record)],
                              text=True,capture_output=True)

    def source(self,name):
        path=self.project/name;path.parent.mkdir(parents=True,exist_ok=True);return path

    def test_reviewed_account_metadata_is_copied_and_verified(self):
        content=b'{"test_account":true}\n';self.source(NAME).write_bytes(content)
        result=self.run_preservation();self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual((self.record/'preserved-untracked'/NAME).read_bytes(),content)
        manifest=json.loads((self.record/'preserved-untracked-manifest.json').read_text())
        self.assertEqual(manifest[0]['sha256'],hashlib.sha256(content).hexdigest())
        self.assertEqual(self.source(NAME).read_bytes(),content)

    def test_new_unknown_file_blocks_preservation(self):
        self.source('unreviewed.json').write_text('{}')
        result=self.run_preservation();self.assertNotEqual(result.returncode,0)
        self.assertIn('unreviewed',result.stderr)
        self.assertFalse((self.record/'preserved-untracked-manifest.json').exists())

    def test_source_symlink_is_refused(self):
        outside=self.base/'outside.json';outside.write_text('{}')
        self.source(NAME).symlink_to(outside)
        result=self.run_preservation();self.assertNotEqual(result.returncode,0)
        self.assertIn('unsafe source',result.stderr)

    def test_unexpected_large_metadata_is_refused(self):
        with self.source(NAME).open('wb') as file:file.truncate(65*1024**2)
        result=self.run_preservation();self.assertNotEqual(result.returncode,0)
        self.assertIn('64 MiB',result.stderr)

    def test_resume_rechecks_the_preserved_bytes(self):
        self.source(NAME).write_text('{}')
        self.assertEqual(self.run_preservation().returncode,0)
        (self.record/'preserved-untracked'/NAME).write_text('damaged')
        result=self.run_preservation();self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual((self.record/'preserved-untracked'/NAME).read_text(),'{}')


if __name__=='__main__':unittest.main()
