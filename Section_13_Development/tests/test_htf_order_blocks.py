"""Higher-frame order-block readers use committed closed evidence only."""
import json,unittest
from unittest.mock import patch
from test_selective_features import SelectiveFeatures
from Section_1_Global_Core.memory_storage.Storage import db,features_store
from Section_4_Features.execution.engine import Engine

class HigherOrderBlocks(unittest.TestCase):
    setUp=SelectiveFeatures.setUp
    raw_features=SelectiveFeatures.raw_features
    def seed(self,tf,step):
        base=1700000000000;rows=[]
        for i in range(3):
            rows.append(dict(symbol='ETHUSDT',interval=tf,open_time=base+i*step,close_time=base+(i+1)*step-1,open=10,high=12,low=9,close=11,volume=10))
        db.write_klines(rows)
        event=dict(id='strict-zone',strict=True,side='bull',kind='ob',low=9,high=10,strength=2)
        db.write_features([dict(symbol='ETHUSDT',interval=tf,open_time=r['open_time'],ob_zone_events=json.dumps([event] if i==0 else [])) for i,r in enumerate(rows)])
        return base,rows
    def test_only_closed_source_rows_and_stored_events_are_read(self):
        for tf,step in [('1h',3600000),('4h',14400000)]:
            base,rows=self.seed(tf,step)
            with patch.object(Engine,'step',side_effect=AssertionError('No calculations during chart read')):
                packet=db.read_ob_frame('ETHUSDT',tf,before=base+2*step+step//2)
            self.assertEqual(len(packet['bars']),2)
            self.assertEqual(packet['status'],'ready')
            self.assertEqual(packet['bars'][-1]['client']['close_time'],rows[1]['close_time'])
            self.assertEqual(json.loads(packet['bars'][0]['features']['ob_zone_events'])[0]['strict'],True)
    def test_source_repair_mask_stays_unavailable(self):
        base,rows=self.seed('1h',3600000)
        conn=features_store.open_db()
        with conn:conn.execute('INSERT INTO feature_replay_jobs VALUES (?,?,?,?,?,?,?,?)',('ETHUSDT','1h','repair',rows[-1]['open_time'],-1,'[]',None,json.dumps(['ob_zone_events'])))
        conn.close()
        packet=db.read_ob_frame('ETHUSDT','1h',before=base+2*3600000)
        self.assertEqual(packet['status'],'waiting for stored source features')
        self.assertTrue(all(row['features']['ob_zone_events'] is None for row in packet['bars']))
    def test_missing_and_unsupported_sources(self):
        self.assertEqual(db.read_ob_frame('UNKNOWNUSDT','4h')['bars'],[])
        with self.assertRaises(ValueError):db.read_ob_frame('ETHUSDT','1d')

if __name__=='__main__':unittest.main()
