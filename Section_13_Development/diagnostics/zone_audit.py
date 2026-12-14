"""Read active S/R checkpoints and recent lifecycle events without changing data."""
import argparse
from contextlib import closing
import datetime
import json
import math
import traceback
from pathlib import Path
import re
import sqlite3

FRAMES=['1m','3m','5m','15m','30m','1h','2h','4h','6h','8h','12h','1d','3d','1w','1M']
def finite(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
def stamp(ms):
    if not finite(ms) or ms<0:return None
    try:return datetime.datetime.fromtimestamp(ms/1000,datetime.timezone.utc).isoformat()
    except (OverflowError,OSError,ValueError):return None

def printable(value,path='',issues=None):
    issues=[] if issues is None else issues
    if isinstance(value,float) and not math.isfinite(value):
        issues.append({'path':path,'kind':'NaN' if math.isnan(value) else 'Infinity' if value>0 else '-Infinity'})
        return None
    if isinstance(value,dict):return {key:printable(item,path+'.'+str(key) if path else str(key),issues) for key,item in value.items()}
    if isinstance(value,list):return [printable(item,path+'['+str(i)+']',issues) for i,item in enumerate(value)]
    return value

def decoded(value,kind,default,constants=None):
    if not isinstance(value,(str,bytes,bytearray)):return default
    def constant(name):
        if constants is not None:constants.append(name)
        return {'NaN':float('nan'),'Infinity':float('inf'),'-Infinity':float('-inf')}[name]
    try:result=json.loads(value,parse_constant=constant)
    except (ValueError,UnicodeError):return default
    return result if isinstance(result,kind) else default


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--symbol',default='ENAUSDT');parser.add_argument('--interval',default='4h',choices=FRAMES);parser.add_argument('--data-dir',type=Path,default=Path.home()/'TradingIndicatorData');args=parser.parse_args()
    symbol=args.symbol.upper();profile=args.data_dir.expanduser().resolve()
    if not re.fullmatch('[A-Z0-9]{2,30}',symbol):parser.error('Invalid symbol')
    if not (profile/'profile.json').is_file():parser.error('Installed profile.json not found')
    policy_file=profile/'config/runtime_policy.json';policy=decoded(policy_file.read_text(),dict,{}) if policy_file.exists() else {}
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
            saved=decoded(row[1],dict,{});epochs=policy.get('epochs',{});report['checkpoint_epoch_matches']=saved.get('epoch')==[epochs.get('symbol:'+symbol,0),epochs.get('interval:'+args.interval,0)]
            state=saved.get('state') or {};persistent=state.get('persistent') or {};zones=persistent.get('srDisplayPrevious') or {}
            if not isinstance(zones,dict):zones={}
            candle=raw.execute('SELECT close FROM klines WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 1',(symbol,args.interval)).fetchone();price=candle[0] if candle and finite(candle[0]) else 0
            valid=[(identity,z) for identity,z in zones.items() if isinstance(z,dict) and finite(z.get('low')) and finite(z.get('high')) and z['high']>z['low']]
            ordered=sorted(valid,key=lambda item:abs(((item[1]['low']+item[1]['high'])/2)-price))
            report['unavailable_snapshot_bounds_count']=len(zones)-len(valid)
            valid_ids={identity for identity,_ in valid}
            report['unavailable_snapshot_zones']=[{'id':identity,**{key:z.get(key) for key in ('side','low','high','institutional')}} for identity,z in zones.items() if identity not in valid_ids and isinstance(z,dict)][:12]
            report['active_snapshot_zone_count']=len(zones)
            report['nearest_snapshot_zones']=[{'id':identity,**{k:z.get(k) for k in ('side','low','high','institutional')}} for identity,z in ordered[:12]]
        repair_columns={r[1] for r in features.execute('PRAGMA table_xinfo(feature_replay_jobs)')}
        if {'last_time','target','columns'}<=repair_columns:
            job=features.execute('SELECT last_time,target,"columns" FROM feature_replay_jobs WHERE symbol=? AND interval=?',(symbol,args.interval)).fetchone()
            if job:report['pending_feature_repair']={'through_utc':stamp(job[0]),'target_utc':stamp(job[1]),'columns':decoded(job[2],list,None), 'columns_encoding':type(job[2]).__name__}
        columns={r[1] for r in features.execute('PRAGMA table_xinfo(features)')}
        if 'sr_zone_events' in columns:
            rows=features.execute('SELECT open_time,sr_zone_events FROM features WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 150',(symbol,args.interval)).fetchall()
            missing=sum(value is None for _,value in rows);transitions=[];unreadable=0;nonstandard=[];scanned=0
            for opened,value in rows:
                if value is None:continue
                scanned+=1;constants=[]
                events=decoded(value,list,None,constants)
                if constants:nonstandard.append({'candle_utc':stamp(opened),'constants':sorted(set(constants))})
                if events is None:unreadable+=1;continue
                for event in reversed(events):
                    if not isinstance(event,dict):unreadable+=1;continue
                    old=event.get('before');old=old if isinstance(old,dict) else {}; transitions.append({'candle_utc':stamp(opened),'id':event.get('id'),'removed':bool(event.get('removed')),'side':event.get('side',old.get('side')),'low':event.get('low',old.get('low')),'high':event.get('high',old.get('high')),'institutional':event.get('institutional',old.get('institutional'))})
                if len(transitions)>=20:break
            report['recent_lifecycle']={'window_rows':len(rows),'scanned_event_rows':scanned,'nonstandard_json_event_rows':nonstandard,'raw_missing_event_rows':missing,'unreadable_event_values':unreadable,'latest_transitions':transitions[:20]}
    issues=[];report=printable(report,issues=issues)
    report['non_finite_values_count']=len(issues);report['non_finite_values']=issues[:30]
    print(json.dumps(report,indent=2,allow_nan=False))

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error) as error:
        frame=traceback.extract_tb(error.__traceback__)[-1]
        raise SystemExit('Zone audit read failed at '+Path(frame.filename).name+':'+str(frame.lineno)+' in '+frame.name+' ('+type(error).__name__+'). No stored contents printed.')
