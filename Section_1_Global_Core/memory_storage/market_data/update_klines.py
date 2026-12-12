"""
================================================================================
MARKET DATA — Incremental Kline Updater
================================================================================

Keeps market_data/klines.db fresh. Called from the live runner each cycle.

Caught-up pairs respect interval boundaries. Historical pages keep progressing
between interval boundaries; recent snapshots are refreshed once per bucket.

INVARIANT:
    Every stored candle has close_time < now_ms, where now_ms is
    measured at the moment _insert validates the candle.
================================================================================
"""

from __future__ import annotations

from Section_1_Global_Core import data_policy
from Section_1_Global_Core.memory_storage.Storage import klines_store

import sqlite3
import threading
from contextvars import ContextVar
from datetime import datetime, timezone
import time
import urllib.request
import urllib.parse
import json as _json
from pathlib import Path


from ...paths import data_path
DB_PATH = data_path('storage/klines.db',(
    Path(__file__).resolve().parent.parent
    / "Storage"
    / "klines.db"
))

SYMBOLS = ["BTCUSDT", "SUIUSDT"]

INTERVALS = [
    "1m", "3m", "5m", "15m", "30m",
    "1h", "2h", "4h", "6h", "8h", "12h",
    "1d", "3d", "1w", "1M",
]

INTERVAL_MS = {
    "1m":   60_000,
    "3m":   180_000,
    "5m":   300_000,
    "15m":  900_000,
    "30m":  1_800_000,
    "1h":   3_600_000,
    "2h":   7_200_000,
    "4h":   14_400_000,
    "6h":   21_600_000,
    "8h":   28_800_000,
    "12h":  43_200_000,
    "1d":   86_400_000,
    "3d":   259_200_000,
    "1w":   604_800_000,
    "1M":   2_592_000_000,
}

BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"

# Audit is best-effort on every update_all(); if it fails, ingest is not blocked.
try:
    from Section_1_Global_Core.memory_storage.Audit import audit_runner as _audit_runner
except Exception:
    _audit_runner = None
PAGE_LIMIT = 1000


_LAST_UPDATE_MS = {}
LAST_AUDIT = None
_DOWNLOAD_CURSOR = 0
_HISTORY_CURSORS = {}
_HISTORY_PHASE = 0
_LATEST_UPDATE_MS = {}


def _open_db():
    return sqlite3.connect(str(DB_PATH), timeout=10)


def _last_stored_open_time(conn, symbol, interval):
    cur = conn.execute(
        "SELECT MAX(open_time) FROM klines WHERE symbol=? AND interval=?",
        (symbol, interval),
    )
    row = cur.fetchone()
    return row[0] if row and row[0] is not None else None


_REQUEST_TIMEOUT = ContextVar("kline_request_timeout", default=15.0)
_REQUEST_DEADLINE = ContextVar("kline_request_deadline", default=None)


def _fetch(symbol, interval, start_ms):
    params = {
        "symbol": symbol,
        "interval": interval,
        "limit": PAGE_LIMIT,
    }
    if start_ms is not None:params["startTime"]=int(start_ms)
    url = BINANCE_KLINES_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "ScalpV1-UP/1.0"})
    timeout=_REQUEST_TIMEOUT.get()
    deadline=_REQUEST_DEADLINE.get()
    if deadline is not None:
        timeout=min(timeout,deadline-time.monotonic())
        if timeout<=0:raise TimeoutError("Candle download stage budget exhausted")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return _json.loads(resp.read().decode("utf-8"))


def _insert(conn, symbol, interval, page, now_ms):
    return klines_store.insert_binance_page(conn, symbol, interval, page, now_ms)



def _pair_epoch(symbol,interval):
    epochs=data_policy.read()['epochs']
    return epochs.get(f'symbol:{symbol}',0),epochs.get(f'interval:{interval}',0)


def _reconcile_recent_prefix(conn,symbol,interval,cursor,now_ms,epoch):
    """Advance a stale live-gap cursor only across actually stored contiguous bars.

    Latest-page ingestion can already have filled the entire interruption. MAX
    alone cannot prove that; verify the closed path from the prior prefix first.
    """
    from Section_1_Global_Core import work_priority
    if now_ms-cursor>work_priority.recent_recovery_window(interval):return cursor
    previous=conn.execute('SELECT open_time,close_time FROM klines WHERE symbol=? AND interval=? AND open_time<? ORDER BY open_time DESC LIMIT 1',(symbol,interval,cursor)).fetchone()
    if not previous:return cursor
    expected=previous[1]+1;last=None;gap=False
    for opened,closed in conn.execute('SELECT open_time,close_time FROM klines WHERE symbol=? AND interval=? AND open_time>=? AND close_time<? ORDER BY open_time LIMIT ?',(symbol,interval,expected,now_ms,PAGE_LIMIT)):
        if opened!=expected or closed<opened:gap=True;break
        last=(opened,closed);expected=closed+1
    if not last or last[0]+1<=cursor:return cursor
    with data_policy.locked():
        if not data_policy.enabled(symbol,interval) or epoch!=_pair_epoch(symbol,interval):return cursor
        current=klines_store.history_cursor(conn,symbol,interval)
        if current!=cursor:return current
        with conn:
            if not gap and now_ms-last[1]<2*INTERVAL_MS[interval]:
                conn.execute('DELETE FROM history_progress WHERE symbol=? AND interval=?',(symbol,interval))
                print(f'[update_klines] {symbol} {interval}: verified contiguous recent gap is complete',flush=True)
                return None
            conn.execute('UPDATE history_progress SET next_open_time=? WHERE symbol=? AND interval=?',(last[0]+1,symbol,interval))
    return last[0]+1


_PAIR_LOCKS={}
_PAIR_LOCK_GUARD=threading.Lock()


def update_one(symbol, interval, conn, *, latest_only=False):
    # History and live ingestion may share a pair, but never advance its cursor
    # simultaneously. Network I/O holds only this pair lock, not the writer lock.
    with _PAIR_LOCK_GUARD:lock=_PAIR_LOCKS.setdefault((symbol,interval),threading.RLock())
    if not latest_only:
        if not lock.acquire(blocking=False):return 0 # History yields to live I/O.
        try:return _update_one(symbol,interval,conn,latest_only=False)
        finally:lock.release()
    with lock:return _update_one(symbol,interval,conn,latest_only=latest_only)


def _update_one(symbol, interval, conn, *, latest_only=False):
    """
    Update one (symbol, interval). Returns rows inserted.

    Fetch at most once per interval *bucket*. A new fetch is triggered
    as soon as wall-clock time crosses into the next interval bucket,
    which is the first moment the newly-closed bar is available.

    Never raises on network errors — logs and returns 0.
    The next cycle retries.
    """
    now_ms = int(time.time() * 1000)
    key = (symbol, interval)
    epoch=_pair_epoch(symbol,interval)
    step = INTERVAL_MS[interval]

    if not data_policy.enabled(symbol, interval):
        return 0
    klines_store.ensure_history_progress(conn)
    stored = _last_stored_open_time(conn, symbol, interval)
    wait=klines_store.first_close_waits(conn,now_ms).get(key) if stored is None else None
    if stored is None and wait is not None:return 0
    if stored is not None:klines_store.clear_first_close_wait(conn,symbol,interval)
    if stored is None:_LATEST_UPDATE_MS.pop(key,None)
    cursor=klines_store.history_cursor(conn,symbol,interval)
    last_ms = _LAST_UPDATE_MS.get(key) if stored is not None else None
    if cursor is None and last_ms is not None and last_ms//step==now_ms//step and not (latest_only and _current_due(conn,symbol,interval,now_ms)):return 0
    from .download_binance_history import FALLBACK_START_MS
    start_ms=cursor if cursor is not None else stored+1 if stored is not None else FALLBACK_START_MS
    total=0
    if latest_only and stored is None:return 0
    # Keep the historical cursor separate from MAX(open_time) before adding a
    # current page. Otherwise a recent page would permanently skip older history.
    behind=stored is None or now_ms-stored>2*step
    if cursor is None and behind:
        with data_policy.locked():
            if not data_policy.enabled(symbol,interval) or epoch!=_pair_epoch(symbol,interval):return 0
            conn.execute('INSERT OR IGNORE INTO history_progress VALUES (?,?,?)',(symbol,interval,start_ms));conn.commit()
        cursor=start_ms
    if latest_only and cursor is not None:
        # Existing latest pages may already contain the interrupted tail. Check
        # that path before downloading another large latest-page response.
        cursor=_reconcile_recent_prefix(conn,symbol,interval,cursor,now_ms,epoch)
        if cursor is None:start_ms=stored+1
    if cursor is not None and (_LATEST_UPDATE_MS.get(key,-1)//step!=now_ms//step or latest_only and _current_due(conn,symbol,interval,now_ms)):
        try:
            latest=_fetch(symbol,interval,None)
            with data_policy.locked():
                if not data_policy.enabled(symbol,interval) or epoch!=_pair_epoch(symbol,interval):return 0
                total+=_insert(conn,symbol,interval,latest,now_ms)
            _LATEST_UPDATE_MS[key]=now_ms
            if latest:print(f'[update_klines] {symbol} {interval}: recent closed candles refreshed; history cursor retained',flush=True)
        except Exception as error:
            print(f'[update_klines] {symbol} {interval}: latest refresh error: {error}',flush=True)

    if latest_only and cursor is not None:
        cursor=_reconcile_recent_prefix(conn,symbol,interval,cursor,now_ms,epoch)
        if cursor is None:
            _LAST_UPDATE_MS[key]=now_ms
            return total
        from Section_1_Global_Core import work_priority
        if now_ms-cursor>work_priority.recent_recovery_window(interval):return total
        # One bounded page closes a recent interruption on any active coin;
        # years-old historical paging remains with the pipeline's bulk owner.
        start_ms=cursor

    try:
        page = _fetch(symbol, interval, start_ms)
    except Exception as e:
        print("[update_klines] " + symbol + " " + interval + ": fetch error: " + str(e), flush=True)
        return total

    if not page:
        _LAST_UPDATE_MS[key] = now_ms
        return total

    now_ms = int(time.time() * 1000)
    with data_policy.locked():
        if not data_policy.enabled(symbol, interval) or epoch!=_pair_epoch(symbol,interval):
            return total
        n = _insert(conn, symbol, interval, page, now_ms)
        closed=[row for row in page if int(row[6])<now_ms]
        if stored is None and len(page)==1 and not closed and int(page[0][0])<=now_ms<=int(page[0][6]):
            klines_store.record_first_close_wait(conn,symbol,interval,int(page[0][0]),int(page[0][6]),now_ms)
            print(f'[update_klines] {symbol} {interval}: source has only its first forming candle; waiting until {int(page[0][6])+1}')
        if closed:klines_store.clear_first_close_wait(conn,symbol,interval)
        if cursor is not None and not closed and page and int(page[0][6])>=now_ms:
            with conn:conn.execute('DELETE FROM history_progress WHERE symbol=? AND interval=?',(symbol,interval))
        if cursor is not None and closed:
            next_time=int(closed[-1][0])+1
            with conn:
                conn.execute('UPDATE history_progress SET next_open_time=? WHERE symbol=? AND interval=?',(next_time,symbol,interval))
                # Short pages finish historical catch-up only when they approach
                # the current exchange boundary (not on a transient old page).
                if (len(page)<PAGE_LIMIT or int(page[-1][6])>=now_ms) and now_ms-int(closed[-1][6])<2*step:
                    conn.execute('DELETE FROM history_progress WHERE symbol=? AND interval=?',(symbol,interval))
    # A full page can mean backlog; continue next cycle rather than waiting
    # an entire 1w/1M interval. Throttle only when caught up.
    if len(page) < PAGE_LIMIT or int(page[-1][6]) >= now_ms:
        _LAST_UPDATE_MS[key] = now_ms
    else:
        _LAST_UPDATE_MS.pop(key, None)
    if n > 0:
        print("[update_klines] " + symbol + " " + interval + ": +" + str(n) + " bars", flush=True)
    return total+n


def _current_due(conn, symbol, interval, now_ms):
    """Only fetch when another fully closed candle can exist (UTC calendar months)."""
    row=conn.execute('SELECT close_time FROM klines WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 1',(symbol,interval)).fetchone()
    if not row:return False  # Cold initialization belongs to the history lane.
    next_open=row[0]+1
    if interval=='1M':
        dt=datetime.fromtimestamp(next_open/1000,timezone.utc)
        next_close=int(datetime(dt.year+(dt.month==12),dt.month%12+1,1,tzinfo=timezone.utc).timestamp()*1000)
    else:next_close=next_open+INTERVAL_MS[interval]
    return now_ms>=next_close


def _bounded_update(symbol,interval,conn,deadline,**kwargs):
    remaining=deadline-time.monotonic()
    if remaining<=0:return 0
    token=_REQUEST_TIMEOUT.set(min(2.0,remaining))
    deadline_token=_REQUEST_DEADLINE.set(deadline)
    try:return update_one(symbol,interval,conn,**kwargs)
    finally:
        _REQUEST_TIMEOUT.reset(token)
        _REQUEST_DEADLINE.reset(deadline_token)


def update_all(*, max_pairs=512, time_budget=2.0, symbols=None, include_recent=True, include_history=True):
    """
    Update a bounded round-robin slice of pairs. Returns total bars inserted.

    Network timeouts are bounded by the remaining stage budget.

    Safe to call every runner cycle. Interval-boundary tracking means
    caught-up pairs are queried at most once per bar period; history keeps paging.
    """
    global LAST_AUDIT, _DOWNLOAD_CURSOR, _HISTORY_PHASE
    LAST_AUDIT = None
    if not DB_PATH.exists():
        return 0

    conn = _open_db()
    total = 0
    try:
        from Section_1_Global_Core import work_priority
        symbols=data_policy.active_symbols() if symbols is None else list(symbols);intervals=data_policy.active_intervals()
        pairs=[(symbol,interval) for symbol in symbols for interval in intervals]
        deadline=time.monotonic()+time_budget
        visited=0
        # Current candles for every existing symbol take priority. A separate cursor
        # prevents a large history owner from delaying their interval-boundary refresh.
        refresh_deadline=deadline if not include_history else time.monotonic()+time_budget/2
        for _ in range(min(max_pairs,len(pairs)) if include_recent else 0):
            symbol,interval=pairs[_DOWNLOAD_CURSOR%len(pairs)]
            _DOWNLOAD_CURSOR+=1;visited+=1
            if _current_due(conn,symbol,interval,int(time.time()*1000)):
                total+=_bounded_update(symbol,interval,conn,refresh_deadline,latest_only=True)
            if time.monotonic()>=refresh_deadline:break
        owner=work_priority.work_symbol(symbols,intervals) if include_history else None
        # Alternate who goes first: one slow request may exceed the soft time
        # budget, but cannot permanently deny either bulk or background work.
        order=('background','owner') if _HISTORY_PHASE%2==0 else ('owner','background')
        if include_history:_HISTORY_PHASE+=1
        for phase in order if include_history else ():
            if time.monotonic()>=deadline:break
            if phase=='background':
                service=work_priority.service_pair(symbols,intervals,owner,'downloads')
                if service:
                    print(f'[update_klines] background history turn: {service[0]} {service[1]}',flush=True)
                    total+=_bounded_update(*service,conn,deadline)
            elif owner is not None:
                cursor=_HISTORY_CURSORS.get(owner,0)
                for _ in range(min(max_pairs,len(intervals))):
                    interval=intervals[cursor%len(intervals)];cursor+=1
                    total+=_bounded_update(owner,interval,conn,deadline)
                    if time.monotonic()>=deadline:break
                _HISTORY_CURSORS[owner]=cursor
        print(f'[update_klines] current refresh: {visited}/{len(pairs)} pairs; history symbol={owner}; yielding to features',flush=True)
    finally:
        conn.close()

    # Bounded audit after ingest. Full verification/repairs are a separate run.
    if _audit_runner is not None and total > 0:
        try:
            print("[audit] recent-row audit starting",flush=True)
            manifest = _audit_runner.run_fast(sample_rows_per_pair=10)
            LAST_AUDIT = manifest.get('summary') or _audit_runner.summarize(manifest)
            print('[audit] '+_json.dumps(LAST_AUDIT,sort_keys=True),flush=True)
        except Exception as e:
            LAST_AUDIT = {"pass":None,"error":str(e)}
            print("[update_klines] audit warning:", e, flush=True)

    return total


__all__ = ["update_all", "update_one", "SYMBOLS", "INTERVALS"]
