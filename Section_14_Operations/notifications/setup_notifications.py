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
import zipfile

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
        app=Path(temp)/'Notifications.app';binary=app/'Contents/MacOS/NotificationHelper'
        archive=source.parent/'native/Notifications-Intel.zip'
        metadata=archive.with_suffix('.json')
        if platform.machine()=='x86_64' and archive.is_file() and metadata.is_file():
            spec=json.loads(metadata.read_text())
            if spec.get('source_sha256')!=digest or spec.get('sha256')!=hashlib.sha256(archive.read_bytes()).hexdigest() or spec.get('architecture')!='x86_64':
                raise ValueError('Native helper checksum/source mismatch; no helper replaced.')
            with zipfile.ZipFile(archive) as packed:
                items=packed.infolist()
                if len(items)>64 or sum(v.file_size for v in items)>8_000_000:raise ValueError('Unexpected helper archive size')
                for item in items:
                    path=Path(item.filename)
                    if path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0]!='Notifications.app' or ((item.external_attr>>16)&0o170000)==0o120000:
                        raise ValueError('Unsafe helper archive path')
                packed.extractall(temp)
            binary.chmod(0o755)
            run(['codesign','--verify','--strict',app])
            print('Verified prebuilt macOS Intel notification helper.',flush=True)
        else:
            binary.parent.mkdir(parents=True);resources=app/'Contents/Resources';resources.mkdir()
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


def choose(prompt):
    # Fixed prompts are source-owned; paths come back privately from macOS.
    return Path(run(['osascript','-e','POSIX path of (choose file with prompt '+json.dumps(prompt)+')'],capture_output=True).stdout.strip())


def android(args):
    profile=Path.home()/'TradingIndicatorData';accounts=profile/'accounts'
    if not (profile/'profile.json').is_file():raise ValueError('Active Intel profile is required.')
    origin=args.origin or input('Phone app Laptop HTTPS address: ').strip()
    if '://' not in origin:origin='https://'+origin
    from urllib.parse import urlparse
    parsed=urlparse(origin)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,443) or parsed.path not in ('','/') or parsed.query or parsed.fragment:
        raise ValueError('Use the phone HTTPS server address without a path or credentials.')
    origin='https://'+parsed.hostname.lower()
    google=args.google_services or choose('Select google-services.json downloaded for your Trading Alerts Android app')
    service=args.service_account or choose('Select the Firebase service-account JSON downloaded for the SAME project')
    sys.path.insert(0,str(ROOT))
    from Section_14_Operations.configuration.configure_android import configure
    public=accounts/'public_access.json'
    if public.is_file() and json.loads(public.read_text()).get('origin') not in (None,origin.rstrip('/')):
        raise ValueError('Use the existing configured HTTPS address; sender settings were not changed.')
    current=accounts/'android_push.json'
    google_data=json.loads(Path(google).read_text())
    if 'project_info' not in google_data:raise ValueError('First choose google-services.json from Firebase Project settings / General / Android app.')
    project=google_data['project_info']['project_id']
    secret_data=json.loads(Path(service).read_text())
    if secret_data.get('type')!='service_account':raise ValueError('Second choose the private-key JSON from Firebase Project settings / Service accounts / Generate new private key. It is a different file from google-services.json.')
    if secret_data.get('project_id')!=project:raise ValueError('The two selected files belong to different Firebase projects. Select both from the existing Trading Alerts project.')
    if not secret_data.get('private_key') or not secret_data.get('client_email'):raise ValueError('The service-account JSON is missing its private key or account email. Download a new private key from the same Firebase project.')
    if current.is_file() and json.loads(current.read_text()).get('project_id')!=project:
        raise ValueError('Use the existing Firebase project; no device registration was changed.')
    runtime=BASE/'PushRuntime';python=runtime/'bin/python3'
    marker=runtime/'transport-ready.json'
    if not python.is_file():run([sys.executable,'-m','venv',runtime])
    print('Preparing isolated Android sender dependencies; the trading runtime is unchanged…',flush=True)
    run([python,'-m','pip','install','--disable-pip-version-check','--only-binary=:all:','google-auth==2.40.3','requests>=2.31,<3','urllib3>=1.26.20,<2'])
    run([python,'-c','import google.auth,google.oauth2.service_account,requests'])
    try:check=run([python,ROOT/'Section_11_UI_UX/server/fcm_send.py','--validate'],input=json.dumps(dict(project_id=project,service_account_file=str(service))),capture_output=True)
    except subprocess.CalledProcessError as error:
        try:kind=json.loads(error.stdout).get('error','UnknownError')
        except (ValueError,TypeError):kind='TransportStartupError'
        if kind not in ('ValueError','MalformedError','InvalidValue','TypeError','KeyError','FileNotFoundError','PermissionError','ImportError','ModuleNotFoundError','TransportStartupError'):kind='ValidationError'
        raise ValueError('Firebase key validation failed ('+kind+'). No credential contents were printed. Check that the second file is a service-account private-key JSON; report this error type if it is.') from None
    if not json.loads(check.stdout).get('validated'):raise ValueError('The Firebase service-account key could not be validated')
    marker.write_text(json.dumps(dict(protocol=1)));marker.chmod(0o600)
    accounts.mkdir(parents=True,exist_ok=True,mode=0o700)
    backup=Path(tempfile.mkdtemp(prefix='push-backup-',dir=BASE));backup.chmod(0o700)
    for name in ('android_push.json','firebase-service-account.json'):
        if (accounts/name).exists():shutil.copy2(accounts/name,backup/name)
    # configure validates package/project agreement before writing either file.
    configure(origin,google,service,'com.tradingindicator.alerts',accounts)
    print('Android sender configured in the active Intel profile. Existing alert history and device registration are retained.')
    print('The running sender reloads this configuration automatically. No app reinstall is required.')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--desktop',action='store_true');parser.add_argument('--android',action='store_true');parser.add_argument('--origin');parser.add_argument('--configure-origin',action='store_true');parser.add_argument('--google-services',type=Path);parser.add_argument('--service-account',type=Path);args=parser.parse_args()
    if args.configure_origin:
        profile=Path.home()/'TradingIndicatorData'
        if not (profile/'profile.json').is_file():raise ValueError('Active Intel profile is required.')
        os.environ['TRADINGBOT_DATA_DIR']=str(profile)
        sys.path.insert(0,str(ROOT))
        from Section_11_UI_UX.server.public_access import save_origin
        print('Configured HTTPS origin:',save_origin(args.origin))
        print('The backend reloads this setting automatically. Authentication remains required.')
    if args.desktop:desktop()
    if args.android:android(args)

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
        print('Notification setup stopped:',error,file=sys.stderr);raise SystemExit(1)
