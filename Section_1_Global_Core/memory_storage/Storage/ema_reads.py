"""Exact EMA read projection, independent of wide feature repair.

Read-only raw snapshots; bounded in-process checkpoints, no second writer or job.
Only EMA and previous-EMA columns are certified. Other repaired fields stay masked.
Raw corrections/deletions use the existing data-policy epochs; append/backfill and
recent exchange corrections are additionally checked against the stored prefix.
"""
from bisect import bisect_left
from collections import OrderedDict,deque
import copy
import math
from pathlib import Path
import sqlite3
import threading
import time

PERIODS=(7,25,50,100,200,300)
FIELDS=frozenset([f'ema{p}' for p in PERIODS]+[f'prev_ema{p}' for p in PERIODS])
_CACHE=OrderedDict()
_LOCK=threading.RLock()
STRIDE=2048


class State:
    def __init__(self):
        self.time=-1;self.close_time=None;self.rows=0;self.count=0;self.seed=[]
        self.values=[None]*6;self.tail=deque(maxlen=16)
    def step(self,row,lengths,*,emit=True):
        stamp,close,close_time=row
        largest=max(lengths)
        previous=list(self.values) if emit else None
        if close is not None and math.isfinite(close):
            self.count+=1
            if self.count<=largest:self.seed.append(close)
            for i,length in enumerate(lengths):
                if self.values[i] is None:
                    if self.count==length:self.values[i]=sum(self.seed)/length
                else:
                    alpha=2/(length+1)
                    self.values[i]=alpha*close+(1-alpha)*self.values[i]
        if self.count==largest:self.seed=[]
        self.time=stamp;self.close_time=close_time;self.rows+=1;self.tail.append(tuple(row))
        if not emit:return None
        return {**{f'ema{p}':v for p,v in zip(PERIODS,self.values)},
                **{f'prev_ema{p}':v for p,v in zip(PERIODS,previous)}}


class Prefix:
    def __init__(self):
        self.head=State();self.points=OrderedDict();self.checkpoints=[State()]
        self.lock=threading.RLock();self.first=None


def _lengths():
    from Section_4_Features.execution.components import desired_parameters
    p=desired_parameters()
    return tuple(p[f'ema{n}Len'] for n in PERIODS)


def project(symbol,interval,times):
    from Section_1_Global_Core import data_policy
    with data_policy.snapshot_guard(timeout=1):return _project(symbol,interval,times)


def _project(symbol,interval,times):
    """Return exact EMA cells for requested closed raw candle identities."""
    from . import klines_store
    from Section_1_Global_Core import data_policy
    times=sorted(set(times))
    if not times or not Path(klines_store.DB_PATH).is_file():return {}
    lengths=_lengths();policy=data_policy.read()['epochs']
    path=Path(klines_store.DB_PATH).resolve();identity=path.stat()
    key=(str(path),identity.st_dev,identity.st_ino,symbol,interval,lengths,
         policy.get('symbol:'+symbol,0),policy.get('interval:'+interval,0))
    with _LOCK:
        prefix=_CACHE.get(key)
        if prefix is None:prefix=Prefix();_CACHE[key]=prefix
        _CACHE.move_to_end(key)
        while len(_CACHE)>32:_CACHE.popitem(last=False)
    with prefix.lock:
        conn=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3)
        try:
            conn.execute('BEGIN')
            first=conn.execute('SELECT open_time FROM klines WHERE symbol=? AND interval=? ORDER BY open_time LIMIT 1',(symbol,interval)).fetchone()
            if first is None:return {}
            rebuild=prefix.first is not None and prefix.first!=first[0]
            if prefix.head.time>=0 and not rebuild:
                count=conn.execute('SELECT COUNT(*) FROM klines WHERE symbol=? AND interval=? AND open_time<=?',(symbol,interval,prefix.head.time)).fetchone()[0]
                tail=conn.execute('SELECT open_time,close,close_time FROM klines WHERE symbol=? AND interval=? AND open_time<=? ORDER BY open_time DESC LIMIT 16',(symbol,interval,prefix.head.time)).fetchall()[::-1]
                rebuild=count!=prefix.head.rows or tail!=list(prefix.head.tail)
            if rebuild:prefix.head=State();prefix.points.clear();prefix.checkpoints=[State()]
            prefix.first=first[0]
            if all(t in prefix.points for t in times):return {t:dict(prefix.points[t]) for t in times}
            start=times[0]
            if prefix.head.time<start:state=copy.deepcopy(prefix.head)
            else:
                stamps=[s.time for s in prefix.checkpoints]
                state=copy.deepcopy(prefix.checkpoints[max(0,bisect_left(stamps,start)-1)])
            wanted=set(times);result={};now=int(time.time()*1000)
            cursor=conn.execute('SELECT open_time,close,close_time FROM klines WHERE symbol=? AND interval=? AND open_time>? AND open_time<=? AND close_time<? ORDER BY open_time',(symbol,interval,state.time,times[-1],now))
            while True:
                rows=cursor.fetchmany(8192)
                if not rows:break
                for row in rows:
                    values=state.step(row,lengths,emit=row[0] in wanted)
                    if state.rows%STRIDE==0 and state.time>prefix.checkpoints[-1].time:
                        prefix.checkpoints.append(copy.deepcopy(state))
                    if row[0] in wanted:
                        result[row[0]]=values;prefix.points[row[0]]=values
                        prefix.points.move_to_end(row[0])
                        while len(prefix.points)>4096:prefix.points.popitem(last=False)
            if state.time>prefix.head.time:prefix.head=state
            return result
        finally:conn.close()


def overlay(symbol,interval,bars):
    """Overlay only base EMAs, leaving dependent feature invalidation intact."""
    values=project(symbol,interval,[b['open_time'] for b in bars if not b.get('provisional')])
    for bar in bars:
        if bar['open_time'] in values:
            bar['features']={**(bar.get('features') or {}),**values[bar['open_time']]}
    return values


def preview(symbol,interval,client):
    """Fork exact closed EMA state; ticks never advance the committed prefix."""
    from . import klines_store
    path=Path(klines_store.DB_PATH)
    if not path.is_file():return {}
    conn=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
    try:prior=conn.execute('SELECT open_time,close_time FROM klines WHERE symbol=? AND interval=? AND open_time<? ORDER BY open_time DESC LIMIT 1',(symbol,interval,client['open_time'])).fetchone()
    finally:conn.close()
    if not prior or prior[1]+1!=client['open_time']:return {}
    closed=project(symbol,interval,[prior[0]]).get(prior[0])
    if closed is None:return {}
    # During warm-up the prefix's seed state, rather than an unavailable value,
    # is necessary. Locate its independently validated exact state at prior.
    from Section_1_Global_Core import data_policy
    lengths=_lengths();epochs=data_policy.read()['epochs'];resolved=path.resolve();identity=resolved.stat()
    key=(str(resolved),identity.st_dev,identity.st_ino,symbol,interval,lengths,epochs.get('symbol:'+symbol,0),epochs.get('interval:'+interval,0))
    with _LOCK:prefix=_CACHE.get(key)
    if prefix is None:return {}
    with prefix.lock:
        if prefix.head.time!=prior[0]:return {} # Never reuse a future state.
        state=copy.deepcopy(prefix.head)
    return state.step((client['open_time'],client['close'],client['close_time']),lengths)
