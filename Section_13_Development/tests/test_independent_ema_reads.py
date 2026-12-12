import copy
import json
from pathlib import Path
import unittest
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import test_selective_features as fixtures
from test_complete_conversion import bar
from Section_1_Global_Core.memory_storage.Storage import ema_reads,db,features_store,klines_store
from Section_4_Features.execution.components import current_signature
from Section_4_Features.execution.engine import Engine
from Section_1_Global_Core import data_policy

class IndependentEMAReads(unittest.TestCase):
    raw_features=fixtures.SelectiveFeatures.raw_features
    def setUp(self):
        fixtures.SelectiveFeatures.setUp(self)
        self.policy={'epochs':{}}
        self.stack.enter_context(patch.object(data_policy,'read',return_value=self.policy))
        ema_reads._CACHE.clear()
        conn=features_store.open_db()
        with conn:
            conn.execute('UPDATE features SET ema50=999,current_structure=NULL')
            columns=['ema'+str(p) for p in ema_reads.PERIODS]+['current_structure']
            conn.execute('INSERT OR REPLACE INTO feature_replay_jobs VALUES (?,?,?,?,?,?,?,?)',('ETHUSDT','1m',current_signature(),self.clients[-1]['open_time'],-1,'[]',None,json.dumps(columns)))
        conn.close()

    def test_chart_gets_correct_emas_while_dependent_repair_stays_masked(self):
        before=features_store.DB_PATH.read_bytes()
        rows=db.read_state_page('ETHUSDT','1m',100,resolve_emas=True)['bars']
        self.assertEqual(rows[-1]['features']['ema50'],self.original[-1]['ema50'])
        self.assertIsNone(rows[-1]['features']['ema300'])
        self.assertIsNone(rows[-1]['features']['current_structure'])
        self.assertEqual(before,features_store.DB_PATH.read_bytes())
        conn=features_store.open_db()
        try:
            self.assertEqual(conn.execute('SELECT last_time FROM feature_replay_jobs').fetchone()[0],-1)
            self.assertEqual(conn.execute('SELECT ema50 FROM features ORDER BY open_time DESC LIMIT 1').fetchone()[0],999)
        finally:conn.close()

    def test_cold_ema_computation_does_not_hold_a_raw_database_reader(self):
        entered=threading.Event();release=threading.Event();original=ema_reads.State.step
        def slow(state,*args,**kwargs):
            if not entered.is_set():entered.set();release.wait(3)
            return original(state,*args,**kwargs)
        with patch.object(ema_reads.State,'step',slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(ema_reads.project,'ETHUSDT','1m',[self.clients[-1]['open_time']])
            self.assertTrue(entered.wait(2))
            try:
                conn=klines_store.open_db();conn.execute('PRAGMA busy_timeout=200')
                try:
                    with conn:conn.execute('UPDATE klines SET high=high+0.01 WHERE open_time=?',(self.clients[-1]['open_time'],))
                finally:conn.close()
            finally:release.set()
            self.assertIn(self.clients[-1]['open_time'],future.result(timeout=3))

    def test_async_request_returns_completed_projection_even_after_normal_poll_delay(self):
        entered=threading.Event();release=threading.Event()
        def work(*args):entered.set();release.wait(2);return {123:{'ema50':42}}
        with patch.object(ema_reads,'project',work):
            with ema_reads._JOBS_LOCK:ema_reads._JOBS.clear()
            started=time.monotonic()
            self.assertEqual(ema_reads.request('ETHUSDT','1m',[123]),{})
            self.assertLess(time.monotonic()-started,.2)
            self.assertTrue(entered.wait(1));release.set()
            with ema_reads._JOBS_LOCK:job=next(iter(ema_reads._JOBS.values()))
            job['future'].result(timeout=2);job['created']-=10
            self.assertEqual(ema_reads.request('ETHUSDT','1m',[123]),{123:{'ema50':42}})
            with ema_reads._JOBS_LOCK:futures=[j['future'] for j in ema_reads._JOBS.values()]
            for future in futures:future.result(timeout=2)

    def test_all_periods_match_full_engine_and_historical_pages(self):
        requested=[r['open_time'] for r in self.clients]
        values=ema_reads.project('ETHUSDT','1m',requested)
        for ref in self.original:
            for field in ema_reads.FIELDS:self.assertEqual(values[ref['open_time']][field],ref[field],field)
        older=ema_reads.project('ETHUSDT','1m',requested[40:80])
        self.assertEqual(older,{t:values[t] for t in requested[40:80]})

    def test_append_and_recent_correction_invalidate_or_extend_exactly(self):
        ema_reads.project('ETHUSDT','1m',[self.clients[-1]['open_time']])
        row=bar(220,130);db.write_klines([row])
        expected=self.engine.step(row)
        actual=ema_reads.project('ETHUSDT','1m',[row['open_time']])[row['open_time']]
        self.assertEqual(actual['ema50'],expected['ema50'])
        corrected=dict(row,close=160,high=162)
        conn=klines_store.open_db()
        with conn:conn.execute('UPDATE klines SET close=160,high=162 WHERE open_time=?',(row['open_time'],))
        conn.close()
        reference=Engine('ETHUSDT','1m')
        for client in self.clients+[corrected]:expected=reference.step(client)
        actual=ema_reads.project('ETHUSDT','1m',[row['open_time']])[row['open_time']]
        self.assertEqual(actual['ema50'],expected['ema50'])

    def test_live_ticks_fork_closed_state_and_do_not_fill_warmup(self):
        row=bar(220,130)
        first=ema_reads.preview('ETHUSDT','1m',row)
        other=ema_reads.preview('ETHUSDT','1m',dict(row,close=140))
        ref=copy.deepcopy(self.engine).step(row,is_confirmed=False,is_realtime=True)
        self.assertEqual(first['ema50'],ref['ema50'])
        self.assertNotEqual(first['ema50'],other['ema50'])
        self.assertEqual(first,ema_reads.preview('ETHUSDT','1m',row))
        self.assertIsNone(first['ema300'])
        self.assertEqual(ema_reads.preview('ETHUSDT','1m',bar(222,140)),{})

    def test_epoch_invalidates_old_history_and_checkpoint_cache_is_bounded(self):
        t=self.clients[-1]['open_time']
        old=ema_reads.project('ETHUSDT','1m',[t])[t]['ema50']
        conn=klines_store.open_db()
        with conn:conn.execute('UPDATE klines SET close=200 WHERE open_time=0')
        conn.close();self.policy['epochs']['symbol:ETHUSDT']=1
        new=ema_reads.project('ETHUSDT','1m',[t])[t]['ema50']
        self.assertNotEqual(old,new)
        self.assertLessEqual(max(len(p.points) for p in ema_reads._CACHE.values()),4096)

    def test_checkpoint_lookback_after_cache_eviction_matches_same_kernel(self):
        from Section_4_Features.features.trend import calculate_ema
        clients=self.clients+[bar(i,100+i%11) for i in range(220,5500)]
        db.write_klines(clients[220:])
        projected=ema_reads.project('ETHUSDT','1m',[b['open_time'] for b in clients])
        older=ema_reads.project('ETHUSDT','1m',[b['open_time'] for b in clients[:100]])
        states=[{} for _ in ema_reads.PERIODS]
        for client in clients:
            expected=[calculate_ema(s,client['close'],n) for s,n in zip(states,ema_reads.PERIODS)]
            if client['open_time'] in older:
                for n,value in zip(ema_reads.PERIODS,expected):
                    actual=older[client['open_time']]['ema'+str(n)]
                    self.assertEqual(actual,None if value!=value else value)
        self.assertEqual(projected[clients[-1]['open_time']]['ema50'],expected[2])
        self.assertLessEqual(max(len(p.points) for p in ema_reads._CACHE.values()),4096)

    def test_new_older_backfill_reseeds_from_actual_first_close(self):
        conn=klines_store.open_db()
        with conn:conn.execute('DELETE FROM klines WHERE open_time<?',(5*60000,))
        conn.close()
        t=self.clients[-1]['open_time']
        before=ema_reads.project('ETHUSDT','1m',[t])[t]['ema50']
        db.write_klines(self.clients[:5])
        after=ema_reads.project('ETHUSDT','1m',[t])[t]['ema50']
        self.assertNotEqual(before,after)
        self.assertEqual(after,self.original[-1]['ema50'])
