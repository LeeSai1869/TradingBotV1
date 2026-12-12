import argparse
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from Section_14_Operations.notifications import setup_notifications as setup

class NotificationSetup(unittest.TestCase):
    def test_sender_accepts_bare_phone_hostname_and_never_builds_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder);profile=home/'TradingIndicatorData';profile.mkdir();(profile/'profile.json').write_text('{}')
            google=home/'google.json';google.write_text(json.dumps({'project_info':{'project_id':'example'}}))
            runtime=home/'PushRuntime';(runtime/'bin').mkdir(parents=True);(runtime/'bin/python3').touch()
            (home/'private.json').write_text(json.dumps(dict(type='service_account',project_id='example',private_key='TEST ONLY',client_email='test@example.com')))
            args=argparse.Namespace(origin='device.example.ts.net',google_services=google,service_account=home/'private.json')
            calls=[]
            def run(argv,**kwargs):
                calls.append(argv)
                if 'pip' in argv:raise subprocess.CalledProcessError(1,argv)
            with patch.object(setup.Path,'home',return_value=home),patch.object(setup,'BASE',home),patch.object(setup,'run',side_effect=run):
                with self.assertRaises(subprocess.CalledProcessError):setup.android(args)
            self.assertIn('--only-binary=:all:',calls[0])
            self.assertIn('google-auth==2.40.3',calls[0])
            self.assertFalse((profile/'accounts/android_push.json').exists())

    def test_invalid_origin_rejected_before_file_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder);(home/'TradingIndicatorData').mkdir();(home/'TradingIndicatorData/profile.json').write_text('{}')
            args=argparse.Namespace(origin='https://user:secret@example.com',google_services=None,service_account=None)
            with patch.object(setup.Path,'home',return_value=home),patch.object(setup,'choose') as choose:
                with self.assertRaises(ValueError):setup.android(args)
                choose.assert_not_called()

    def test_android_config_selected_as_private_key_has_specific_error(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder);(home/'TradingIndicatorData').mkdir();(home/'TradingIndicatorData/profile.json').write_text('{}')
            google=home/'google.json';google.write_text(json.dumps({'project_info':{'project_id':'example'}}))
            args=argparse.Namespace(origin='https://device.example.ts.net',google_services=google,service_account=google)
            with patch.object(setup.Path,'home',return_value=home),patch.object(setup,'run') as run:
                with self.assertRaisesRegex(ValueError,'Second choose the private-key JSON'):setup.android(args)
                run.assert_not_called()
