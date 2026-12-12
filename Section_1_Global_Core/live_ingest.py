"""Independent recent-candle lane: bounded parallel I/O, coordinated DB writes.

Feature replay never owns this lane's clock. Existing update_one retains closed
candle validation, source epochs and history cursors; its writes share Core locks.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import json
import threading
import time
from . import data_policy,view_priority
from .paths import data_path
from .memory_storage.market_data import update_klines as source


class LiveIngest:
    def __init__(self,symbols,*,workers=4,clock=time.time):
        self.symbols=symbols;self.clock=clock;self.workers=workers
        self.pool=ThreadPoolExecutor(max_workers=workers,thread_name_prefix='live-candles')
        self.stop_event=threading.Event();self.inflight={};self.next_check={};self.failures={}
        self.cursor=0;self.pending=True;self.inserted=0;self.mutex=threading.Lock();self.thread=None
        self.last_report=0
        self.report=data_path('state/live_ingest.json',source.DB_PATH.parent/'live_ingest.json')

    def start(self):
        self.thread=threading.Thread(target=self.run,name='live-ingest',daemon=True);self.thread.start()

    def fetch(self,pair):
        conn=source._open_db()
        try:
            # Network latency is bounded per request, independently of replay.
            # The former two-second whole-lane slice repeatedly cut TLS reads.
            timeout=source._REQUEST_TIMEOUT.set(6.)
            deadline=source._REQUEST_DEADLINE.set(time.monotonic()+8.)
            try:count=source.update_one(*pair,conn,latest_only=True)
            finally:
                source._REQUEST_TIMEOUT.reset(timeout);source._REQUEST_DEADLINE.reset(deadline)
            due=source._current_due(conn,*pair,int(self.clock()*1000))
            row=conn.execute('SELECT close_time FROM klines WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 1',pair).fetchone()
            next_check=self.clock()+2
            if row and not due:
                stamp=row[0]+1
                if pair[1]=='1M':
                    dt=datetime.fromtimestamp(stamp/1000,timezone.utc)
                    stamp=int(datetime(dt.year+(dt.month==12),dt.month%12+1,1,tzinfo=timezone.utc).timestamp()*1000)
                else:stamp+=source.INTERVAL_MS[pair[1]]
                next_check=stamp/1000+.25
            return count,due,next_check
        finally:conn.close()

    def step(self):
        now=self.clock()
        if not source.DB_PATH.is_file():
            self.pending=False
            return # Cold database creation belongs to the initialization lane.
        for pair,future in list(self.inflight.items()):
            if not future.done():continue
            del self.inflight[pair]
            try:
                count,due,next_check=future.result()
                with self.mutex:self.inserted+=count
                if due:
                    n=self.failures.get(pair,0)+1;self.failures[pair]=n
                    self.next_check[pair]=now+min(30,2**min(n,5))
                else:self.failures.pop(pair,None);self.next_check[pair]=next_check
            except Exception as error:
                self.next_check[pair]=now+5
                print(f'[live-ingest] {pair[0]} {pair[1]}: {error}; retrying',flush=True)
        # The cohort already filters symbols. update_one revalidates policy at
        # commit; do not reread the registry hundreds of times per pump tick.
        pairs=[(s,t) for s in list(self.symbols()) for t in data_policy.active_intervals()]
        active=set(pairs)
        # A newly opened chart gets the next available I/O slot, without enabling
        # inactive pairs or repeatedly downloading an already fresh bucket.
        for pair in view_priority.pairs():
            if len(self.inflight)>=self.workers:break
            if pair in active and pair not in self.inflight and now>=self.next_check.get(pair,0):
                self.inflight[pair]=self.pool.submit(self.fetch,pair)
        for _ in range(len(pairs)):
            if self.stop_event.is_set() or len(self.inflight)>=self.workers:break
            pair=pairs[self.cursor%len(pairs)];self.cursor+=1
            if pair in self.inflight or now<self.next_check.get(pair,0):continue
            self.inflight[pair]=self.pool.submit(self.fetch,pair)
        self.pending=bool(self.inflight) or any(now>=self.next_check.get(p,0) for p in pairs)
        if now-self.last_report>=10:
            self.last_report=now
            value={'updated':now,'inflight':len(self.inflight),'pending':self.pending,
                   'retry_pairs':[list(p) for p in self.failures],'lane':'independent live candles'}
            self.report.parent.mkdir(parents=True,exist_ok=True)
            temporary=self.report.with_suffix('.tmp');temporary.write_text(json.dumps(value));temporary.replace(self.report)

    def drain(self):
        with self.mutex:count=self.inserted;self.inserted=0;return count

    def run(self):
        print('[live-ingest] independent lane started; four bounded request workers; Core-coordinated commits',flush=True)
        while not self.stop_event.is_set():
            try:self.step()
            except Exception as error:print(f'[live-ingest] retry: {error}',flush=True)
            self.stop_event.wait(.25)

    def close(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=4)
        self.pool.shutdown(wait=False,cancel_futures=True)
