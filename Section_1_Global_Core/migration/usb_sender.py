"""Source-side USB staging CLI, also packaged as a small self-contained zipapp."""
import argparse
import getpass
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import sys
from . import usb_session as session
from . import usb
from contextlib import closing
import shutil

LAYOUT={'klines.db':'storage/klines.db','features.db':'storage/features.db','ADCN.db':'storage/ADCN.db','metadata.db':'storage/metadata.db','liquidity/liquidity.db':'storage/liquidity/liquidity.db','sentiment_sources.db':'storage/sentiment_sources.db'}

def choose_usb():
    if sys.platform!='darwin':raise ValueError('Specify --usb with a mounted removable drive')
    script='POSIX path of (choose folder with prompt "Select the USB drive itself under /Volumes" default location (POSIX file "/Volumes/" as alias))'
    return Path(subprocess.check_output(['osascript','-e',script],text=True).strip())

def validate_usb(path,source):
    path=Path(path).resolve();source=Path(source).resolve()
    if not path.is_dir() or not os.path.ismount(path):raise ValueError('Choose the mounted USB drive, not an ordinary folder')
    if path==Path('/') or os.stat(path).st_dev==os.stat(source).st_dev:raise ValueError('The USB must be a separate drive, not the source data disk')
    return path

def sources(project):
    storage=project/'Section_1_Global_Core/memory_storage/Storage'
    if not storage.is_dir():raise ValueError('Original project folder is missing its Storage directory')
    items=[(storage/name,target) for name,target in LAYOUT.items() if (storage/name).is_file()]
    accounts=Path.home()/'.tradingbot'
    items.extend((accounts/name,'accounts/'+name) for name in ('alerts.sqlite3','drawings.sqlite3','chart_preferences.sqlite3') if (accounts/name).is_file())
    paper=Path.home()/'.tradingindicator/paper-bot.sqlite3'
    if paper.is_file():items.append((paper,'accounts/paper-bot.sqlite3'))
    return items

def _main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['start','next','queue','ack','status'])
    parser.add_argument('--source',type=Path,default=Path.cwd())
    parser.add_argument('--usb',type=Path)
    parser.add_argument('--state',type=Path,default=Path.home()/'.tradingbot/migrations/usb-sender.json')
    parser.add_argument('--enable-change-tracking',action='store_true',help='Explicitly allow bounded migration metadata and triggers in source SQLite databases')
    parser.add_argument('--batch-gb',type=float,default=50)
    parser.add_argument('--minutes',type=float,default=1440)
    args=parser.parse_args(argv)
    if args.command=='status':
        state=session.load(args.state)
        capture=[]
        for item in state['databases']:
            with closing(usb.readonly(item['source'])) as conn:
                invalid,nkeys,maxkeys=conn.execute('SELECT invalid,nkeys,maxkeys FROM __ti_usb_state').fetchone()
            capture.append({'database':item['target'],'invalid':bool(invalid),'pending_keys':nkeys,'key_limit':maxkeys,'source_free_bytes':shutil.disk_usage(Path(item['source']).parent).free})
        print(json.dumps({'session':state['session'],'status':state['status'],'next_batch':state['next_batch'],'awaiting_import':bool(state.get('outstanding') or state['pending'] and state['pending'].get('sealed')),'outstanding_batches':[p['batch'] for p in state.get('outstanding',[])],'baseline_complete':all('tables' in d and all(t['done'] for t in d['tables']) for d in state['databases']),'capture':capture,'activation_allowed':False},indent=2));return 0

    if not 0<args.batch_gb<=50 or not 0<args.minutes<=2880:raise ValueError('Use at most 50 GB and 2880 minutes per batch')
    project=args.source.expanduser().resolve();drive=validate_usb(args.usb or choose_usb(),project)
    if args.command=='start':
        if not args.enable_change_tracking:raise ValueError('Starting requires --enable-change-tracking; existing source rows will not be removed or changed')
        if args.state.exists():raise ValueError('A sender session already exists. Use next or status, not start')
        password=getpass.getpass('Create a USB transfer password (12+ characters; keep it private): ')
        if password!=getpass.getpass('Repeat transfer password: '):raise ValueError('Passwords do not match')
        print('Registering bounded source change tracking. Original data and workers are retained.',flush=True)
        env=dict(os.environ);env.pop('TRADINGBOT_DATA_DIR',None)
        signature=subprocess.check_output([sys.executable,'-c','from Section_4_Features.execution.components import current_signature; print(current_signature())'],cwd=project,env=env,text=True).strip().splitlines()[-1]
        if not re.fullmatch('[a-f0-9]{64}',signature):raise ValueError('Could not identify the production formula version')
        session.start(sources(project),args.state,password,source_info={'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'formula_signature':signature})
    elif args.command=='queue':
        state=session.load(args.state)
        if state['pending'] and state['pending'].get('sealed'):
            previous=drive/'TradingIndicator-Transfer'/state['session']/f"batch-{state['pending']['batch']:05d}"
            if previous.exists():raise ValueError('Queue the second batch on the OTHER USB; existing files are retained')
            session.queue_batch(args.state)
        elif not state.get('outstanding'):
            raise ValueError('No previous sealed batch is awaiting import')
    elif args.command=='ack':
        if input('Clear only verified USB transport copies? Type REUSE: ')!='REUSE':raise ValueError('USB files retained')
        print(json.dumps(session.acknowledge_batch(args.state,drive,clear_transport=True),indent=2));return 0
    else:
        state=session.load(args.state)
        if state.get('outstanding'):raise ValueError('Use queue to resume the second batch, or ack to acknowledge the oldest batch')
        if state['pending'] and state['pending'].get('sealed'):
            print('The previous batch must be archived and imported on the receiving Mac first.',flush=True)
            answer=input('Reuse only the verified USB transport copies? Originals and receiver archives stay intact. Type REUSE to proceed: ')
            if answer!='REUSE':raise ValueError('No USB files were cleared')
            session.acknowledge_batch(args.state,drive,clear_transport=True)
    print('Writing encrypted staging packets directly to USB. Do not unplug until this command finishes.',flush=True)
    def progress(value):
        if value['packet']%10==0:print(f"Packet {value['packet']}: {value['bytes']/10**9:.2f} GB written in this pass",flush=True)
    result=session.export_batch(args.state,drive,max_bytes=int(args.batch_gb*10**9),time_budget=args.minutes*60,progress=progress,reserve_bytes=2_000_000_000)
    pointer={'session':session.load(args.state)['session'],'batch':str(Path(result['batch']).relative_to(drive))}
    session.save(drive/'TradingIndicator-Transfer/current.json',pointer)
    print(json.dumps(result,indent=2))
    print('Batch ready. Safely eject USB and import it in the Intel app. Source data is retained; destination activation is disabled.',flush=True)
    return 0

def main(argv=None):
    values=list(sys.argv[1:] if argv is None else argv)
    if '-h' in values or '--help' in values or 'status' in values:return _main(values)
    parser=argparse.ArgumentParser(add_help=False);parser.add_argument('--state',type=Path,default=Path.home()/'.tradingbot/migrations/usb-sender.json')
    args,_=parser.parse_known_args(values);args.state.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    import fcntl
    descriptor=os.open(args.state.with_suffix('.lock'),os.O_CREAT|os.O_RDWR,0o600)
    try:
        try:fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:raise ValueError('Another USB sender is already running; do not start a second export') from error
        return _main(values)
    finally:os.close(descriptor)


def entrypoint():
    try:
        if len(sys.argv)>1 and sys.argv[1]=='raw':
            from . import raw_cli
            return raw_cli.main(sys.argv[2:])
        return main()
    except KeyboardInterrupt:print('\nStopped. Original data and saved packet progress are retained.',file=sys.stderr);return 130
    except (subprocess.CalledProcessError,ImportError,OSError,ValueError,RuntimeError,sqlite3.Error) as error:print('USB migration:',error,file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(entrypoint())
