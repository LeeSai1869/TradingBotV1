"""Read-only active-profile liquidity coverage and freshness; no network or workers."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
import zlib

FIELDS=('formula_version','prev_high_liquidity','prev_low_liquidity','external_high_liquidity',
        'external_low_liquidity','internal_high_liquidity','internal_low_liquidity',
        'equal_high_liquidity','equal_low_liquidity','bull_sweep_detected','bear_sweep_detected')


def latest(path,table,symbol,interval,fields):
    if not path.is_file():return {'status':'database missing'}
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as conn:
        existing={row[1] for row in conn.execute('PRAGMA table_xinfo('+table+')')}
        if not existing:return {'status':'table missing'}
        columns=['open_time']+[key for key in fields if key in existing]
        row=conn.execute('SELECT '+','.join(columns)+' FROM '+table+' WHERE symbol=? AND interval=? ORDER BY open_time DESC LIMIT 1',(symbol,interval)).fetchone()
    return {'status':'stored row','values':dict(zip(columns,row))} if row else {'status':'no stored rows'}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--symbol',default='BTCUSDT');parser.add_argument('--data-dir',type=Path);parser.add_argument('--output',type=Path);args=parser.parse_args()
    symbol=args.symbol.upper()
    if not re.fullmatch('[A-Z0-9]{2,30}',symbol):parser.error('Invalid symbol')
    profile=(args.data_dir or Path(os.environ.get('TRADINGBOT_DATA_DIR',str(Path.home()/'TradingIndicatorData')))).expanduser().resolve()
    if not (profile/'profile.json').is_file():parser.error('Active installed profile.json not found. Use --data-dir for the Intel data folder.')
    os.environ['TRADINGBOT_DATA_DIR']=str(profile);sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from Section_1_Global_Core.liquidity import store
    now=int(time.time()*1000)
    report={'profile':str(profile),'symbol':symbol,'observed_source_implemented':'binance/usdt_perpetual',
            'not_implemented':['spot order-book adapter','additional exchange adapters','ETF feed'],
            'structural_note':'Stored candle-derived proxies, not measured stop quantities. Raw storage values below are not a replay-readiness certification.'}
    try:
        packet=store.snapshot(symbol,now_ms=now,limit=1);sample=packet.get('latest') or {};metrics=sample.get('metrics',{})
        report['observed']={key:packet.get(key) for key in ('status','reason','last_observed_ms')}
        report['observed']['age_ms']=now-packet['last_observed_ms'] if packet.get('last_observed_ms') is not None else None
        report['observed']['metrics']={key:metrics.get(key) for key in ('best_bid','best_ask','spread_bps','bid_depth_10bps_usdt','ask_depth_10bps_usdt')}
    except (OSError,ValueError,sqlite3.Error,zlib.error) as error:report['observed']={'status':'read failed','error_type':type(error).__name__}
    report['structural']={}
    for interval in ('5m','4h','1d'):
        try:
            report['structural'][interval]={'candles':latest(profile/'storage/klines.db','klines',symbol,interval,()),
                'features':latest(profile/'storage/features.db','features',symbol,interval,FIELDS)}
        except (OSError,sqlite3.Error) as error:report['structural'][interval]={'status':'read failed','error_type':type(error).__name__}
    text=json.dumps(report,indent=2,allow_nan=False)+'\n'
    if args.output:args.output.write_text(text)
    print(text,end='')

if __name__=='__main__':main()
