"""Installer contracts and migration holding mode; no real profile or workers."""
from pathlib import Path
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('intel_installer',ROOT/'packaging/build_macos_installer.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)

class IntelInstallerTests(unittest.TestCase):
    def test_distribution_is_intel_app_only_without_startup_scripts(self):
        xml=ET.fromstring(installer.distribution('0.2.0'))
        self.assertEqual(xml.find('options').get('hostArchitectures'),'x86_64')
        self.assertEqual(xml.find('volume-check/allowed-os-versions/os-version').get('min'),'13.0')
        self.assertIsNone(xml.find('installation-check'))
        self.assertEqual(xml.findall('pkg-ref')[0].text,'TradingIndicator-component.pkg')
        self.assertEqual(xml.find('domains').get('enable_localSystem'),'true')
    def test_non_native_host_cannot_claim_to_build_an_intel_installer(self):
        with patch.object(installer.platform,'system',return_value='Linux'):
            with self.assertRaisesRegex(RuntimeError,'Intel macOS'):installer.build('missing.app','output.pkg')
    def test_native_builder_stages_a_fixed_root_and_records_unsigned_status(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);app=root/'TradingIndicator.app';executable=app/'Contents/MacOS/TradingIndicator';executable.parent.mkdir(parents=True);executable.write_bytes(b'test')
            output=root/'output.pkg';calls=[]
            (root/'standalone-smoke.json').write_text(json.dumps({'status':'PASS','architecture':'x86_64','formula_signature':'d'*64}))
            def run(command,**kwargs):
                calls.append(command)
                if command[0]=='productbuild':Path(command[-1]).write_bytes(b'fake test package')
            with patch.object(installer.platform,'system',return_value='Darwin'),patch.object(installer.platform,'machine',return_value='x86_64'),patch.object(installer.subprocess,'check_output',return_value='x86_64'),patch.object(installer.subprocess,'run',side_effect=run):
                metadata=installer.build(app,output)
            build=next(command for command in calls if command[0]=='pkgbuild')
            self.assertIn('--root',build);self.assertNotIn('--component',build)
            self.assertFalse(metadata['installer_signed']);self.assertFalse(metadata['data_included']);self.assertFalse(metadata['notarized'])
            self.assertTrue(output.with_suffix('.pkg.sha256').is_file())
    def test_destination_hold_creates_no_market_or_account_database_and_blocks_workers(self):
        with tempfile.TemporaryDirectory() as folder:
            command=[sys.executable,str(ROOT/'portable_app.py'),'--data-dir',folder]
            result=subprocess.run(command+['--prepare-migration','--no-browser'],capture_output=True,text=True,check=True,cwd=ROOT)
            packet=json.loads(result.stdout);self.assertEqual(packet['status'],'MIGRATION_HOLD');self.assertFalse(packet['workers_started'])
            self.assertEqual(list(Path(folder).rglob('*.db')),[])
            self.assertEqual(list(Path(folder).rglob('*.sqlite3')),[])
            self.assertFalse((Path(folder)/'accounts/users.json').exists())
            blocked=subprocess.run(command+['--worker','backend'],capture_output=True,text=True,cwd=ROOT)
            self.assertNotEqual(blocked.returncode,0);self.assertIn('Migration is pending',blocked.stderr)
    def test_workspace_launch_is_local_and_authenticated(self):
        from Section_11_UI_UX.server import local_workspaces as module
        request=SimpleNamespace(client_address=('127.0.0.1',1),headers={'Host':'localhost:8000','Origin':'http://localhost:8000'})
        with patch.object(module.admin_routes,'user',return_value={'role':'admin'}),patch.object(module,'paper_url',return_value='http://127.0.0.1:8002/'),patch.object(module.webbrowser,'open') as opened:
            self.assertEqual(module.handle_post('/api/open_paper_dashboard','{}',request)[0],200);opened.assert_called_once()
            request.headers['Origin']='https://wrong.invalid';self.assertEqual(module.handle_post('/api/open_paper_dashboard','{}',request)[0],403)
            request.headers['Origin']='http://localhost:8000';request.client_address=('192.168.1.10',1)
            self.assertEqual(module.handle_post('/api/open_paper_dashboard','{}',request)[0],403)
