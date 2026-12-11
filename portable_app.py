"""Standalone production launcher. Code and persistent memory have separate lifetimes."""
import argparse
from contextlib import ExitStack,closing
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import tempfile
import webbrowser

ROOT=Path(__file__).resolve().parent
WORKERS={'backend':'Section_11_UI_UX.server.ui_server','runner':'Section_1_Global_Core.memory_storage.Runner.live_runner','liquidity':'Section_1_Global_Core.liquidity.runner'}


def initialize(folder):
    folder=Path(folder).expanduser().resolve()
    for name in ('config','accounts','storage/liquidity','state','locks','logs'):(folder/name).mkdir(parents=True,exist_ok=True,mode=0o700 if name=='accounts' else 0o755)
    seeds={'config/symbols.json':'Section_1_Global_Core/Symbols/symbols.json','config/ui_config.json':'Section_11_UI_UX/config/ui_config.json','config/runtime_policy.json':'Section_1_Global_Core/runtime_policy.json','config/known_gaps.json':'Section_1_Global_Core/memory_storage/Audit/known_gaps.json'}
    for destination,source in seeds.items():
        target=folder/destination
        if not target.exists():
            value=(ROOT/source).read_bytes() if (ROOT/source).is_file() else b'{"timeframes":{},"paused_coins":[],"epochs":{}}'
            with target.open('xb') as stream:stream.write(value)
    marker=folder/'profile.json'
    if marker.exists():
        if json.loads(marker.read_text()).get('format')!=1:raise ValueError('Unsupported portable profile format')
    else:marker.write_text(json.dumps(dict(format=1,layout='portable-v1'),indent=2))
    return folder


def import_legacy(source,target):
    """Explicit initial import only. Caller must stop ALL source services first."""
    source=Path(source).resolve();target=Path(target).resolve()
    if not (source/'Section_1_Global_Core').is_dir():raise ValueError('Choose the original project directory')
    if (target/'profile.json').exists():raise ValueError('Import requires a fresh destination profile')
    storage=source/'Section_1_Global_Core/memory_storage/Storage'
    if not storage.is_dir():raise ValueError('Source storage is missing')
    # Back up each SQLite file through SQLite, including committed WAL content.
    # This is not a live multi-database snapshot; source services must be stopped.
    allowed=('klines.db','features.db','ADCN.db','sentiment_sources.db','liquidity/liquidity.db')
    for relative in allowed:
        db=storage/relative
        if not db.is_file():continue
        dest=target/'storage'/relative;dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.exists():raise ValueError('Destination already contains imported memory')
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(dest)) as out:src.backup(out)
    legacy=storage/'intelligence.db'
    if legacy.is_file():
        # Read directly from the stopped source: do not copy a second huge
        # intelligence.db into the profile before consolidating its contents.
        from Section_1_Global_Core import intelligence_migration
        intelligence_migration.recover_source(legacy)
        intelligence_migration.run(legacy,target/'storage/ADCN.db',until_complete=True)
    mapping={'Section_1_Global_Core/Symbols/symbols.json':'config/symbols.json','Section_1_Global_Core/runtime_policy.json':'config/runtime_policy.json','Section_1_Global_Core/feature_runtime.json':'config/feature_runtime.json','Section_1_Global_Core/section_1_9_state.json':'state/runner.json','Section_1_Global_Core/Symbols/daily_refresh_state.json':'state/daily_refresh.json','Section_11_UI_UX/config/ui_config.json':'config/ui_config.json'}
    for old,new in mapping.items():
        src=source/old
        if src.is_file():dest=target/new;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest)
    # Credentials are deliberately not imported implicitly from the current user.


def import_accounts(source,folder):
    """Explicit private backend-to-backend transfer; never part of app binaries."""
    source=Path(source).expanduser().resolve();target=folder/'accounts';target.mkdir(parents=True,exist_ok=True,mode=0o700)
    for name in ('users.json','alerts.sqlite3','drawings.sqlite3','chart_preferences.sqlite3'):
        src=source/name;dest=target/name
        if not src.is_file():continue
        if dest.exists():raise ValueError('Account destination is not empty')
        if name.endswith('.sqlite3'):
            with closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True)) as reader,closing(sqlite3.connect(dest)) as writer:reader.backup(writer)
        else:shutil.copy2(src,dest)
        try:dest.chmod(0o600)
        except OSError:pass


def setup_account(folder,console=False):
    from Section_11_UI_UX.server import auth
    if auth.USERS_FILE.exists():return
    if console:return auth.main()
    import tkinter as tk
    from tkinter import simpledialog,messagebox
    import secrets
    window=tk.Tk();window.withdraw()
    try:
        password=simpledialog.askstring('Trading Indicator setup','Create an admin password (at least 12 characters):',show='*',parent=window)
        if password is None:raise ValueError('Setup cancelled; no account created')
        if len(password)<12:raise ValueError('Password must have at least 12 characters')
        repeat=simpledialog.askstring('Trading Indicator setup','Repeat the admin password:',show='*',parent=window)
        if password!=repeat:raise ValueError('Passwords do not match')
        salt=secrets.token_hex(16)
        with tempfile.NamedTemporaryFile(mode='w',dir=auth.USERS_FILE.parent,delete=False) as stream:
            temp=Path(stream.name)
            json.dump({'admin':dict(role='admin',salt=salt,hash=auth.digest(password,salt))},stream)
        temp.replace(auth.USERS_FILE)
        try:auth.USERS_FILE.chmod(0o600)
        except OSError:pass
        messagebox.showinfo('Trading Indicator','Admin account created. Sign in as admin.',parent=window)
    finally:window.destroy()


def prepare_migration(folder,headless=False):
    """Destination holding state only: never start collectors or delivery here."""
    marker=folder/'migration-pending.json'
    if not marker.exists():marker.write_text(json.dumps({'format':1,'state':'waiting_for_verified_transfer'},indent=2))
    if headless:
        print(json.dumps({'status':'MIGRATION_HOLD','profile':str(folder),'workers_started':False,'available_bytes':shutil.disk_usage(folder).free}));return
    import tkinter as tk
    window=tk.Tk();window.title('Trading Indicator — migration preparation')
    tk.Label(window,text='Ready for migration preparation',font=('',16)).pack(padx=24,pady=14)
    tk.Label(window,text='The new installation is holding. No download, calculation, trading or notification workers have started.',wraplength=540).pack(padx=24,pady=10)
    tk.Label(window,text='Data folder: '+str(folder),wraplength=540).pack(padx=24,pady=10)
    tk.Label(window,text=f'Available space: {shutil.disk_usage(folder).free/1024**3:,.1f} GiB').pack(padx=24,pady=8)
    tk.Label(window,text='USB batches can be imported below. Final activation remains disabled until the complete transfer and handover are verified. Keep the original laptop running.',wraplength=540).pack(padx=24,pady=10)
    from tkinter import filedialog,simpledialog,messagebox
    from threading import Thread
    import queue
    from Section_1_Global_Core.migration import usb_session,raw_transfer,raw_verify,handover
    events=queue.Queue();busy=[False]
    status=tk.StringVar(value='Waiting for a USB batch.')
    tk.Label(window,textvariable=status,wraplength=540).pack(padx=24,pady=10)
    def receive():
        drive=filedialog.askdirectory(title='Select the USB drive itself',initialdir='/Volumes',parent=window)
        if not drive:return
        password=simpledialog.askstring('USB transfer','Enter the original raw-transfer password or the TI- recovery code. Use the English keyboard:',show='*',parent=window)
        if password is None:return
        root=Path(drive).resolve()
        try:
            if os.stat(root).st_dev==os.stat(folder).st_dev:raise ValueError('Select the external USB, not the destination data disk')
            raw=(root/'TradingIndicator-RawTransfer/current.json').is_file()
            pointer=usb_session.load(root/('TradingIndicator-RawTransfer' if raw else 'TradingIndicator-Transfer')/'current.json')
            batch=(root/pointer['batch']).resolve()
            if not batch.is_relative_to(root/('TradingIndicator-RawTransfer' if raw else 'TradingIndicator-Transfer')):raise ValueError('Invalid USB batch path')
        except (OSError,ValueError,KeyError) as error:messagebox.showerror('USB import',str(error),parent=window);return
        busy[0]=True;import_button.config(state='disabled');close_button.config(state='disabled');status.set('Verifying, archiving and importing. Leave the USB connected.')
        def run():
            try:
                result=(raw_transfer.receive if raw else usb_session.import_batch)(folder,batch,password,progress=lambda value:events.put(('progress',value)))
                events.put(('done',result))
            except Exception as error:events.put(('error',str(error)))
        Thread(target=run,name='usb-staging-import',daemon=True).start()
    def poll():
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=='final_progress':
                    amount=f"{value['done']/1e9:.2f}/{value['total']/1e9:.2f} GB" if value['unit']=='bytes' else f"{value['done']}/{value['total']} packets"
                    status.set(f"{value['phase']}: {value['file']} · {amount}")
                    continue
                if kind=='verify_progress':
                    status.set(f"{value['phase']}: {value['file']} · {value['done']/1e9:.2f}/{value['total']/1e9:.2f} GB")
                    continue
                if kind=='progress':status.set(f"Importing batch {value['batch']}, packet {value['packet']}. Original data is retained.")
                else:
                    busy[0]=False;import_button.config(state='normal');close_button.config(state='normal')
                    if kind=='final_received':
                        status.set('Final source bytes verified. Return USB to original Mac for activation authorization. Workers remain OFF.')
                        messagebox.showinfo('Final changes verified','All final files match the stopped source. Return this USB to the original Mac and run final-authorize. Original data and the baseline are retained.',parent=window)
                    elif kind=='activated':
                        status.set('Intel handover complete. Enabling automatic startup.')
                        messagebox.showinfo('Intel activated','Final files are deployed and the build accepts their feature checkpoints. Automatic background startup will now be enabled. Keep original data until live operation is checked.',parent=window)
                        close();return
                    elif kind=='verified':
                        status.set('Baseline bytes and SQLite checks passed. Final synchronisation and handover are still required.')
                        messagebox.showinfo('Baseline verified','All reconstructed files match the authenticated source chunks and SQLite quick_check passed. Copy the verification report to USB. Workers remain OFF.',parent=window)
                    elif kind=='verify_error':
                        status.set('Baseline verification failed: '+value)
                        messagebox.showerror('Baseline verification failed',value+'\nOriginal data is retained. Workers remain OFF.',parent=window)
                    elif kind=='done':
                        status.set(f"Batch {value['batch']} archived and imported. Destination remains on hold. Safely eject USB and return it to the original Mac.")
                        messagebox.showinfo('USB batch received','Verified archive and staged import are complete. The receipt is on the USB. No workers have started.',parent=window)
                    else:status.set('Import paused: '+value);messagebox.showerror('USB import paused',value+'\nOriginal data and completed packet progress are retained.',parent=window)
        except queue.Empty:pass
        window.after(150,poll)
    def raw_session():
        found=sorted((folder/'raw-migrations').glob('*/catalog.json'))
        if len(found)!=1:raise ValueError('Import every baseline batch from one raw session first')
        return found[0].parent
    def verify_baseline():
        if busy[0]:return
        try:home=raw_session()
        except ValueError as error:return messagebox.showerror('Verify baseline',str(error),parent=window)
        password=simpledialog.askstring('Verify imported baseline','Enter the raw password or TI recovery code:',show='*',parent=window)
        if password is None:return
        busy[0]=True;import_button.config(state='disabled');close_button.config(state='disabled');status.set('Verifying the complete baseline. This reads every reconstructed file; keep the app open.')
        def run():
            try:
                result=raw_verify.verify(folder,home.name,password,progress=lambda value:events.put(('verify_progress',value)))
                events.put(('verified',result['report']))
            except Exception as error:events.put(('verify_error',str(error)))
        Thread(target=run,name='baseline-verification',daemon=True).start()
    def copy_report():
        if busy[0]:return
        try:
            home=raw_session();source=home/'baseline-verified.json'
            if not source.is_file():raise ValueError('Run Verify imported baseline first')
            drive=filedialog.askdirectory(title='Select USB for the signed verification report',initialdir='/Volumes',parent=window)
            if not drive:return
            root=Path(drive).resolve()
            if not os.path.ismount(root) or os.stat(root).st_dev==os.stat(folder).st_dev:raise ValueError('Select the external USB drive')
            target=root/'TradingIndicator-Finalisation';target.mkdir(exist_ok=True)
            usb_session.save(target/'baseline-verified.json',usb_session.load(source))
            messagebox.showinfo('Verification report copied','Signed verification report copied. Safely eject and return this USB to the original Mac. Workers remain OFF.',parent=window)
        except (OSError,ValueError) as error:messagebox.showerror('Copy verification report',str(error),parent=window)
    tk.Button(window,text='Verify imported baseline (workers OFF)',command=verify_baseline).pack(pady=5)
    tk.Button(window,text='Copy verification report to USB',command=copy_report).pack(pady=5)
    def final_action(activate=False):
        if busy[0]:return
        drive=filedialog.askdirectory(title='Select final handover USB',initialdir='/Volumes',parent=window)
        if not drive:return
        root=Path(drive).resolve()
        if not os.path.ismount(root) or os.stat(root).st_dev==os.stat(folder).st_dev:
            return messagebox.showerror('Final handover','Select the external USB drive',parent=window)
        password=simpledialog.askstring('Final handover','Enter the original raw password or TI recovery code:',show='*',parent=window)
        if password is None:return
        busy[0]=True;import_button.config(state='disabled');close_button.config(state='disabled')
        status.set('Activating authorized Intel profile.' if activate else 'Applying final binary changes, then checking complete final file hashes. Workers remain OFF.')
        def run():
            try:
                from Section_1_Global_Core.migration import raw_snapshot
                with raw_snapshot.stay_awake():
                    if activate:
                        result=handover.activate(folder,root,password,compatibility=check_compatibility)
                        events.put(('activated',result))
                    else:
                        result=handover.receive(folder,root,password,progress=lambda info:events.put(('final_progress',info)))
                        events.put(('final_received',result))
            except Exception as error:events.put(('error',str(error)))
        Thread(target=run,name='final-handover',daemon=True).start()
    tk.Button(window,text='Import final changes (workers OFF)',command=final_action).pack(pady=5)
    tk.Button(window,text='Activate Intel with source authorization',command=lambda:final_action(True)).pack(pady=5)
    previews=[]
    def inspect():
        raw_sessions=sorted((folder/'raw-migrations').glob('*/catalog.json'))
        sessions=raw_sessions or sorted((folder/'migrations').glob('*/catalog.json'))
        if len(sessions)!=1:
            messagebox.showinfo('Inspect imported chart','Import the first batch from one migration session before inspecting.',parent=window);return
        if any(process.poll() is None for process in previews):
            messagebox.showinfo('Inspect imported chart','The inspection window is already running. Close and reopen the migration app to end it.',parent=window);return
        prefix=[sys.executable] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).resolve())]
        previews.append(subprocess.Popen([*prefix,'--data-dir',str(folder),'--inspect-migration',sessions[0].parent.name,*(['--inspect-raw'] if raw_sessions else [])]))
    tk.Button(window,text='Inspect imported chart (workers OFF)',command=inspect).pack(pady=8)
    def close():
        if busy[0]:return messagebox.showinfo('USB import','Wait for the current operation to finish.',parent=window)
        for process in previews:
            if process.poll() is None:process.terminate()
        window.destroy()
    import_button=tk.Button(window,text='Import USB batch',command=receive);import_button.pack(pady=8)
    close_button=tk.Button(window,text='Close',command=close);close_button.pack(pady=12)
    window.protocol('WM_DELETE_WINDOW',lambda:messagebox.showinfo('USB import','Wait for the current operation to finish before closing.',parent=window) if busy[0] else close())
    window.after(150,poll);window.mainloop()



def first_launch_choice():
    import tkinter as tk
    window=tk.Tk();window.title('Trading Indicator — first launch');choice=['cancel']
    tk.Label(window,text='Set up Trading Indicator',font=('',16)).pack(padx=24,pady=14)
    tk.Label(window,text='Moving from another laptop? Prepare for migration keeps this installation inactive while your original laptop continues working.',wraplength=520).pack(padx=24,pady=10)
    def select(value):choice[0]=value;window.destroy()
    tk.Button(window,text='Prepare for migration',command=lambda:select('migration')).pack(padx=24,pady=8)
    tk.Button(window,text='Start a new installation',command=lambda:select('new')).pack(padx=24,pady=8)
    tk.Button(window,text='Cancel',command=window.destroy).pack(padx=24,pady=8)
    window.mainloop();return choice[0]


def check_compatibility(folder):
    """Refuse automatic production replay caused merely by a different build."""
    path=folder/'storage/features.db'
    if not path.is_file():return
    from Section_4_Features.execution.components import current_signature
    from Section_1_Global_Core import data_policy
    expected=current_signature()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as conn:
        tables={row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'features' not in tables or not conn.execute('SELECT 1 FROM features LIMIT 1').fetchone():return
        if 'feature_calculation_versions' not in tables:raise ValueError('Memory has no verified feature version; prepare it in development before production use')
        jobs={(s,t):v for s,t,v in conn.execute('SELECT symbol,interval,signature FROM feature_replay_jobs')} if 'feature_replay_jobs' in tables else {}
        versions={(s,t):v for s,t,v in conn.execute('SELECT symbol,interval,signature FROM feature_calculation_versions')}
        states=set(conn.execute('SELECT symbol,interval FROM feature_engine_state')) if 'feature_engine_state' in tables else set()
        if not versions and not states:raise ValueError('Memory has features without verified checkpoints; prepare it in development first')
        mismatches=[s+' '+t for s,t in sorted(set(versions)|states) if data_policy.enabled(s,t) and ((s,t) not in states or versions.get((s,t))!=expected and jobs.get((s,t))!=expected)]
        if mismatches:raise ValueError('Build/memory formula mismatch: '+', '.join(mismatches[:8])+'. Use the matching build or a verified prepared upgrade; production replay was not started.')


def worker_command(name,folder):
    prefix=[sys.executable] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).resolve())]
    return [*prefix,'--data-dir',str(folder),'--worker',name]


def start_login_after_handover(folder):
    """A separate short-lived process waits for this holding window's lock."""
    prefix=[sys.executable] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).resolve())]
    with (folder/'logs/login-setup.log').open('ab',buffering=0) as output:
        subprocess.Popen([*prefix,'--data-dir',str(folder),'--enable-login','--no-browser'],stdout=output,stderr=subprocess.STDOUT)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path,default=None)
    parser.add_argument('--worker',choices=WORKERS,help=argparse.SUPPRESS)
    parser.add_argument('--self-test',action='store_true');parser.add_argument('--setup',action='store_true')
    parser.add_argument('--no-browser',action='store_true');parser.add_argument('--import-legacy',type=Path)
    parser.add_argument('--source-stopped',action='store_true')
    parser.add_argument('--public-origin',help='Save this installation HTTPS proxy origin and exit; no push setup required')
    parser.add_argument('--accounts-from',type=Path)
    parser.add_argument('--include-raw-archive',action='store_true')
    parser.add_argument('--inspect-raw',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--inspect-migration',help=argparse.SUPPRESS)
    parser.add_argument('--prepare-migration',action='store_true',help='Hold destination inactive; does not transfer data or start workers')
    parser.add_argument('--enable-login',action='store_true',help='Enable verified Intel profile background startup at login')
    parser.add_argument('--status',action='store_true',help='Print read-only worker and active-symbol checkpoint diagnostics')
    parser.add_argument('--chart-window',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--storage-status',action='store_true',help='Inventory active data, retained archives and backup disk usage')
    parser.add_argument('--clean-transfer-archives',action='store_true',help='Remove only authenticated redundant transport packets; retain active and baseline databases')
    parser.add_argument('--clean-old-feature-backup',action='store_true',help='Remove only the recorded previous legacy backup; retain current feature snapshot and baseline')
    args=parser.parse_args(argv)
    if args.clean_transfer_archives and args.clean_old_feature_backup:parser.error('Run one cleanup action at a time')
    if (args.accounts_from or args.include_raw_archive) and not args.import_legacy:parser.error('Account/raw import requires --import-legacy')
    folder=(args.data_dir or Path(os.environ.get('TRADINGBOT_DATA_DIR',Path.home()/'TradingIndicatorData'))).expanduser().resolve()
    if args.chart_window:
        if args.worker or args.self_test or args.prepare_migration:raise ValueError('Chart window is a separate mode')
        from portable_window import open_chart
        open_chart();return 0
    if args.inspect_migration:
        if args.worker or args.self_test or args.import_legacy:raise ValueError('Inspection is a separate launcher mode')
        from portable_migration_preview import run
        return run(folder,args.inspect_migration,raw=args.inspect_raw)
    # Set before importing any storage, account or policy module.
    os.environ['TRADINGBOT_DATA_DIR']=str(folder)
    if getattr(sys,'frozen',False):
        import certifi
        os.environ.setdefault('SSL_CERT_FILE',certifi.where())
    folder.mkdir(parents=True,exist_ok=True);(folder/'locks').mkdir(exist_ok=True)
    from Section_1_Global_Core import data_policy
    if args.storage_status or args.clean_transfer_archives or args.clean_old_feature_backup:
        from Section_1_Global_Core.migration import storage_cleanup
        if args.clean_transfer_archives or args.clean_old_feature_backup:
            import getpass
            with data_policy._file_lock(folder/'locks/storage-cleanup.lock',data_policy.fcntl.LOCK_EX,0):
                action=storage_cleanup.clean_old_feature_backup if args.clean_old_feature_backup else storage_cleanup.clean
                result=action(folder,getpass.getpass('Original transfer password or TI recovery code: '))
        else:result=storage_cleanup.inventory(folder)
        print(json.dumps(result,indent=2));return 0
    if args.status:
        if args.worker:raise ValueError('Status does not start a worker')
        from Section_1_Global_Core.migration import status
        print(json.dumps(status.collect(folder),indent=2));return 0
    if args.enable_login:
        if args.worker or args.self_test or args.import_legacy:raise ValueError('Login setup is a separate mode')
        from portable_service import install_login
        with data_policy._file_lock(folder/'locks/application.lock',data_policy.fcntl.LOCK_EX,30):
            check_compatibility(folder)
            install_login(sys.executable,folder,start=False)
        install_login(sys.executable,folder,start=True)
        print('Automatic startup enabled. Background supervisor started.',flush=True);return 0
    if not args.worker and not args.no_browser and not args.self_test and not args.prepare_migration:
        from portable_service import running
        if getattr(sys,'frozen',False) and sys.platform=='darwin' and not (folder/'migration-pending.json').exists() and ((folder/'handover-complete.json').is_file() or (folder/'accounts/users.json').is_file() and (folder/'profile.json').is_file() and json.loads((folder/'profile.json').read_text()).get('new_installation_ready')):
            from portable_service import install_login
            if not running(folder):install_login(sys.executable,folder,start=True)
            from portable_window import open_chart
            open_chart();return 0
        if running(folder):
            webbrowser.open('http://127.0.0.1:8000/');return 0
    lock_name=args.worker or 'application'
    with data_policy._file_lock(folder/'locks'/(lock_name+'.lock'),data_policy.fcntl.LOCK_EX,0):
        if args.import_legacy:
            if args.worker or not args.source_stopped:raise ValueError('Initial import requires --source-stopped and all original services stopped')
            import_legacy(args.import_legacy,folder)
            if args.accounts_from:import_accounts(args.accounts_from,folder)
            if args.include_raw_archive:
                raw=args.import_legacy/'Section_1_Global_Core/memory_storage/Storage/liquidity/raw'
                if raw.is_dir():shutil.copytree(raw,folder/'storage/liquidity/raw')
        initialize(folder)
        if args.prepare_migration:
            if args.worker or args.self_test or args.import_legacy:raise ValueError('Migration preparation is a separate launcher mode')
            prepare_migration(folder,args.no_browser)
            if not (folder/'migration-pending.json').exists() and (folder/'handover-complete.json').exists():start_login_after_handover(folder)
            return 0
        if (folder/'migration-pending.json').exists():
            if args.worker or args.self_test or args.no_browser:raise ValueError('Migration is pending. Workers are disabled until a verified transfer and handover; use --prepare-migration to view status.')
            prepare_migration(folder)
            if not (folder/'migration-pending.json').exists() and (folder/'handover-complete.json').exists():start_login_after_handover(folder)
            return 0
        if args.public_origin:
            if args.worker:raise ValueError('Configure the origin through the main launcher')
            from Section_11_UI_UX.server import public_access
            print('HTTPS access configured:',public_access.save_origin(args.public_origin));return 0
        if args.worker:
            if args.worker=='runner':
                check_compatibility(folder)
                if sys.platform=='darwin':
                    from Section_1_Global_Core.migration import feature_backup
                    feature_backup.prepare(folder)
            import runpy
            sys.argv=[WORKERS[args.worker]]
            runpy.run_module(WORKERS[args.worker],run_name='__main__');return 0
        if args.self_test:
            from portable_migration_preview import run as inspect_chart
            assert callable(inspect_chart)
            from Section_1_Global_Core.memory_storage.Storage import klines_store,features_store,adcn_store,engine_store
            from Section_11_UI_UX.server import auth,ui_server
            from Section_4_Features.execution.components import current_signature
            from Section_5_Market_Regime.engines import regime
            from Section_4_Features.execution.engine import Engine
            from Section_4_Features.execution import checkpoint
            import tkinter
            from Section_12_Research.cli import strategy_analyzer_workspace
            from Section_15_Execution_Bot import dashboard
            import numpy,pandas,jsonschema
            assert (strategy_analyzer_workspace.ASSETS/'index.html').is_file()
            assert (dashboard.WEB/'index.html').is_file()
            # Exercise the two bundled workspaces on ephemeral loopback ports.
            from threading import Thread
            from urllib.request import urlopen
            workspace=strategy_analyzer_workspace.Workspace(directory=folder/'self-test-analysis')
            for server in (strategy_analyzer_workspace.make_server(workspace,port=0),dashboard.Server(folder/'accounts/self-test-paper.sqlite3',0)):
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                try:
                    with urlopen(f'http://127.0.0.1:{server.server_port}/',timeout=5) as response:
                        assert response.status==200 and b'<html' in response.read().lower(),'Bundled workspace did not serve HTML'
                finally:server.shutdown();server.server_close();thread.join(timeout=5)
            tkinter.Tcl().eval('info patchlevel')
            from Section_1_Global_Core.migration import usb_session
            with tempfile.TemporaryDirectory(prefix='usb-verification-',dir=folder) as usb_temp:
                usb_home=Path(usb_temp)
                usb_source=usb_home/'self-test-usb-source.db';usb_drive=usb_home/'self-test-usb-drive';usb_drive.mkdir()
                usb_profile=usb_home/'self-test-usb-profile';usb_profile.mkdir();(usb_profile/'migration-pending.json').write_text('{}')
                with closing(sqlite3.connect(usb_source)) as db:
                    db.executescript("CREATE TABLE sample(k BLOB PRIMARY KEY,v BLOB) WITHOUT ROWID; INSERT INTO sample VALUES(X'0102',X'ffee'); CREATE TABLE generated(id INTEGER PRIMARY KEY,n INTEGER,g INTEGER GENERATED ALWAYS AS (n*2)); INSERT INTO generated(id,n) VALUES(1,4);")
                sender=usb_home/'self-test-usb-sender.json';password='portable self test password'
                usb_session.start([(usb_source,'storage/features.db')],sender,password,minimum_free_bytes=0)
                batch=usb_session.export_batch(sender,usb_drive,max_bytes=1000000,packet_plain=65536,reserve_bytes=0)
                imported=usb_session.import_batch(usb_profile,Path(batch['batch']),password)
                assert imported['status']=='STAGED_ONLY' and imported['activation_allowed'] is False
                destination=usb_profile/'migrations'/usb_session.load(sender)['session']/'stage/storage/features.db'
                with closing(sqlite3.connect(destination)) as db:
                    assert db.execute('SELECT v FROM sample').fetchone()[0]==bytes.fromhex('ffee')
                    assert db.execute('SELECT g FROM generated').fetchone()[0]==8
            from Section_1_Global_Core.migration import raw_snapshot,raw_transfer,raw_recovery,raw_verify
            with tempfile.TemporaryDirectory(prefix='raw-verification-',dir=folder) as raw_temp:
                home=Path(raw_temp);source=home/'fixture.db';drive=home/'usb';drive.mkdir();receiver=home/'receiver';receiver.mkdir();(receiver/'migration-pending.json').write_text('{}')
                with closing(sqlite3.connect(source)) as connection:connection.executescript('CREATE TABLE sample(id INTEGER PRIMARY KEY,v TEXT); INSERT INTO sample VALUES(1,"unchanged database bytes");')
                state=home/'raw-state.json';password='raw native self test password'
                clone=raw_snapshot.clone_file if sys.platform=='darwin' else shutil.copy2
                if sys.platform=='darwin':assert raw_snapshot.probe(home)['clonefile']=='PASS'
                raw_snapshot.prepare(home,state,password,[(source,'storage/klines.db')],clone=clone,manage_services=False,minimum_free=0)
                batch=raw_transfer.export(state,drive,max_bytes=1000000,chunk_size=65536)
                identity=usb_session.load(state)['session'];path=drive/'TradingIndicator-RawTransfer'/identity/'batch-00001'
                recovery_code=raw_recovery.create(state,drive)
                imported=raw_transfer.receive(receiver,path,recovery_code)
                assert imported['status']=='RAW_STAGED_ONLY' and imported['activation_allowed'] is False
                assert (receiver/'raw-migrations'/identity/'stage/storage/klines.db').read_bytes()==source.read_bytes()
                assert (receiver/'migration-pending.json').exists()
                verified=raw_verify.verify(receiver,identity,recovery_code)
                assert verified['report']['complete'] and verified['report']['integrity_ok'] and verified['report']['activation_allowed'] is False
                # Exercise final byte changes and authorization using the native
                # APFS clone implementation, without touching any real service.
                from Section_1_Global_Core.migration import handover
                usb_session.save(drive/handover.ROOT/'baseline-verified.json',verified)
                with closing(sqlite3.connect(source)) as connection:
                    connection.execute('UPDATE sample SET v=? WHERE id=1',('verified final snapshot',));connection.commit()
                final=home/'handover.json'
                handover.freeze(home,state,final,drive,[(source,'storage/klines.db')],clone=clone,manage_services=False,minimum_free=0)
                handover.export(final,drive,check_services=False)
                handover.receive(receiver,drive,recovery_code,clone=clone)
                assert (receiver/'migration-pending.json').exists()
                handover.authorize(final,drive,check_services=False)
                handover.activate(receiver,drive,recovery_code,compatibility=lambda _:None)
                assert not (receiver/'migration-pending.json').exists()
                assert (receiver/'storage/klines.db').read_bytes()==source.read_bytes()
                from portable_service import login_document
                assert login_document(sys.executable,receiver)['KeepAlive']
                from Section_1_Global_Core.migration import feature_backup
                fixture=home/'legacy-backup-fixture';(fixture/'storage').mkdir(parents=True)
                legacy=fixture/'storage/features.db'
                with closing(sqlite3.connect(legacy)) as connection:
                    connection.executescript('CREATE TABLE features(formula_version INTEGER); INSERT INTO features VALUES(2);')
                import contextlib,io
                with contextlib.redirect_stdout(io.StringIO()):
                    feature_backup.prepare(fixture,clone=clone)
                assert (fixture/'storage/features.pre-pine-v3.db').read_bytes()==legacy.read_bytes()
                assert feature_backup.prepare(fixture,clone=clone)['status']=='CLONE_ALREADY_RETAINED'
                from Section_4_Features import processor as legacy_processor
                previous_path=features_store.DB_PATH
                try:
                    features_store.DB_PATH=legacy
                    legacy_processor._backup_legacy() # Must reuse the clone, never enter SQLite's full backup.
                finally:features_store.DB_PATH=previous_path
                from Section_1_Global_Core.migration import status as profile_status
                assert profile_status.audit_paths_match(folder)
            if getattr(sys,'frozen',False):
                import ssl
                assert ssl.create_default_context().get_ca_certs(), 'Bundled TLS trust roots missing'
                if sys.platform=='darwin':
                    from portable_window import smoke
                    smoke()
            engine=Engine('BTCUSDT','5m')
            engine.step(dict(symbol='BTCUSDT',interval='5m',open_time=0,close_time=299999,open=100.,high=102.,low=99.,close=101.,volume=10.))
            assert checkpoint.restore('BTCUSDT','5m',checkpoint.dump(engine,(0,0)),(0,0)).context.last_time==0
            assert all(folder in p.parents for p in (klines_store.DB_PATH,features_store.DB_PATH,adcn_store.DB_PATH,engine_store.DB_PATH,auth.USERS_FILE))
            assert (ui_server.SECTION_11/'web_root/index.html').is_file()
            print(json.dumps(dict(status='PASS',profile=str(folder),formula_signature=current_signature(),engine=regime.VERSION)))
            return 0
        check_compatibility(folder)
        if (folder/'handover-complete.json').is_file():
            from Section_1_Global_Core.migration import handover
            handover.retire_capture(folder)
        from Section_11_UI_UX.server import auth
        if args.setup:setup_account(folder,console=True);return 0
        if not auth.USERS_FILE.exists() and getattr(sys,'frozen',False) and sys.platform=='darwin' and not args.no_browser:
            choice=first_launch_choice()
            if choice=='migration':prepare_migration(folder);return 0
            if choice!='new':return 0
        if not auth.USERS_FILE.exists():
            if args.no_browser:raise ValueError('Create accounts first with --setup')
            setup_account(folder)
        if getattr(sys,'frozen',False) and sys.platform=='darwin' and not args.no_browser:
            profile_doc=json.loads((folder/'profile.json').read_text());profile_doc['new_installation_ready']=True
            (folder/'profile.json').write_text(json.dumps(profile_doc,indent=2))
            start_login_after_handover(folder)
            subprocess.Popen([sys.executable,'--data-dir',str(folder),'--chart-window'])
            return 0
        with socket.socket() as port:port.bind(('127.0.0.1',8000))
        from portable_service import Supervisor
        supervisor=Supervisor(folder,{name:worker_command(name,folder) for name in WORKERS});stopping=[False]
        for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:stopping.__setitem__(0,True))
        control=None
        if not args.no_browser:
            import tkinter as tk
            control=tk.Tk();control.title('Trading Indicator server')
            tk.Label(control,text='Trading Indicator — standalone server',font=('',14)).pack(padx=24,pady=12)
            tk.Label(control,text='Memory: '+str(folder),wraplength=550).pack(padx=24,pady=8)
            tk.Label(control,text='Closing the chart does not stop calculations. Use Stop server to exit.').pack(padx=24,pady=8)
            tk.Button(control,text='Open chart',command=lambda:webbrowser.open('http://127.0.0.1:8000/')).pack(pady=6)
            tk.Button(control,text='Stop server',command=lambda:stopping.__setitem__(0,True)).pack(pady=12)
            control.protocol('WM_DELETE_WINDOW',lambda:stopping.__setitem__(0,True));control.update()
        with ExitStack() as files:
            try:
                supervisor.start()
                if sys.platform=='darwin':
                    # Keep an unattended transfer/runner awake without holding the display on.
                    awake=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(os.getpid())])
                    files.callback(lambda:awake.terminate() if awake.poll() is None else None)
                print(f'Trading Indicator running. Memory: {folder}. Stop with Ctrl+C. Closing the chart does not stop the server.',flush=True)
                if not args.no_browser:
                    from urllib.request import urlopen
                    for _ in range(100):
                        if stopping[0]:break
                        try:
                            with urlopen('http://127.0.0.1:8000/api/session',timeout=.5):pass
                            webbrowser.open('http://127.0.0.1:8000/');break
                        except OSError:time.sleep(.1)
                while not stopping[0]:
                    if control:control.update()
                    supervisor.tick()
                    time.sleep(.5)
            finally:
                supervisor.close()
                if control:control.destroy()
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,RuntimeError,sqlite3.Error) as error:
        if os.environ.get('TRADINGBOT_DEBUG'):
            import traceback;traceback.print_exc()
        print('Trading Indicator:',error,file=sys.stderr)
        if getattr(sys,'frozen',False) and sys.platform=='darwin' and not {'--worker','--no-browser','--self-test'}.intersection(sys.argv):
            try:
                import tkinter as tk
                from tkinter import messagebox
                window=tk.Tk();window.withdraw();messagebox.showerror('Trading Indicator',str(error),parent=window);window.destroy()
            except Exception:pass
        raise SystemExit(1)
