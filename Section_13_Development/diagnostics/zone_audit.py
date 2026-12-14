"""Read active S/R checkpoints and recent lifecycle events without changing data."""
import argparse
from contextlib import closing
import datetime
import json
from pathlib import Path
import re
import sqlite3

FRAMES=['1m','3m','5m','15m','30m','1h','2h','4h','6h','8h','12h','1d','3d','1w','1M']
def stamp(ms):return datetime.datetime.fromtimestamp(ms/1000,datetime.timezone.utc).isoformat() if isinstance(ms,(int,float)) and ms>=0 else None

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--symbol',default='ENAUSDT');parser.add_argument('--interval',default='4h',choices=FRAMES);parser.add_argument('--data-dir',type=Path,default=Path.home()/'TradingIndicatorData');args=parser.parse_args()
    symbol=args.symbol.upper();profile=args.data_dir.expanduser().resolve()
    if not re.fullmatch('[A-Z0-9]{2,30}',symbol):parser.error('Invalid symbol')
    if not (profile/'profile.json').is_file():parser.error('Installed profile.json not found')
    policy_file=profile/'config/runtime_policy.json';policy=json.loads(policy_file.read_text()) if policy_file.exists() else {}
    report={'symbol':symbol,'interval':args.interval,'note':'Read-only stored checkpoint/lifecycle summary. No zone is extended or recalculated.'}
    raw_path=profile/'storage/klines.db';feature_path=profile/'storage/features.db'
    if not raw_path.is_file() or not feature_path.is_file():parser.error('Installed market databases not found')
    with closing(sqlite3.connect(raw_path.as_uri()+'?mode=ro',uri=True,timeout=2)) as raw,closing(sqlite3.connect(feature_path.as_uri()+'?mode=ro',uri=True,timeout=2)) as features:
        sources={}
        for tf in FRAMES[FRAMES.index(args.interval):]:
            candle=raw.execute('SELECT open_time,close FROM klines WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 1',(symbol,tf)).fetchone()
            checkpoint=features.execute('SELECT last_open_time FROM feature_engine_state WHERE symbol=? AND interval=?',(symbol,tf)).fetchone()
            sources[tf]={'policy':policy.get('timeframes',{}).get(tf,'active'),'latest_candle_utc':stamp(candle[0]) if candle else None,'feature_checkpoint_utc':stamp(checkpoint[0]) if checkpoint else None,'checkpoint_matches_latest':bool(candle and checkpoint and candle[0]==checkpoint[0])}
        report['source_coverage']=sources
        row=features.execute('SELECT last_open_time,state FROM feature_engine_state WHERE symbol=? AND interval=?',(symbol,args.interval)).fetchone()
        if row:
            saved=json.loads(row[1]);epochs=policy.get('epochs',{});report['checkpoint_epoch_matches']=saved.get('epoch')==[epochs.get('symbol:'+symbol,0),epochs.get('interval:'+args.interval,0)]
            zones=saved.get('state',{}).get('persistent',{}).get('srDisplayPrevious',{})
            candle=raw.execute('SELECT close FROM klines WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 1',(symbol,args.interval)).fetchone();price=candle[0] if candle else 0
            ordered=sorted(zones.items(),key=lambda item:abs(((item[1].get('low',price)+item[1].get('high',price))/2)-price))
            report['active_snapshot_zone_count']=len(ordered)
            report['nearest_snapshot_zones']=[{'id':identity,**{k:z.get(k) for k in ('side','low','high','institutional')}} for identity,z in ordered[:12]]
        repair_columns={r[1] for r in features.execute('PRAGMA table_xinfo(feature_replay_jobs)')}
        if {'last_time','target','columns'}<=repair_columns:
            job=features.execute('SELECT last_time,target,"columns" FROM feature_replay_jobs WHERE symbol=? AND interval=?',(symbol,args.interval)).fetchone()
            if job:report['pending_feature_repair']={'through_utc':stamp(job[0]),'target_utc':stamp(job[1]),'columns':json.loads(job[2])}
        columns={r[1] for r in features.execute('PRAGMA table_xinfo(features)')}
        if 'sr_zone_events' in columns:
            rows=features.execute('SELECT open_time,sr_zone_events FROM features WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 150',(symbol,args.interval)).fetchall()
            missing=sum(value is None for _,value in rows);transitions=[]
            for opened,value in rows:
                if value is None:continue
                events=json.loads(value)
                for event in reversed(events or []):
                    old=event.get('before') or {};transitions.append({'candle_utc':stamp(opened),'id':event.get('id'),'removed':bool(event.get('removed')),'side':event.get('side',old.get('side')),'low':event.get('low',old.get('low')),'high':event.get('high',old.get('high')),'institutional':event.get('institutional',old.get('institutional'))})
                if len(transitions)>=20:break
            report['recent_lifecycle']={'window_rows':len(rows),'raw_missing_event_rows':missing,'latest_transitions':transitions[:20]}
    print(json.dumps(report,indent=2,allow_nan=False))

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error) as error:raise SystemExit('Zone audit could not read this profile: '+type(error).__name__)
