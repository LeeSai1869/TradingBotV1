"""Read-only operator diagnostics; no workers, writes or table-wide row counts."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from urllib.error import URLError
from urllib.request import urlopen


def audit_paths_match(profile):
    from ..memory_storage.Audit import audit_config as cfg
    profile=Path(profile).resolve()
    return (cfg.KLINES_DB==profile/'storage/klines.db' and cfg.METADATA_DB==profile/'storage/metadata.db'
            and cfg.LOG_DIR==profile/'logs/audit' and cfg.KNOWN_GAPS==profile/'config/known_gaps.json')


def collect(profile):
    from .. import data_policy
    from Section_4_Features.execution.components import current_signature
    profile = Path(profile).resolve()
    value = {'profile': str(profile), 'migration_hold': (profile / 'migration-pending.json').exists(),
             'handover_complete': (profile / 'handover-complete.json').exists(), 'chart_http_ready': False,
             'supervisor': None, 'pairs': [], 'targeted_repairs': [], 'errors': [],'audit_paths_in_profile':audit_paths_match(profile)}
    bundle=Path(sys.executable).resolve().parent.parent/'Resources' if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[2]
    marker=bundle/'.code-release.json'
    metadata=json.loads(marker.read_text()) if marker.is_file() else {}
    value['code_revision']=metadata.get('revision');value['code_version']=metadata.get('version')
    value['formula_signature']=current_signature()
    if marker.is_file():
        from ..live_ingest import LiveIngest
        from ..memory_storage.Storage import ema_reads
        from Section_8_Decision_Engine import strategy_analyzer,strategy_memory
        from Section_12_Research.cli import strategy_analyzer_workspace
        value['code_capabilities']={'live_ingest':callable(LiveIngest),'async_emas':callable(ema_reads.request),
                                    'entry_exit_routing':callable(getattr(strategy_analyzer,'entry_applies',None)),
                                    'research_field_catalog':callable(getattr(strategy_memory,'field_schema',None)) and getattr(strategy_analyzer_workspace,'FIELD_CATALOG_VERSION',0)==1}
    live=profile/'state/live_ingest.json'
    try:value['live_ingest']=json.loads(live.read_text()) if live.is_file() else None
    except (OSError,ValueError):value['live_ingest']=None
    from Section_11_UI_UX.server import delivery_diagnostics,desktop_native
    if marker.is_file():value['code_capabilities']['native_desktop']=callable(desktop_native.enable)
    try:value['notifications']=delivery_diagnostics.report()
    except (OSError,ValueError,sqlite3.Error):value['notifications']={'error':'Notification diagnostics unavailable; check active profile access'}
    path = profile / 'state/supervisor.json'
    if path.is_file(): value['supervisor'] = json.loads(path.read_text())
    try:
        with urlopen('http://127.0.0.1:8000/api/session', timeout=2) as response:
            value['chart_http_ready'] = response.status == 200
    except (URLError, TimeoutError, OSError): pass
    k = profile / 'storage/klines.db'; f = profile / 'storage/features.db'
    if not k.is_file() or not f.is_file():
        value['errors'].append('Active candle/feature files are missing'); return value
    try:
        with closing(sqlite3.connect(k.as_uri() + '?mode=ro', uri=True, timeout=2)) as candles, closing(sqlite3.connect(f.as_uri() + '?mode=ro', uri=True, timeout=2)) as features:
            states = {(s, t): v for s, t, v in features.execute('SELECT symbol,interval,last_open_time FROM feature_engine_state')}
            repairs = list(features.execute('SELECT symbol,interval,last_time,target FROM feature_replay_jobs'))
            pairs = [(s, t) for s in data_policy.active_symbols() for t in data_policy.active_intervals()]
            active = set(pairs)
            for symbol, tf in pairs:
                row = candles.execute('SELECT open_time FROM klines WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 1', (symbol, tf)).fetchone()
                latest = row[0] if row else None; checkpoint = states.get((symbol, tf))
                value['pairs'].append({'symbol': symbol, 'timeframe': tf, 'latest_candle': latest, 'feature_checkpoint': checkpoint,
                                       'features_at_latest_stored_candle': latest is not None and checkpoint is not None and checkpoint >= latest})
            value['targeted_repairs'] = [{'symbol': s, 'timeframe': t, 'through': last, 'target': target} for s, t, last, target in repairs if (s, t) in active]
    except sqlite3.Error as error: value['errors'].append(str(error))
    value['active_pairs'] = len(value['pairs'])
    value['pairs_with_feature_backlog'] = sum(not p['features_at_latest_stored_candle'] for p in value['pairs'])
    return value
