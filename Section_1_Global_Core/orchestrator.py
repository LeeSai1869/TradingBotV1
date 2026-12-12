# ============================================================
# section_1_9_orchestrator.py
# Global Core — the loop.
# ============================================================
#
# Responsibilities:
#   1. Ingest new klines from Binance -> klines.db
#   2. Audit them
#   3. Emit BarEvent to every processor listed in processors.json
#   4. Sleep, repeat
#
# HARD RULES:
#   - Never imports from Section_2..Section_13 directly.
#   - Processors are loaded by string from processors.json.
#   - If processors.json is missing or empty, the loop still runs
#     (ingest + audit only). This lets Global Core operate with
#     no downstream sections.
# ============================================================

from __future__ import annotations

import importlib
import json
import signal as _signal
import sys
import time
import traceback
from dataclasses import dataclass
from pathlib import Path


_HERE = Path(__file__).resolve().parent

from Section_1_Global_Core.memory_storage.market_data.update_klines import (
    update_all as update_klines_all,
    INTERVAL_MS as _KLINES_INTERVAL_MS,
    INTERVALS as _KLINES_INTERVALS,
)
from Section_1_Global_Core.memory_storage.market_data import update_klines as _ingest
from Section_1_Global_Core.memory_storage.Storage import klines_store
from Section_1_Global_Core.memory_storage.Audit import audit_runner
from Section_1_Global_Core.Symbols import symbols as sym
from Section_1_Global_Core import data_policy


# ------------------------------------------------------------
# Config
# ------------------------------------------------------------

PROCESSORS_FILE = _HERE / "processors.json"
from .paths import data_path
STATE_FILE = data_path('state/runner.json',_HERE / 'section_1_9_state.json')
DEFAULT_POLL_SECONDS = 1


# ------------------------------------------------------------
# BarEvent — the packet Global Core sends to processors
# ------------------------------------------------------------

@dataclass(frozen=True)
class BarEvent:
    symbol: str
    timeframe: str
    open_time: int
    close_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


# ------------------------------------------------------------
# Processor loading
# ------------------------------------------------------------

def _load_processors() -> list:
    """Read processors.json and import each module's function.

    Returns a list of (name, callable). Missing modules are logged
    and skipped — Global Core stays running regardless.
    """
    if not PROCESSORS_FILE.exists():
        print("[orchestrator] no processors.json — running ingest+audit only",
              flush=True)
        return []

    cfg = json.loads(PROCESSORS_FILE.read_text(encoding="utf-8"))
    out = []
    for entry in cfg.get("processors", []):
        mod_path = entry.get("module")
        fn_name = entry.get("function", "process_bar")
        try:
            mod = importlib.import_module(mod_path)
        except Exception as e:
            print(f"[orchestrator] cannot import {mod_path}: {e}", flush=True)
            continue
        fn = getattr(mod, fn_name, None)
        if fn is None:
            print(f"[orchestrator] {mod_path} has no {fn_name}()", flush=True)
            continue
        out.append((f"{mod_path}.{fn_name}", fn))
    print(f"[orchestrator] loaded {len(out)} processors", flush=True)
    return out


# ------------------------------------------------------------
# State
# ------------------------------------------------------------

def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {}  # {f"{symbol}|{interval}": last_closed_open_time_ms}


def _save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n")
    tmp.replace(STATE_FILE)


# ------------------------------------------------------------
# Fetch new closed bars
# ------------------------------------------------------------

def _fetch_bars_since(symbol: str, interval: str, since_open_ms: int):
    conn = klines_store.open_db()
    try:
        if since_open_ms is None or since_open_ms < 0:
            # First sight — return the last bar so the caller can seed the
            # state baseline. Do NOT fire events for it.
            rows = klines_store.read_last_n(conn, symbol, interval, 1)
            return [
                (r[2], r[8], r[3], r[4], r[5], r[6], r[7])
                for r in rows
            ]
        rows = klines_store.read_after_page(conn, symbol, interval, since_open_ms, 200)
        return [
            (r[2], r[8], r[3], r[4], r[5], r[6], r[7])
            for r in rows
        ]
    finally:
        conn.close()


# ------------------------------------------------------------
# Orchestrator
# ------------------------------------------------------------

class GlobalCoreOrchestrator:
    def __init__(self, *, poll_seconds: int = DEFAULT_POLL_SECONDS):
        self.poll_seconds = poll_seconds
        self._stop = False
        self._processors = _load_processors()
        self._state = _load_state()
        from .pipeline_scheduler import PipelineScheduler
        self._pipeline = PipelineScheduler.create(self._processors, self._state)
        self._event_cursor = 0
        self.event_pair_limit = 12
        self.event_time_budget = 2.0

    def stop(self):
        self._stop = True

    # -- one cycle --
    def cycle(self):
        from Section_1_Global_Core.Symbols import daily_refresh
        daily_refresh.tick()
        t0 = time.time()

        # 1) Ingest
        print("[orchestrator] download phase starting",flush=True)
        try:
            inserted = self._pipeline.download() if self._pipeline else update_klines_all()
        except Exception as e:
            print(f"[orchestrator] ingest error: {e}", flush=True)
            traceback.print_exc()
            inserted = 0

        # 2) Audit is owned by update_all() after ingest.
        #    Report the actual result; not-run/error must never become True.
        audit_pass = (_ingest.LAST_AUDIT or {}).get("pass")
        # Feature replay progresses even when this interval has no new candles.
        # Each processor owns a bounded budget; downloads stay in this runner.
        maintained = set()
        maintenance_rows={}
        for name, fn in ([] if self._pipeline else self._processors):
            module_name = name.rsplit('.', 1)[0]
            if module_name in maintained:
                continue
            maintained.add(module_name)
            try:
                module = importlib.import_module(module_name)
            except ModuleNotFoundError:
                continue  # Ad-hoc callable processors need no module maintenance.
            maintenance = getattr(module, 'maintenance', None)
            if maintenance:
                try:
                    completed=maintenance(data_policy.active_symbols(), data_policy.active_intervals())
                    maintenance_rows[module_name]=completed if isinstance(completed,int) else 0
                except Exception as error:
                    print(f'[orchestrator] maintenance failed {module_name}; continuing other processors and pairs: {error}',flush=True)
                    traceback.print_exc()

        if self._pipeline:
            try:
                maintenance_rows = self._pipeline.maintain()
            except Exception as error:
                print(f'[orchestrator] pipeline maintenance failed; retry next cycle: {error}',flush=True)
                traceback.print_exc()

        # 3) Process new bars
        #
        # IMPORTANT:
        #  - State advances for every (symbol, interval) even when
        #    no processors are configured. This means the FIRST run
        #    seeds the baseline (no events fired), and later runs
        #    fire events only on genuinely new bars.
        #  - On first sight of a pair, we record the latest closed
        #    bar as baseline and fire nothing. Processors start
        #    receiving events from the NEXT bar forward.
        events_fired = 0
        event_pairs=[(symbol,interval) for symbol in data_policy.active_symbols()
                     for interval in data_policy.active_intervals()]
        event_deadline=time.monotonic()+self.event_time_budget
        for visited in range(min(self.event_pair_limit,len(event_pairs))):
            if visited and time.monotonic()>=event_deadline:break
            s,iv=event_pairs[self._event_cursor%len(event_pairs)]
            self._event_cursor+=1
            key = f"{s}|{iv}"
            epochs = data_policy.read()['epochs']
            epoch = [epochs.get(f'symbol:{s}', 0), epochs.get(f'interval:{iv}', 0)]
            seen = self._state.setdefault('__epochs__', {})
            if seen.get(key, [0, 0]) != epoch:
                self._state.pop(key, None)
                for name, fn in self._processors:
                    module = importlib.import_module(name.rsplit('.', 1)[0])
                    reset = getattr(module, 'reset_pair', None)
                    if reset:
                        reset(s, iv)
            seen[key] = epoch
            since = self._state.get(key)
            bars = _fetch_bars_since(s, iv, since if since is not None else -1)

            if since is None:
                # First sight: seed baseline, do NOT fire events.
                if bars:
                    if not data_policy.enabled(s, iv):
                        continue
                    for name, fn in self._processors:
                        module = importlib.import_module(name.rsplit('.', 1)[0])
                        catch = getattr(module, 'catch_up', None)
                        if catch and not getattr(module, "maintenance", None):
                            catch(s, iv)
                    latest_ot = bars[-1][0]
                    self._state[key] = latest_ot
                    print(
                        f"[orchestrator] seeded baseline {s} {iv} "
                        f"at open_time={latest_ot}",
                        flush=True,
                    )
                continue

            if bars:
                print(f"[orchestrator] pending event batch {s} {iv}: {len(bars)} bars after {since}",flush=True)
            for row in bars:
                if time.monotonic()>=event_deadline:break
                (ot, ct, o, h, l, c, v) = row
                ev = BarEvent(
                    symbol=s, timeframe=iv,
                    open_time=ot, close_time=ct,
                    open=float(o), high=float(h),
                    low=float(l), close=float(c),
                    volume=float(v),
                )
                success = True
                with data_policy.locked():
                    current = data_policy.read()['epochs']
                    if not data_policy.enabled(s, iv) or epoch != [current.get(f'symbol:{s}', 0), current.get(f'interval:{iv}', 0)]:
                        break
                    for name, fn in self._processors:
                        try:
                            if self._pipeline and not self._pipeline.allow_event(name, s, iv):
                                success = False
                                break
                            if name=='Section_4_Features.processor.process_bar':
                                from Section_1_Global_Core import work_priority
                                result=fn(ev,historical_replay=work_priority.owns_history(s))
                            else:result=fn(ev)
                            if result is False:
                                success = False
                                break  # A bounded replay has not reached this candle yet.
                        except Exception as e:
                            print(f"[orchestrator] {name} failed on {s} {iv} {ot}: {e}", flush=True)
                            traceback.print_exc()
                            success = False
                            break
                if not success:
                    break  # Retry this bar next cycle; do not advance past failure.
                self._state[key] = ot
                events_fired += 1

        _save_state(self._state)

        dt = time.time() - t0
        print(
            f"[orchestrator] cycle: +{inserted} klines, "
            f"audit_pass={audit_pass}, events={events_fired}, "
            f"maintenance_features={maintenance_rows.get('Section_4_Features.processor',0)}, "
            f"maintenance_decisions={maintenance_rows.get('Section_8_Decision_Engine.processor',0)}, "
            f"maintenance_classifications={maintenance_rows.get('Section_1_Global_Core.analytical_processor',0)}, "
            f"{dt:.1f}s",
            flush=True,
        )

    # -- main loop --
    def run_forever(self):
        def _handle_sigint(sig, frame):
            print("\n[orchestrator] SIGINT — stopping after current cycle...",
                  flush=True)
            self._stop = True

        _signal.signal(_signal.SIGINT, _handle_sigint)
        _signal.signal(_signal.SIGTERM, _handle_sigint)
        if self._pipeline:self._pipeline.enable_live_ingest()

        # ------------------------------------------------------------
        # STARTUP CATCH-UP
        # Before entering the poll loop, run every processor's
        # catch_up() once per (symbol, interval). This closes any
        # historical gap between klines.db and features.db (or any
        # other downstream store) on cold start.
        # ------------------------------------------------------------
        # Give newly approved pairs their first download page before a potentially
        # lengthy feature backlog on existing pairs. Normal cycles continue ingest.
        print("[orchestrator] active downloads:", data_policy.active_symbols(), data_policy.active_intervals(), flush=True)
        if self._pipeline:
            print("[orchestrator] hierarchical catch-up runs in bounded normal cycles", flush=True)
        else:
            print("[orchestrator] startup download pass...", flush=True)
            try:
                update_klines_all()
            except Exception:
                traceback.print_exc()
            print("[orchestrator] startup catch-up...", flush=True)
            for name, fn in self._processors:
                try:
                    mod = importlib.import_module(name.rsplit(".", 1)[0])
                    maintenance = getattr(mod, "maintenance", None)
                    if maintenance:
                        # One global budget, regardless of the number of approved pairs.
                        maintenance(data_policy.active_symbols(), data_policy.active_intervals())
                        continue
                    catch_fn = getattr(mod, "catch_up", None)
                    if catch_fn:
                        for s in data_policy.active_symbols():
                            for iv in data_policy.active_intervals():
                                if data_policy.enabled(s, iv):
                                    catch_fn(s, iv)
                except Exception as e:
                    print(f"[orchestrator] {name} startup catch-up failed: {e}", flush=True)
                    traceback.print_exc()
        print("[orchestrator] catch-up done", flush=True)
        print(flush=True)

        print("=" * 60, flush=True)
        print("GLOBAL CORE ORCHESTRATOR", flush=True)
        print("=" * 60, flush=True)
        print("active symbols :", sym.get_active_symbols(), flush=True)
        print("intervals      :", data_policy.active_intervals(), flush=True)
        print("processors     :", [n for n, _ in self._processors], flush=True)
        print("poll seconds   :", self.poll_seconds, flush=True)
        print("state file     :", STATE_FILE, flush=True)
        print(flush=True)

        while not self._stop:
            replayed=0
            try:
                self.cycle()
                if self._pipeline and not self._stop:
                    replayed=self._pipeline.replay_idle(lambda:self._stop)
                    if replayed:_save_state(self._state)
            except Exception as e:
                print(f"[orchestrator] fatal cycle error: {e}", flush=True)
                traceback.print_exc()

            for _ in range(0 if replayed else self.poll_seconds):
                if self._stop:
                    break
                time.sleep(1)

        if self._pipeline:self._pipeline.close()
        print("[orchestrator] stopped cleanly.", flush=True)


# ------------------------------------------------------------
# Entry point
# ------------------------------------------------------------

def main(argv=None):
    orch = GlobalCoreOrchestrator(poll_seconds=DEFAULT_POLL_SECONDS)
    orch.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
