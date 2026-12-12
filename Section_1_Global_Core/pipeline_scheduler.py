"""Priority stages for the configured runner. No indicator or trading formulas.

Existing means a coin with a committed feature checkpoint on first deployment,
then the persisted cohort. Newly enabled coins join after full source/feature
catch-up. Readiness and downstream work are scoped to each active pair.
"""
from contextlib import closing
import importlib
import json
import sqlite3
import time
from . import data_policy, work_priority, feature_runtime
from .memory_storage.Storage import features_store, klines_store
from .memory_storage.market_data import update_klines

FEATURES='Section_4_Features.processor'
ANALYTICS='Section_1_Global_Core.analytical_processor'
DECISIONS='Section_8_Decision_Engine.processor'


def pending_intelligence(symbol,intervals):
    """Indexed compatible history cursors, without full-history COUNT scans."""
    from . import analytical_history,aggregation_processor,regime_inputs
    from .memory_storage.Storage import engine_store
    if not engine_store.DB_PATH.is_file():return True
    now=int(time.time()*1000);policy=data_policy.read()
    try:
        with closing(regime_inputs.open_sources()) as source,closing(engine_store.open_readonly(timeout=.2)) as conn:
            for interval in intervals:
                target=source.execute('SELECT MAX(open_time) FROM raw.klines WHERE symbol=? AND interval=? AND close_time<?',(symbol,interval,now)).fetchone()[0]
                if target is None:continue  # A first forming candle has no history target.
                version=source.execute('SELECT generation FROM feature_calculation_versions WHERE symbol=? AND interval=?',(symbol,interval)).fetchone()
                if not version:return True
                for engine in analytical_history.ENGINES:
                    run,_=analytical_history.select(conn,symbol,interval,engine,policy,aggregation_processor.generation(engine),at=now)
                    if not run or run['cursor']<target or run['metadata']['source_versions']['feature_generation']!=str(version[0]):return True
        return False
    except (regime_inputs.InputsUnavailable,sqlite3.Error):
        return True


def checkpoint_symbols():
    if not features_store.DB_PATH.exists():return set()
    with closing(sqlite3.connect(features_store.DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='feature_engine_state'").fetchone():return set()
        return {r[0] for r in db.execute('SELECT DISTINCT symbol FROM feature_engine_state WHERE last_open_time IS NOT NULL')}


def pending_sources(symbols, intervals, *, require_history=True, required_columns=None):
    """Only indexed endpoints/checkpoints; never scan historical candle payloads."""
    pending=[]
    if not symbols or not intervals:return pending
    if not klines_store.DB_PATH.exists():return [(s,t) for s in symbols for t in intervals]
    checkpoints={};versions={};repairs=set();repair_columns={};repair_signatures={}
    if features_store.DB_PATH.exists():
        with closing(sqlite3.connect(features_store.DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)) as features:
            tables={r[0] for r in features.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'feature_engine_state' in tables:
                checkpoints={(s,t):v for s,t,v in features.execute('SELECT symbol,interval,last_open_time FROM feature_engine_state')}
            if 'feature_calculation_versions' in tables:
                versions={(s,t):v for s,t,v in features.execute('SELECT symbol,interval,signature FROM feature_calculation_versions')}
            if 'feature_replay_jobs' in tables:
                repairs=set(features.execute('SELECT symbol,interval FROM feature_replay_jobs'))
                if required_columns is not None:
                    for s,t,cols,signature in features.execute('SELECT symbol,interval,columns,signature FROM feature_replay_jobs'):
                        repair_columns[s,t]=set(json.loads(cols));repair_signatures[s,t]=signature
    components=importlib.import_module('Section_4_Features.execution.components')
    signature=components.current_signature();now=int(time.time()*1000)
    with closing(sqlite3.connect(klines_store.DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)) as raw:
        tables={r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'klines' not in tables:return [(s,t) for s in symbols for t in intervals]
        histories=set(raw.execute('SELECT symbol,interval FROM history_progress')) if 'history_progress' in tables else set()
        waits=klines_store.first_close_waits(raw,now)
        for s in symbols:
            for t in intervals:
                if (s,t) in waits:continue
                pair=(s,t)
                latest=raw.execute('SELECT MAX(open_time) FROM klines WHERE symbol=? AND interval=?',pair).fetchone()[0]
                checkpoint=checkpoints.get(pair)
                safe_repair=required_columns is not None and pair in versions and repair_signatures.get(pair)==signature and pair in repair_columns and not (set(required_columns)&repair_columns[pair])
                if (latest is None or (require_history and (pair in histories or now-latest>2*work_priority.interval_milliseconds(t)))
                    or checkpoint is None or checkpoint<latest or (not safe_repair and (pair in repairs or versions.get(pair)!=signature))):
                    pending.append(pair)
    return pending


class PipelineScheduler:
    @classmethod
    def create(cls, processors, state):
        modules={name.rsplit('.',1)[0] for name,_ in processors}
        if not {FEATURES,ANALYTICS,DECISIONS}<=modules:return None
        return cls(state)

    def __init__(self,state):
        self.state=state
        self.modules={name:importlib.import_module(name) for name in (FEATURES,ANALYTICS,DECISIONS)}
        self.existing=[];self.new=[];self.ready_pairs=set()
        self.stage=None
        self.frontiers={}
        self.focus=None
        self._focus_message=None
        self.live_ingest=None

    def enable_live_ingest(self):
        from .live_ingest import LiveIngest
        self.cohorts()
        self.live_ingest=LiveIngest(lambda:self.existing or self.new[:1])
        self.live_ingest.start()

    def close(self):
        if self.live_ingest:self.live_ingest.close()

    def select_focus(self,intervals):
        """Resume one coin until sources, features and all history cursors finish."""
        def pending(symbol):
            return (bool(pending_sources([symbol],intervals)) or pending_intelligence(symbol,intervals)
                    or self.modules[DECISIONS].pending_history(symbol,intervals))
        saved=self.state.get('__pipeline_focus__')
        if saved in self.existing and pending(saved):self.focus=saved
        else:self.focus=next((s for s in self.existing if pending(s)),None)
        self.state['__pipeline_focus__']=self.focus
        work_priority.set_bulk_symbol(self.focus)
        if self.focus!=self._focus_message:
            print(f'[pipeline] bulk focus={self.focus}; retain coin for downloads/intelligence; feature repairs rotate across active pairs; recent closes remain first',flush=True)
            self._focus_message=self.focus
        return self.focus

    def cohorts(self):
        active=data_policy.active_symbols()
        cohort=self.state.get('__pipeline_existing__')
        if cohort is None:
            stored=checkpoint_symbols()
            cohort=[s for s in active if s in stored]
        # Persist removed coins too: re-enabling an existing coin does not make it new.
        self.state['__pipeline_existing__']=list(cohort)
        self.existing=[s for s in active if s in cohort]
        self.new=[s for s in active if s not in cohort]
        return self.existing,self.new

    def download(self):
        existing,new=self.cohorts()
        if self.live_ingest:return self.live_ingest.drain()
        # Cold bootstrap gets one coin, not the entire new-listing universe.
        return update_klines.update_all(symbols=existing or new[:1], include_history=False)

    def announce(self,stage,pending=0,examples=()):
        message=(stage,pending,len(self.existing),len(self.new),tuple(examples))
        if message!=self.stage:
            print(f'[pipeline] stage={stage}; upstream_pending_pairs={pending}; existing={len(self.existing)}; initializing={len(self.new)}',flush=True)
            if examples:print(f'[pipeline] pending examples: {list(examples)}',flush=True)
            self.stage=message

    def maintain(self):
        self.cohorts();intervals=data_policy.active_intervals();rows={}
        self.ready_pairs=set()
        existing=self.existing
        if not existing:
            self.initialize(intervals,rows)
            return rows
        # Recent closes get a dedicated turn before any bulk download/replay.
        features=self.modules[FEATURES]
        rows[FEATURES]=features.maintain_recent(existing,intervals,time_budget=.5)
        recovering_recent=rows[FEATURES]>0
        if recovering_recent:
            # Keep live work first, but reserve half this recovery slice for
            # chronological replay: continuous recent work must not starve it.
            rows[FEATURES]+=features.maintain_recent(existing,intervals,time_budget=.25)
        self.select_focus(intervals)
        pending=set(pending_sources(existing,intervals,require_history=False))
        ready=[(s,t) for s in existing for t in intervals if (s,t) not in pending]
        decision_pending=set(pending_sources(existing,intervals,require_history=False,required_columns=features_store.decision_fields()+["c","close"]))
        decision_ready=[(s,t) for s in existing for t in intervals if (s,t) not in decision_pending]
        self.ready_pairs=set(decision_ready)
        self.announce('per-pair catch-up',len(pending),sorted(pending)[:5])
        if ready:
            analytics=self.modules[ANALYTICS]
            self.invalidate_frontiers(existing,intervals,analytics)
            # Explicit pairs avoid admitting a blocked frame through a Cartesian
            # product. Dependency readers still validate their own stored inputs.
            rows[ANALYTICS]=analytics.maintenance(existing,intervals,pairs=ready,
                history_pairs=[pair for pair in ready if pair[0]==self.focus],
                max_bars=10000,time_budget=.5,max_pairs=1000,
                history_time_budget=0 if recovering_recent else .5,history_max_bars=10000,
                history_max_pairs=1000,skip_complete=True)
        if decision_ready:
            # DI decisions require committed features, not completion of every
            # analytical engine or another symbol's historical classifications.
            rows[DECISIONS]=self.modules[DECISIONS].maintenance(existing,intervals,
                pairs=decision_ready,max_bars=100000,time_budget=.5,bulk_symbol=self.focus)
        # This is an independent guaranteed slice, even when every cycle has
        # recent rows. The persisted rotation still owns fair pair selection.
        rows[FEATURES]+=features.maintenance(existing,intervals,
            max_bars=1000,time_budget=.25 if recovering_recent else .5,rotation=self.state)
        if not recovering_recent:
            if self.focus:
                rows['history_downloads']=update_klines.update_all(symbols=[self.focus],
                    include_recent=False,time_budget=.5)
        # Bulk repairs may change readiness after the recent turn. Events must
        # use the resulting committed state, not the earlier snapshot.
        pending=set(pending_sources(existing,intervals,require_history=False))
        decision_pending=set(pending_sources(existing,intervals,require_history=False,required_columns=features_store.decision_fields()+["c","close"]))
        self.ready_pairs={(s,t) for s in existing for t in intervals if (s,t) not in decision_pending}
        if self.focus is None and not pending and rows.get(DECISIONS,0)==0:
            self.initialize(intervals,rows)
        return rows

    def invalidate_frontiers(self,symbols,intervals,analytics):
        # Skip-complete analytical flags belong to a source prefix and producer.
        # Changed inputs must get another turn, even at the same candle time.
        from . import aggregation_processor
        generations=tuple(aggregation_processor.generation(e) for e in analytics.analytical_history.ENGINES)
        epoch=data_policy.read()['epochs']
        with closing(sqlite3.connect(features_store.DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)) as features:
            versions={(s,t):(sig,generation) for s,t,sig,generation in features.execute('SELECT symbol,interval,signature,generation FROM feature_calculation_versions')}
        with closing(sqlite3.connect(klines_store.DB_PATH.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            for s in symbols:
                for t in intervals:
                    latest=db.execute('SELECT MAX(open_time) FROM klines WHERE symbol=? AND interval=?',(s,t)).fetchone()[0]
                    target=(latest,generations,versions.get((s,t)),epoch.get('symbol:'+s,0),epoch.get('interval:'+t,0))
                    if self.frontiers.get((s,t))!=target:
                        for e in analytics.analytical_history.ENGINES:
                            analytics._status.pop((s,t,e),None)
                            analytics.analytical_history._messages.pop((s,t,e),None)
                        self.frontiers[s,t]=target

    def replay_idle(self, stopped=lambda: False, *, clock=time.monotonic, wall=time.time):
        """Refill spare runner time, checking live work between committed batches.

        Return to downloads/downstream work at least every ten seconds and before
        the next candle close. This is one writer, not competing replay threads.
        """
        existing,_=self.cohorts();intervals=data_policy.active_intervals()
        if not existing or not intervals or stopped():return 0
        if self.live_ingest and self.live_ingest.pending:return 0
        period=min(work_priority.interval_milliseconds(t) for t in intervals)/1000
        now=wall()
        # Let normal ingest handle a just-closed candle and the close boundary.
        if now%period<2:return 0
        allowance=min(10.,period-now%period-1.)
        if allowance<=0:return 0
        deadline=clock()+allowance
        runtime=feature_runtime.read();features=self.modules[FEATURES];total=0;recent_total=0
        while not stopped() and clock()<deadline:
            if self.live_ingest and self.live_ingest.pending:break
            # Drain recent feature work within the refill instead of exiting on
            # its first batch. Otherwise continuous recovery suppresses all idle
            # replay while the normal pipeline repeatedly pays setup/commit cost.
            recent=features.maintain_recent(existing,intervals,time_budget=min(.5,deadline-clock()))
            recent_total+=recent
            if recent:continue
            remaining=deadline-clock()
            if remaining<=0 or stopped():break
            count=features.maintenance(existing,intervals,
                max_bars=runtime['max_bars'],time_budget=min(1.,runtime['time_budget'],remaining),
                rotation=self.state)
            total+=count
            if not count:break  # No useful work: keep the normal idle poll.
        if total or recent_total:
            print(f'[pipeline] spare-time replay: recent_recovery={recent_total}, historical_replay={total}; yielding to live pipeline',flush=True)
        return total+recent_total

    def initialize(self,intervals,rows):
        if not self.new or not intervals:return
        symbol=self.new[0]
        self.announce('new-coin initialization')
        rows['new_downloads']=update_klines.update_all(symbols=[symbol],time_budget=.5)
        rows[FEATURES]=rows.get(FEATURES,0)+self.modules[FEATURES].maintenance([symbol],intervals,max_bars=10000,time_budget=.5)
        if not pending_sources([symbol],intervals):
            self.state['__pipeline_existing__'].append(symbol)
            print(f'[pipeline] {symbol}: full candle/feature history ready; promoted to existing cohort',flush=True)

    def allow_event(self,name,symbol,interval):
        module=name.rsplit('.',1)[0]
        if symbol not in self.existing:return False
        if module==FEATURES and self.focus is not None and symbol!=self.focus and (symbol,interval) not in self.ready_pairs:return False
        return module!=DECISIONS or (symbol,interval) in self.ready_pairs
