"""Apply verified Git source/assets to the existing source-mode Intel bundle.

No package installer, native runtime replacement or data-directory deletion.
The installed executable must prove it imported the new source before restart.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
import time

APP=Path('/Applications/TradingIndicator.app')
PREFIXES=('Section_1_Global_Core/','Section_11_UI_UX/','Section_12_Research/ui/strategy_analyzer/')
EXTRA_CODE={'Section_8_Decision_Engine/strategy_analyzer.py','Section_8_Decision_Engine/strategy_memory.py','Section_12_Research/cli/strategy_analyzer_workspace.py'}
SIGNATURE='87bb82e9b2a7c3e6b8ddcba6fd532165d164ccced7e61df6d8d75b0699eadbab'


def run(args,**kwargs):return subprocess.run(list(map(str,args)),check=True,text=True,**kwargs)


def plan(root,app,manifest):
    app=app.resolve();resources=app/'Contents/Resources'
    if not (resources/'Section_1_Global_Core/migration/status.py').is_file():
        raise ValueError('Installed app does not expose its source modules. No files changed.')
    result=[]
    for row in manifest['files']:
        name=row['path'];relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts or (not name.startswith(PREFIXES) and name not in EXTRA_CODE) or relative.suffix not in ('.py','.js','.html','.css'):
            raise ValueError('Unexpected code update path: '+name)
        source=root/relative;target=resources/relative
        if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe source path')
        if not target.resolve().is_relative_to(app):raise ValueError('Code target escapes app bundle')
        if hashlib.sha256(source.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Git file checksum mismatch: '+name)
        result.append((source,target))
    if not result:raise ValueError('Empty update')
    return result


def background_processes(executable):
    result=run(['ps','-axo','command='],capture_output=True)
    return [line for line in result.stdout.splitlines() if line.lstrip().startswith(str(executable)+' ') and
            (' --worker ' in line or ' --no-browser' in line)]


def sign_app():
    run(['sudo','/usr/bin/codesign','--force','--sign','-',
         '--preserve-metadata=identifier,entitlements,flags',APP])


def backup_preferences(profile,backup):
    source=profile/'accounts/chart_preferences.sqlite3'
    if not source.is_file():return None
    target=backup/'chart_preferences.sqlite3'
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as reader,closing(sqlite3.connect(target)) as copy:
        reader.backup(copy)
        if copy.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Chart settings backup verification failed. No app code replaced.')
    target.chmod(0o600)
    return target


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if sys.platform!='darwin' or platform.machine()!='x86_64':raise ValueError('Run the updater on the Intel Mac.')
    root=Path(__file__).resolve().parents[2];home=Path.home();profile=home/'TradingIndicatorData'
    if not (profile/'profile.json').is_file() or (profile/'migration-pending.json').exists():
        raise ValueError('An active installed profile is required. No files changed.')
    executable=APP/'Contents/MacOS/TradingIndicator'
    with (APP/'Contents/Info.plist').open('rb') as stream:base=plistlib.load(stream)['CFBundleShortVersionString']
    if tuple(int(v) for v in base.split('.'))<(0,6,4):raise ValueError('This code update requires the existing 0.6.4 or newer native base.')
    manifest=json.loads((Path(__file__).parent/'code-update-manifest.json').read_text())
    files=plan(root,APP,manifest)
    revision=run(['git','-C',root,'rev-parse','HEAD'],capture_output=True).stdout.strip()
    print(f"Verified {len(files)} code/assets files for {manifest['version']}. Runtime and databases are retained.",flush=True)
    if args.check:return 0
    run([sys.executable,root/'Section_14_Operations/notifications/setup_notifications.py','--desktop'])
    run(['sudo','-v'])
    service=f'gui/{os.getuid()}/com.tradingindicator.portable'
    agent=home/'Library/LaunchAgents/com.tradingindicator.portable.plist'
    loaded=subprocess.run(['launchctl','print',service],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
    backup=Path(tempfile.mkdtemp(prefix='TradingIndicator-code-',dir=home/'Library/Caches'));backup.chmod(0o700)
    settings_backup=backup_preferences(profile,backup)
    if settings_backup:print("Chart settings backup verified: "+str(settings_backup),flush=True)
    previous=[];changed=False
    marker=APP/'Contents/Resources/.code-release.json'
    if not marker.resolve().is_relative_to(APP.resolve()):raise ValueError('Unsafe code revision marker')
    try:
        for number,(source,target) in enumerate(files):
            saved=backup/str(number)
            if target.exists():shutil.copy2(target,saved);previous.append((target,saved))
            else:previous.append((target,None))
        if marker.exists():shutil.copy2(marker,backup/'previous-marker.json')
        if loaded:run(['launchctl','bootout',service])
        for _ in range(55):
            if not background_processes(executable):break
            time.sleep(1)
        else:raise ValueError('A background worker did not stop. No code replaced.')
        # Only native chart clients, never Terminal/VS Code or other applications.
        processes=run(['ps','-axo','pid=,command='],capture_output=True).stdout.splitlines()
        for line in processes:
            fields=line.strip().split(None,1)
            if len(fields)==2 and fields[1] in (str(executable),str(executable)+' --chart-window'):
                try:os.kill(int(fields[0]),15)
                except ProcessLookupError:pass
        changed=True
        for source,target in files:
            run(['sudo','mkdir','-p',target.parent]);run(['sudo','cp',source,target])
        metadata={'version':manifest['version'],'revision':revision,'files':manifest['files']}
        staged=backup/'applied.json';staged.write_text(json.dumps(metadata))
        run(['sudo','cp',staged,marker])
        sign_app()
        # A read-only invocation proves source-mode imports; a PYZ-only bundle
        # cannot report this marker through the patched status module.
        checked=run([executable,'--status'],capture_output=True,timeout=90)
        status=json.loads(checked.stdout)
        if status.get('code_revision')!=revision or status.get('formula_signature')!=SIGNATURE or not all(status.get('code_capabilities',{}).get(k) for k in ('live_ingest','async_emas','entry_exit_routing','research_field_catalog','native_desktop')):
            raise ValueError('Installed executable did not load compatible updated code; restoring previous files.')
        run([executable,'--data-dir',profile,'--enable-login','--no-browser'],timeout=90)
        run(['open',APP])
        print(f"Updated installed app code to {manifest['version']}; background startup restored. Code backup: {backup}",flush=True)
        print('No market/account database or runtime package was replaced.',flush=True)
    except BaseException:
        if changed:
            # Stop a partially started new supervisor before restoring its code.
            subprocess.run(['launchctl','bootout',service],capture_output=True)
            for _ in range(55):
                if not background_processes(executable):break
                time.sleep(1)
            for target,saved in previous:
                if saved is not None:run(['sudo','cp',saved,target])
                else:run(['sudo','rm','-f',target])
            if (backup/'previous-marker.json').exists():run(['sudo','cp',backup/'previous-marker.json',marker])
            else:run(['sudo','rm','-f',marker])
            sign_app()
        if loaded:subprocess.run(['launchctl','bootstrap',f'gui/{os.getuid()}',agent],capture_output=True)
        raise
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        if isinstance(error,subprocess.CalledProcessError) and error.stderr:print(error.stderr,file=sys.stderr)
        print('Code update stopped:',error,file=sys.stderr);raise SystemExit(1)
