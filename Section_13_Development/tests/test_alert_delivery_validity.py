import json
import unittest
from unittest.mock import patch
import test_data_admin as fixtures
from Section_11_UI_UX.server import alerts

class DeliveryValidity(unittest.TestCase):
    setUp=fixtures.DataAdminTests.setUp
    def event(self,*,revision='old',signal_ms=1000000,created=1000000):
        conn=alerts.open_db()
        with conn:
            conn.execute('INSERT OR REPLACE INTO rules VALUES (?,?,?,?,?,?,?,?)',('rule','admin',json.dumps({'enabled':True}),0,'0',0,'old','Watching'))
            event=dict(name='DI',symbol='BTCUSDT',interval='1m',field='features.di_minus',
                rule_revision=revision,created=created,mode='closed',details={'signal_ms':signal_ms},notify=True,sound='chime')
            conn.execute('INSERT INTO events(owner,rule_id,epoch,bar_time,created,packet) VALUES (?,?,?,?,?,?)',('admin','rule','0',0,created,json.dumps(event)))
        conn.close()

    def test_deleted_queue_is_silent_but_retained_and_cursor_advances(self):
        self.event()
        alerts.delete('admin','rule')
        with patch.object(alerts.time,'time',return_value=1000):
            packet=alerts.events('admin',0)
            self.assertEqual(packet['cursor'],1)
            event=packet['events'][0]
            self.assertFalse(event['delivery_eligible'])
            self.assertEqual(event['delivery_block_reason'],'Alert deleted')
            self.assertEqual(event['sound'],'none')
            self.assertFalse(event['notify']);self.assertFalse(event['mobile']);self.assertFalse(event['app'])
            self.assertEqual(len(alerts.events('admin',None)['history']),1)

    def test_revision_edit_cancels_old_event_and_current_event_can_deliver(self):
        self.event(revision='older')
        with patch.object(alerts.time,'time',return_value=1000):
            self.assertEqual(alerts.events('admin',0)['events'][0]['delivery_block_reason'],'Alert edited')
        conn=alerts.open_db()
        with conn:
            conn.execute("UPDATE events SET packet=?",(json.dumps(dict(name='DI',symbol='BTCUSDT',interval='1m',created=1000000,rule_revision='old',notify=True)),))
        conn.close()
        with patch.object(alerts.time,'time',return_value=1000):
            self.assertTrue(alerts.events('admin',0)['events'][0]['delivery_eligible'])

    def test_late_computation_does_not_refresh_old_signal_age(self):
        self.event(signal_ms=1000,created=1000000)
        with patch.object(alerts.time,'time',return_value=1000):
            self.assertEqual(alerts.events('admin',0)['events'][0]['delivery_block_reason'],'Signal older than five minutes')

    def test_once_rule_is_not_cancelled_merely_because_it_fired(self):
        self.event()
        conn=alerts.open_db()
        with conn:conn.execute("UPDATE rules SET spec=?",(json.dumps({'enabled':False}),))
        conn.close()
        with patch.object(alerts.time,'time',return_value=1000):
            self.assertTrue(alerts.events('admin',0)['events'][0]['delivery_eligible'])

    def test_android_drains_deleted_backlog_before_fresh_event(self):
        from Section_11_UI_UX.server import android_push as push
        with patch.object(push,'status',return_value={'ready':True}),patch.object(push,'configuration',return_value={'origin':'https://laptop.example','package_name':'com.tradingindicator.alerts'}),patch.object(alerts.auth,'users',return_value={'admin':{}}),patch.object(alerts.time,'time',return_value=1000):
            push.register('admin',dict(token='a'*40,package_name='com.tradingindicator.alerts',enabled=True,sound=True))
            conn=alerts.open_db()
            with conn:
                for i in range(80):
                    event=dict(name='deleted',symbol='BTCUSDT',interval='1m',created=1000000,notify=True)
                    conn.execute('INSERT INTO events(owner,rule_id,epoch,bar_time,created,packet) VALUES (?,?,?,?,?,?)',('admin','deleted'+str(i),'0',i,1000000,json.dumps(event)))
            conn.close()
            self.event()
            with patch.object(push,'send') as send:
                push.deliver_once()
                send.assert_called_once()
                self.assertEqual(send.call_args.args[1]['name'],'DI')
            conn=alerts.open_db()
            try:self.assertEqual(conn.execute('SELECT cursor FROM android_devices').fetchone()[0],81)
            finally:conn.close()

    def test_delete_after_queue_read_is_rechecked_before_android_send(self):
        from Section_11_UI_UX.server import android_push as push
        with patch.object(push,'status',return_value={'ready':True}),patch.object(push,'configuration',return_value={'origin':'https://laptop.example','package_name':'com.tradingindicator.alerts'}),patch.object(alerts.auth,'users',return_value={'admin':{}}),patch.object(alerts.time,'time',return_value=1000):
            push.register('admin',dict(token='a'*40,package_name='com.tradingindicator.alerts',enabled=True,sound=True))
            self.event()
            original=alerts.events
            def read_then_delete(*args,**kwargs):
                packet=original(*args,**kwargs)
                alerts.delete('admin','rule')
                return packet
            with patch.object(alerts,'events',side_effect=read_then_delete),patch.object(push,'send') as send:
                push.deliver_once();send.assert_not_called()
