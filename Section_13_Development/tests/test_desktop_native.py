from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from Section_11_UI_UX.server import desktop_native as desktop,alerts,auth


class DesktopNative(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()));self.root=root
        self.enterContext(patch.object(auth,'USERS_FILE',root/'users.json'))
        self.enterContext(patch.object(auth,'users',return_value={'alice':{},'bob':{}}))
        self.enterContext(patch.object(desktop,'STORE',root/'desktop.sqlite3'))
        helper=root/'helper';helper.touch();self.enterContext(patch.object(desktop,'HELPER',helper))
        self.serial=0
        self.call=self.enterContext(patch.object(desktop,'helper',return_value={'permission':'granted','protocol':1}))
        self.enterContext(patch.object(alerts,'delivery_block_reason',return_value=None))
        self.server=SimpleNamespace(client_address=('127.0.0.1',123),headers={'Host':'127.0.0.1:8000','Origin':'http://127.0.0.1:8000'},server=SimpleNamespace(server_port=8000))

    def event(self,owner='alice',notify=True,age=0):
        self.serial+=1
        packet=dict(name='BUY',symbol='BTCUSDT',interval='5m',field='decision.buy',created=int(time.time()*1000)-age,notify=notify,sound='none',bar_time=self.serial)
        c=alerts.open_db()
        with c:c.execute('INSERT INTO events(owner,rule_id,epoch,bar_time,created,packet) VALUES (?,?,?,?,?,?)',(owner,'test','0',self.serial,packet['created'],json.dumps(packet)))
        c.close()

    def test_external_helpers_do_not_inherit_frozen_python_paths(self):
        from Section_11_UI_UX.server.child_environment import isolated
        with patch.dict('os.environ',{'PYTHONHOME':'/bundled-python','PYTHONPATH':'/bundled-modules','DYLD_LIBRARY_PATH':'/app/Frameworks','LD_LIBRARY_PATH':'/app/libs','LD_LIBRARY_PATH_ORIG':'/system/original'},clear=True):
            values=isolated()
        self.assertNotIn('PYTHONHOME',values);self.assertNotIn('PYTHONPATH',values)
        self.assertNotIn('DYLD_LIBRARY_PATH',values);self.assertEqual(values['LD_LIBRARY_PATH'],'/system/original')

    def test_enrollment_skips_old_events_and_persists_new_delivery_cursor(self):
        self.event();desktop.enable('alice');self.call.reset_mock()
        desktop.deliver_once();self.call.assert_not_called()
        self.event();desktop.deliver_once()
        self.call.assert_called_once();self.assertEqual(self.call.call_args.args[0],'--deliver')
        desktop.deliver_once();self.call.assert_called_once()
        self.assertEqual(desktop.enrollment('alice')[0],2)

    def test_no_other_owner_delivery_and_preferences_or_old_events_are_skipped(self):
        desktop.enable('alice');self.call.reset_mock()
        self.event('bob');self.event(notify=False);self.event(age=600000)
        desktop.deliver_once();self.call.assert_not_called()
        self.assertEqual(desktop.enrollment('alice')[0],3)

    def test_helper_failure_retains_cursor_and_records_error(self):
        desktop.enable('alice');self.event();self.call.side_effect=ValueError('permission denied')
        desktop.deliver_once()
        row=desktop.enrollment('alice');self.assertEqual(row[0],0);self.assertIn('failed',row[2])

    def test_permissions_denied_do_not_enroll_or_create_a_store(self):
        self.call.return_value={'permission':'denied'}
        self.assertFalse(desktop.enable('alice')['enabled']);self.assertFalse(desktop.STORE.exists())

    def test_test_and_enrollment_require_authentication_and_local_origin(self):
        with patch.object(desktop.admin_routes,'user',return_value={'role':'guest'}):
            self.assertEqual(desktop.handle_post('/api/desktop/enable','{}',self.server)[0],401)
        with patch.object(desktop.admin_routes,'user',return_value={'role':'user','username':'alice'}):
            self.server.headers['Origin']='https://other.example'
            self.assertEqual(desktop.handle_post('/api/desktop/enable','{}',self.server)[0],403)
        self.call.assert_not_called()

if __name__=='__main__':unittest.main()
