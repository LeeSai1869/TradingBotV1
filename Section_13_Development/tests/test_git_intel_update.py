"""Exercise updater release gates without touching services or installing apps."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
SCRIPT=ROOT/'Section_14_Operations/updates/update-intel.command'


class GitIntelUpdate(unittest.TestCase):
    def check_release(self, existing_cache=False, **changes):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);bin=base/'bin';bin.mkdir()
            if existing_cache:(base/'Library/Caches/TradingIndicator-Distribution').mkdir(parents=True)
            version,source=(SCRIPT.parent/'intel-release.txt').read_text().split()
            metadata={'version':version,'architecture':'x86_64','data_included':False,
                      'sha256':hashlib.sha256(b'installer fixture').hexdigest(),
                      'frozen_smoke':{'status':'PASS','source_revision':source,
                        'build_python':'3.14.4','formula_signature':'87bb82e9b2a7c3e6b8ddcba6fd532165d164ccced7e61df6d8d75b0699eadbab'}}
            metadata.update(changes)
            (base/'metadata.json').write_text(json.dumps(metadata))
            commands={
                'uname':'import sys; print("Darwin" if sys.argv[1]=="-s" else "x86_64")',
                'git':'''import os,sys,pathlib
a=sys.argv[1:]
if 'clone' in a:pathlib.Path(a[-1]).mkdir(parents=True)
elif 'fetch' in a:
 if '+refs/heads/dist/intel-macos-preview:refs/remotes/origin/dist/intel-macos-preview' not in a:
  print('non-fast-forward',file=sys.stderr);sys.exit(1)
elif 'rev-parse' in a:print('a'*40)
elif 'show' in a:
 if a[-1].endswith('.json'):print(pathlib.Path(os.environ['FIXTURE'],'metadata.json').read_text())
 else:sys.stdout.buffer.write(b'installer fixture')
''',
                'plutil':'''import json,sys
v=json.load(open(sys.argv[-1]))
for k in sys.argv[2].split('.'):v=v[k]
print(str(v).lower() if isinstance(v,bool) else v)
''',
                'sudo':'raise RuntimeError("must never reach installation")',
                'launchctl':'raise RuntimeError("must never change services")',
            }
            for name,body in commands.items():
                path=bin/name;path.write_text('#!'+sys.executable+'\n'+body+'\n');path.chmod(0o755)
            env=dict(os.environ,HOME=str(base),FIXTURE=str(base),PATH=str(bin)+os.pathsep+os.environ['PATH'])
            return subprocess.run(['bash',str(SCRIPT),'--check'],env=env,text=True,capture_output=True)

    def test_verified_release_passes_without_installing(self):
        result=self.check_release();self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('Verified Intel update',result.stdout)

    def test_existing_shallow_distribution_cache_can_refresh(self):
        result=self.check_release(existing_cache=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('Verified Intel update',result.stdout)

    def test_old_distribution_cannot_install(self):
        result=self.check_release(version='0.6.2');self.assertEqual(result.returncode,2,result.stderr)
        self.assertIn('left running',result.stdout)

    def test_wrong_source_cannot_install(self):
        result=self.check_release(frozen_smoke={'status':'PASS','source_revision':'wrong'})
        self.assertEqual(result.returncode,2,result.stderr)

    def test_wrong_architecture_cannot_install(self):
        result=self.check_release(architecture='arm64');self.assertEqual(result.returncode,1,result.stderr)

    def test_checksum_failure_cannot_install(self):
        result=self.check_release(sha256='0'*64);self.assertEqual(result.returncode,1,result.stderr)
        self.assertIn('checksum failed',result.stdout)

    def test_data_bearing_package_cannot_install(self):
        result=self.check_release(data_included=True);self.assertEqual(result.returncode,1,result.stderr)

    def test_incompatible_formula_fingerprint_cannot_install(self):
        version,source=(SCRIPT.parent/'intel-release.txt').read_text().split()
        result=self.check_release(frozen_smoke={'status':'PASS','source_revision':source,
            'build_python':'3.14.7','formula_signature':'wrong'})
        self.assertEqual(result.returncode,1,result.stderr)


if __name__=='__main__':unittest.main()
