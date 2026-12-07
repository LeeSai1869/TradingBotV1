"""Read-only USB migration preflight; never export rows, change SQLite modes, or stop services."""
import argparse
from contextlib import closing
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import platform
import shutil
import sqlite3

FILES={'klines.db':'storage/klines.db','features.db':'storage/features.db','ADCN.db':'storage/ADCN.db','metadata.db':'storage/metadata.db','liquidity/liquidity.db':'storage/liquidity/liquidity.db','sentiment_sources.db':'storage/sentiment_sources.db'}

def inspect_database(path):
    path=Path(path).resolve()
    report={'file':path.name,'bytes':path.stat().st_size,'tables':[],'issues':[]}
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        db.execute('PRAGMA query_only=ON')
        report.update(journal_mode=db.execute('PRAGMA journal_mode').fetchone()[0],page_size=db.execute('PRAGMA page_size').fetchone()[0],auto_vacuum=db.execute('PRAGMA auto_vacuum').fetchone()[0])
        schema=db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
        report['schema_sha256']=hashlib.sha256(json.dumps(schema,separators=(',',':')).encode()).hexdigest()
        report['triggers']=[row[1] for row in schema if row[0]=='trigger']
        for kind,name,table,sql in schema:
            if kind!='table':continue
            quoted='"'+name.replace('"','""')+'"'
            columns=db.execute(f'PRAGMA table_xinfo({quoted})').fetchall()
            primary=[row[1] for row in sorted(columns,key=lambda row:row[5]) if row[5]]
            rowid=False
            if not (sql or '').lstrip().upper().startswith('CREATE VIRTUAL TABLE'):
                for alias in ('_rowid_','rowid','oid'):
                    if alias.lower() in {row[1].lower() for row in columns}:continue
                    try:db.execute(f'SELECT {alias} FROM {quoted} LIMIT 0');rowid=True;break
                    except sqlite3.Error:pass
            report['tables'].append({'name':name,'columns':len(columns),'primary_key':primary,'rowid':rowid,'generated_columns':sum(row[6] in (2,3) for row in columns)})
            if not rowid:report['issues'].append('Requires key-based handling: '+name)
    return report

def inspect_source(project,accounts):
    project=Path(project).expanduser().resolve();storage=project/'Section_1_Global_Core/memory_storage/Storage'
    if not storage.is_dir():raise ValueError('Choose the original project folder containing its Storage directory')
    report={'format':1,'mode':'READ_ONLY_PREFLIGHT','captured_utc':datetime.now(timezone.utc).isoformat(),'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'source_free_bytes':shutil.disk_usage(storage).free,'databases':[],'errors':[]}
    candidates=[(storage/name,target) for name,target in FILES.items()]
    accounts=Path(accounts).expanduser().resolve()
    candidates += [(accounts/name,'accounts/'+name) for name in ('alerts.sqlite3','drawings.sqlite3')]
    paper=Path.home()/'.tradingindicator/paper-bot.sqlite3'
    if paper.is_file():candidates.append((paper,'accounts/paper-bot.sqlite3'))
    for path,target in candidates:
        if not path.is_file():continue
        try:record=inspect_database(path);record['target']=target;report['databases'].append(record)
        except sqlite3.Error as error:report['errors'].append({'file':path.name,'error':str(error)})
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source',type=Path,required=True);parser.add_argument('--accounts',type=Path,default=Path.home()/'.tradingbot')
    args=parser.parse_args();print(json.dumps(inspect_source(args.source,args.accounts),indent=2))
