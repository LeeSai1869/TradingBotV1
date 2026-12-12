from concurrent.futures import Future,ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from Section_1_Global_Core.live_ingest import LiveIngest
from Section_1_Global_Core.memory_storage.market_data import update_klines as source


class Pool:
    def submit(self,fn,pair):return Future()
    def shutdown(self,**kwargs):pass


class LiveLane(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        database=Path(self.temp.name)/'klines.db';database.touch()
        store=patch.object(source,'DB_PATH',database);store.start();self.addCleanup(store.stop)
        hints=patch('Section_1_Global_Core.live_ingest.view_priority.pairs',return_value=[]);hints.start();self.addCleanup(hints.stop)
        self.now=100.;self.lane=LiveIngest(lambda:['BTC','SUI'],workers=2,clock=lambda:self.now)
        self.lane.pool.shutdown();self.lane.pool=Pool();self.lane.report=Path(self.temp.name)/'state.json'
        self.addCleanup(self.lane.close)
        a=patch('Section_1_Global_Core.live_ingest.data_policy.active_intervals',return_value=['5m']);a.start();self.addCleanup(a.stop)
        b=patch('Section_1_Global_Core.live_ingest.data_policy.enabled',return_value=True);b.start();self.addCleanup(b.stop)

    def test_live_lane_advances_without_a_feature_or_orchestrator_turn(self):
        self.lane.step();self.assertEqual(len(self.lane.inflight),2)
        for future in self.lane.inflight.values():future.set_result((8,False,400.))
        self.lane.step();self.assertEqual(self.lane.drain(),16)
        self.assertEqual(self.lane.drain(),0);self.assertFalse(self.lane.pending)
        self.now=401.;self.lane.step();self.assertEqual(len(self.lane.inflight),2)

    def test_slow_pair_does_not_block_other_pair_and_retries_are_bounded(self):
        self.lane.step();slow=self.lane.inflight['BTC','5m']
        self.lane.inflight['SUI','5m'].set_result((1,False,400.))
        self.lane.step();self.assertEqual(self.lane.drain(),1);self.assertFalse(slow.done())
        slow.set_result((0,True,100.));self.lane.step()
        self.assertGreater(self.lane.next_check['BTC','5m'],100.)
        self.assertEqual(len(self.lane.inflight),0)

    def test_same_pair_history_and_live_cursor_updates_are_serialized(self):
        active=[0];maximum=[0];guard=threading.Lock()
        def work(*args,**kwargs):
            with guard:active[0]+=1;maximum[0]=max(maximum[0],active[0])
            time.sleep(.02)
            with guard:active[0]-=1
            return 1
        with patch.object(source,'_update_one',side_effect=work),ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(source.update_one,'BTC','5m',None,latest_only=bool(i)) for i in range(2)]
            results=[f.result() for f in futures]
            self.assertEqual(results[1],1)
            self.assertIn(results[0],(0,1))
        self.assertEqual(maximum[0],1)

    def test_visible_chart_gets_next_slot_without_enabling_unknown_pairs(self):
        self.lane.workers=1
        with patch('Section_1_Global_Core.live_ingest.view_priority.pairs',return_value=[('SUI','5m'),('UNKNOWN','5m')]):
            self.lane.step()
            self.assertEqual(list(self.lane.inflight),[('SUI','5m')])
            self.lane.inflight['SUI','5m'].set_result((1,False,400.))
            self.lane.step()
            self.assertEqual(list(self.lane.inflight),[('BTC','5m')])


if __name__=='__main__':unittest.main()
