"""APFS file-clone preparation. No row export, full-copy fallback or activation."""
from contextlib import ExitStack,closing,contextmanager
import ctypes
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from . import usb_session as session

SERVICES=('com.tradingindicator.liverunner','com.tradingindicator.liquidity','com.tradingindicator.chart')
RESERVE=20_000_000_000


@contextmanager
def stay_awake():
    """Prevent idle system sleep only for this operation; permit display sleep."""
    process=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(os.getpid())]) if sys.platform=='darwin' else None
    try:yield
    finally:
        if process is not None:
            if process.poll() is None:process.terminate()
            process.wait(timeout=5)


def clone_file(source,target):
    """Native COW clone or fail. Never silently allocate a full file copy."""
    if sys.platform!='darwin':raise ValueError('APFS clone preparation must run on the original Mac')
    libc=ctypes.CDLL('/usr/lib/libSystem.B.dylib',use_errno=True)
    clone=libc.clonefile;clone.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_int];clone.restype=ctypes.c_int
    if clone(os.fsencode(source),os.fsencode(target),0):raise OSError(ctypes.get_errno(),'APFS clonefile failed; no full-copy fallback',str(source))


def probe(folder):
    import tempfile
    with tempfile.TemporaryDirectory(prefix='.ti-clone-probe-',dir=folder) as temporary:
        a=Path(temporary)/'source';b=Path(temporary)/'clone'
        a.write_bytes(os.urandom(65536));original=a.read_bytes();clone_file(a,b)
        if a.stat().st_ino==b.stat().st_ino or b.read_bytes()!=original:raise ValueError('Independent clone validation failed')
        with b.open('r+b') as stream:stream.write(b'clone test')
        if a.read_bytes()!=original:raise ValueError('Copy-on-write validation failed')
    return {'clonefile':'PASS','original_files_changed':False}


def services():
    values=[]
    for label in SERVICES:
        domain=f'gui/{os.getuid()}/{label}'
        if subprocess.run(['launchctl','print',domain],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:continue
        plist=Path.home()/'Library/LaunchAgents'/(label+'.plist')
        doc=plistlib.loads(plist.read_bytes())
        if doc.get('Label')!=label or not doc.get('ProgramArguments'):raise ValueError('Missing/mismatched launch agent: '+label)
        values.append({'label':label,'domain':domain,'plist':str(plist)})
    return values


def configured_services():
    """Include unloaded legacy entries so the original cannot restart at login."""
    domain=f'gui/{os.getuid()}'
    result=subprocess.run(['launchctl','print-disabled',domain],capture_output=True,text=True,check=True)
    values=[];seen=set()
    for label in (*SERVICES,'com.scalp.liverunner'):
        plist=Path.home()/'Library/LaunchAgents'/(label+'.plist')
        if not plist.is_file():continue
        doc=plistlib.loads(plist.read_bytes())
        declared=doc.get('Label')
        if declared not in (*SERVICES,'com.scalp.liverunner') or not doc.get('ProgramArguments'):raise ValueError('Unknown/malformed launch agent: '+label)
        if declared in seen:continue
        label=declared;seen.add(label)
        match=re.search(r'"'+re.escape(label)+r'"\s*=>\s*(true|false)',result.stdout)
        values.append({'label':label,'domain':domain+'/'+label,'plist':str(plist),'was_disabled':bool(match and match.group(1)=='true')})
    return values


def resume_services(items):
    errors=[]
    # Reverse stop order: UI, liquidity, then runner.
    for item in reversed(items):
        if not subprocess.run(['launchctl','print',item['domain']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:continue
        result=subprocess.run(['launchctl','bootstrap',f'gui/{os.getuid()}',item['plist']],capture_output=True,text=True)
        if result.returncode:errors.append(item['label']+': '+result.stderr.strip())
    if errors:raise RuntimeError('Service restore needs attention: '+'; '.join(errors))


def config_sources(project):
    mapping={'Section_1_Global_Core/Symbols/symbols.json':'config/symbols.json','Section_1_Global_Core/runtime_policy.json':'config/runtime_policy.json','Section_1_Global_Core/feature_runtime.json':'config/feature_runtime.json','Section_1_Global_Core/section_1_9_state.json':'state/runner.json','Section_1_Global_Core/Symbols/daily_refresh_state.json':'state/daily_refresh.json','Section_11_UI_UX/config/ui_config.json':'config/ui_config.json'}
    values=[(project/source,target) for source,target in mapping.items() if (project/source).is_file()]
    account=Path.home()/'.tradingbot'
    if (account/'users.json').is_file():values.append((account/'users.json','accounts/users.json'))
    sounds=account/'sounds'
    if sounds.is_dir():
        for file in sounds.rglob('*'):
            if file.is_symlink():raise ValueError('Account sound symlinks require explicit handling')
            if file.is_file():values.append((file,'accounts/sounds/'+str(file.relative_to(sounds))))
    return values


def prepare(project,state_file,password,databases,extra=(),*,clone=clone_file,manage_services=True,minimum_free=RESERVE,key_material=None,snapshot_root=None,resume_on_success=True):
    project=Path(project).resolve();state_file=Path(state_file)
    if state_file.exists():raise ValueError('A raw snapshot session already exists; retain/resume it')
    if not databases:raise ValueError('No source databases selected; nothing was stopped')
    if shutil.disk_usage(project).free<minimum_free:raise ValueError('At least 20 GB free is required for snapshot growth')
    for path,target in [*databases,*extra]:
        if Path(path).is_symlink() or not Path(path).is_file():raise ValueError('Missing or symlink source: '+str(path))
    if manage_services:probe(project)
    from . import usb
    if key_material is None:
        salt=os.urandom(16);key=usb.password_key(password,salt)
    else:
        salt,key=key_material
        if len(salt)!=16 or len(key)!=32:raise ValueError('Invalid snapshot key material; nothing was stopped')
    snapshot=(Path(snapshot_root) if snapshot_root is not None else project/'.migration-file-snapshots')/uuid.uuid4().hex
    snapshot.mkdir(parents=True,mode=0o700)
    available=services() if manage_services else []
    free_before=shutil.disk_usage(project).free
    # Persist before stopping anything so an interruption has an explicit restore list.
    state={'format':2,'session':snapshot.name,'snapshot':str(snapshot),'salt':salt.hex(),'key':key.hex(),'phase':'preparing','services':available,'stopped':[],'files':[],'batch':1,'next_chunk':1,'offsets':{},'pending':None,'outstanding':[],'activation_allowed':False}
    session.save(state_file,state)
    stopped=[]
    if manage_services:print('Snapshot service pause: '+(', '.join(item['label'] for item in available) or 'none'),flush=True)
    pause_started=time.monotonic()
    try:
        for item in available:
            # Record the intention first: safe to bootstrap only if no longer loaded.
            stopped.append(item);state['stopped']=stopped;session.save(state_file,state)
            subprocess.run(['launchctl','bootout',item['domain']],check=True,capture_output=True,text=True)
        if manage_services:
            # An analysis process, another app instance or a collector outside the
            # managed agents must be closed explicitly, not killed by guesswork.
            paths=[str(Path(path).resolve()) for path,_ in databases]
            deadline=time.monotonic()+15
            while True:
                result=subprocess.run(['lsof','-t',*paths],capture_output=True,text=True)
                if result.returncode==1 and not result.stdout.strip() and not result.stderr.strip():break
                if result.returncode not in (0,1):raise ValueError('Could not establish that database users have closed')
                if time.monotonic()>=deadline:raise ValueError('Database handles remain open in PIDs '+result.stdout.strip().replace('\n',', ')+'; close those apps before retrying')
                time.sleep(.25)
        with ExitStack() as stack:
            for source,target in databases:
                source=Path(source).resolve()
                conn=stack.enter_context(closing(sqlite3.connect(source.as_uri()+'?mode=rw',uri=True,timeout=5)))
                # A writable SQLite handle may perform normal hot-journal recovery.
                # Checkpoint committed WAL bytes before freezing all DB writers.
                conn.execute('SELECT count(*) FROM sqlite_master').fetchone()
                mode=conn.execute('PRAGMA journal_mode').fetchone()[0]
                if mode=='wal':
                    result=conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
                    if result[0]:raise ValueError('WAL readers are still active: '+source.name)
                conn.execute('BEGIN EXCLUSIVE')
                if mode=='wal' and Path(str(source)+'-wal').exists() and Path(str(source)+'-wal').stat().st_size:
                    raise ValueError('A writer advanced the WAL during preparation; retry with all writers stopped')
                # Connections remain locked together until every file/config clone exists.
            for source,target in [*databases,*extra]:
                source=Path(source).resolve();destination=snapshot/target;destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                clone(source,destination)
                if source.stat().st_size!=destination.stat().st_size:raise ValueError('Clone size mismatch')
                os.chmod(destination,0o600)
                state['files'].append({'target':target,'path':str(destination),'size':destination.stat().st_size,'mtime_ns':destination.stat().st_mtime_ns,'database':any(target==dbtarget for _,dbtarget in databases)})
        # Closing unmodified EXCLUSIVE transactions releases locks; no SQL row copy.
        state['phase']='ready';state['captured_utc']=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat();session.save(state_file,state)
    except BaseException:
        state['phase']='preparation_failed';session.save(state_file,state);raise
    finally:
        try:resume_services(stopped) if manage_services and (state['phase']!='ready' or resume_on_success) else None
        finally:
            # Keep the original intended list as an operator recovery record.
            state['restore_attempted']=state['phase']!='ready' or resume_on_success;state['pause_seconds']=round(time.monotonic()-pause_started,3);session.save(state_file,state)
    return {'status':state['phase'],'session':state['session'],'files':len(state['files']),'bytes':sum(f['size'] for f in state['files']),'original_data_retained':True,'pause_seconds':state['pause_seconds'],'source_free_before':free_before,'source_free_after':shutil.disk_usage(project).free}
