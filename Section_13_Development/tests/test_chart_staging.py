import copy
import sqlite3
import unittest
from unittest.mock import patch
from Section_11_UI_UX.server import chart_staging as cache,routes
from Section_13_Development.tests.test_chart_gateway import ChartGatewayTests
from Section_1_Global_Core.memory_storage.Storage import db

class StagedCharts(unittest.TestCase):
    def setUp(self):
        with cache._lock:cache._pages.clear()

    def test_bound_immutable_identity_checked_snapshots_keep_predecessors(self):
        page={'bars':[{'open_time':3}],'_analysis_rows':[{'open_time':1},{'open_time':2},{'open_time':3}]}
        key=cache.stage(('BTC','5m',0),page)
        self.assertNotIn('_analysis_rows',page)
        page['bars'][0]['open_time']=999
        self.assertIsNone(cache.take(key,('BTC','4h',0)))
        value=cache.take(key,('BTC','5m',0));self.assertEqual([r['open_time'] for r in value['bars']],[1,2,3])
        self.assertIsNone(cache.take(key,('BTC','5m',0)))
        for n in range(5):cache.stage((n,),{'_analysis_rows':[]})
        self.assertLessEqual(len(cache._pages),cache.CAPACITY)

    def test_expiry_and_large_windows_fall_back(self):
        with patch.object(cache.time,'monotonic',return_value=1):token=cache.stage((),{'_analysis_rows':[]})
        with patch.object(cache.time,'monotonic',return_value=100):self.assertIsNone(cache.take(token,()))
        self.assertIsNone(cache.stage((),{'_analysis_rows':[{}]*303}))

    def test_deferred_analysis_reuses_snapshot_without_repeating_main_read(self):
        fixture=ChartGatewayTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        with sqlite3.connect(db.klines_store.DB_PATH) as conn:
            conn.executemany('UPDATE klines SET close=? WHERE symbol=? AND interval=? AND open_time=?',[(close,'BTCUSDT','1m',t) for t,close in [(60000,10),(120000,11),(180000,12)]])
        db.write_features([dict(symbol='BTCUSDT',interval='1m',open_time=t,formula_version=3,di_plus=plus,di_minus=minus,di_spread=spread,adx=adx)
            for t,plus,minus,spread,adx in [(60000,25,10,15,20),(120000,45,20,25,21),(180000,10,15,5,22)]])
        query='symbol=BTCUSDT&interval=1m&limit=1&defer_overlays=1&defer_analysis=1&compact=1'
        code,page=routes.handle_get('/api/bars',query,None)
        self.assertEqual(code,200);token=page['analysis_token'];self.assertNotIn('_analysis_rows',page)
        with patch.object(db,'read_state_page',side_effect=AssertionError('duplicate feature read')):
            code,analysis=routes.handle_get('/api/chart_analysis',query+'&analysis_token='+token,None)
        self.assertEqual(code,200);self.assertEqual(analysis['read_timings']['features_ms'],0)
        full=db.read_state_page('BTCUSDT','1m',1,resolve_emas=True)
        self.assertEqual(analysis['bars'][0]['momentum']['signal_type'],'BUY')
        for actual,expected in zip(analysis['bars'],full['bars']):
            self.assertEqual(actual['open_time'],expected['open_time'])
            for field in ('momentum','confidence','opportunity','signal_context'):self.assertEqual(actual.get(field),expected.get(field))

    def test_wire_pruning_keeps_staged_evidence_private_and_intact(self):
        evidence={'side':'BUY','large':'x'*10000}
        rows=[dict(symbol='BTCUSDT',interval='1m',open_time=60000,time=60,client={'close_time':119999},features={'rsi':55},adcn={'analysis_snapshot':evidence})]
        snapshot={'bars':rows,'_analysis_rows':rows,'next_before':None,'history_pending':False}
        with patch.object(routes.db,'read_state_page',return_value=copy.deepcopy(snapshot)),patch.object(routes.db,'read_feature_progress',return_value={}),patch.object(routes.data_policy,'enabled',return_value=True):
            code,page=routes.handle_get('/api/bars','symbol=BTCUSDT&interval=1m&limit=2&defer_overlays=1&defer_analysis=1&compact=1',None)
        self.assertNotIn('analysis_snapshot',page['bars'][0]['adcn'])
        cached=next(iter(cache._pages.values()))[2]
        self.assertEqual(cached['bars'][0]['adcn']['analysis_snapshot'],evidence)
