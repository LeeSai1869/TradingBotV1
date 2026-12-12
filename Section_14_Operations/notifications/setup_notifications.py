"""Install the small local macOS notification helper using existing Apple tools."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
BASE=Path.home()/'Library/Application Support/TradingIndicator'
APP=BASE/'Notifications.app'
EXECUTABLE=APP/'Contents/MacOS/NotificationHelper'


def run(args,**kwargs):return subprocess.run([str(a) for a in args],check=True,text=True,**kwargs)


def desktop():
    if sys.platform!='darwin':raise ValueError('Run notification setup on the Intel Mac.')
    source=Path(__file__).with_name('NotificationHelper.swift');digest=hashlib.sha256(source.read_bytes()).hexdigest()
    marker=APP/'Contents/Resources/source.sha256'
    if EXECUTABLE.is_file() and marker.is_file() and marker.read_text()==digest:
        print('Native notification helper is current.');return
    BASE.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(prefix='notifications-',dir=BASE) as temp:
        app=Path(temp)/'Notifications.app';binary=app/'Contents/MacOS/NotificationHelper';binary.parent.mkdir(parents=True)
        resources=app/'Contents/Resources';resources.mkdir()
        print('Preparing macOS notification helper with installed Apple tools…',flush=True)
        run(['xcrun','swiftc','-swift-version','5','-O','-target',platform.machine()+'-apple-macos12.0','-framework','AppKit','-framework','UserNotifications',source,'-o',binary])
        info=dict(CFBundleIdentifier='com.tradingindicator.notifications',CFBundleName='Trading Indicator Notifications',CFBundleDisplayName='Trading Indicator Notifications',CFBundleExecutable='NotificationHelper',CFBundlePackageType='APPL',CFBundleVersion='1',CFBundleShortVersionString='1.0',LSUIElement=True,LSMinimumSystemVersion='12.0')
        with (app/'Contents/Info.plist').open('wb') as stream:plistlib.dump(info,stream)
        (resources/'source.sha256').write_text(digest)
        run(['codesign','--force','--sign','-',app])
        registrar=Path('/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister')
        previous=BASE/'Notifications.previous.app'
        if previous.exists():shutil.rmtree(previous)
        if APP.exists():APP.rename(previous)
        try:
            shutil.move(str(app),str(APP));run([registrar,'-f',APP])
            result=json.loads(run([EXECUTABLE,'--status'],capture_output=True,timeout=15).stdout)
            if result.get('protocol')!=1:raise ValueError('Notification helper did not pass its native status check.')
        except BaseException:
            if APP.exists():shutil.rmtree(APP)
            if previous.exists():previous.rename(APP)
            raise
    print('Native notification helper ready. Allow notifications in the app’s Alerts settings.',flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--desktop',action='store_true');args=parser.parse_args()
    if args.desktop:desktop()

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        print('Notification setup stopped:',error,file=sys.stderr);raise SystemExit(1)
