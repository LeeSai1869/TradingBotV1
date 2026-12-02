"""Forward cursor is ascending, bounded and carries normal stored feature rows."""
import unittest
import test_selective_features as fixtures
from Section_1_Global_Core.memory_storage.Storage import db,klines_store

class ForwardChartHistory(unittest.TestCase):
    setUp=fixtures.SelectiveFeatures.setUp
    raw_features=fixtures.SelectiveFeatures.raw_features
    def test_forward_pages_are_exclusive_contiguous_and_end_cleanly(self):
        cursor=self.clients[20]['open_time'];rows=[]
        while True:
            packet=db.read_state_page_after('ETHUSDT','1m',37,after=cursor)
            times=[bar['open_time'] for bar in packet['bars']]
            self.assertTrue(all(t>cursor for t in times))
            self.assertEqual(times,sorted(times));self.assertLessEqual(len(times),37)
            for bar in packet['bars']:self.assertIsNotNone(bar['features'])
            rows+=times
            if packet['next_after'] is None:break
            cursor=packet['next_after']
        self.assertEqual(rows,[b['open_time'] for b in self.clients[21:]])
        self.assertEqual(db.read_state_page_after('ETHUSDT','1m',37,after=rows[-1])['bars'],[])
    def test_forward_page_skips_missing_times_without_skipping_available_rows(self):
        conn=klines_store.open_db()
        with conn:conn.execute("DELETE FROM klines WHERE symbol='ETHUSDT' AND interval='1m' AND open_time IN (?,?)",(21*60000,22*60000))
        conn.close()
        packet=db.read_state_page_after('ETHUSDT','1m',3,after=20*60000)
        self.assertEqual([r['open_time'] for r in packet['bars']],[23*60000,24*60000,25*60000])
    def test_alert_reader_keeps_positional_list_contract(self):
        cursor=self.clients[20]['open_time']
        bars=db.read_state_after('ETHUSDT','1m',cursor,3)
        self.assertIsInstance(bars,list)
        self.assertEqual([bar['open_time'] for bar in bars],
                         [b['open_time'] for b in self.clients[21:24]])
        self.assertEqual(db.read_state_after('ETHUSDT','1m',self.clients[-1]['open_time'],3),[])

    def test_invalid_bounds_are_rejected(self):
        for after,limit in ((-1,10),(0,0),(0,1001)):
            with self.assertRaises(ValueError):db.read_state_page_after('ETHUSDT','1m',limit,after=after)

if __name__=='__main__':unittest.main()
