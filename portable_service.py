"""One login supervisor, bounded worker restart and small operator status files."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time

LABEL = 'com.tradingindicator.portable'


def login_document(executable, profile):
    profile = Path(profile).resolve()
    return {'Label': LABEL, 'ProgramArguments': [str(Path(executable).resolve()), '--data-dir', str(profile), '--no-browser'],
            'RunAtLoad': True, 'KeepAlive': True, 'ThrottleInterval': 30,
            'WorkingDirectory': str(profile), 'ProcessType': 'Standard',
            'ExitTimeOut': 45, 'StandardOutPath': str(profile / 'logs/supervisor.log'),
            'StandardErrorPath': str(profile / 'logs/supervisor-error.log')}


def install_login(executable, profile, *, start=True):
    if sys.platform != 'darwin': raise ValueError('Login installation currently requires macOS')
    profile = Path(profile).resolve()
    fresh=(profile/'profile.json').is_file() and (profile/'accounts/users.json').is_file() and json.loads((profile/'profile.json').read_text()).get('new_installation_ready') is True
    if (profile / 'migration-pending.json').exists() or not ((profile / 'handover-complete.json').is_file() or fresh):
        raise ValueError('Complete the verified Intel handover before enabling automatic startup')
    target = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')
    doc = login_document(executable, profile)
    if target.exists() and plistlib.loads(target.read_bytes())['ProgramArguments'] != doc['ProgramArguments']:
        raise ValueError('A different portable profile already owns the login agent')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(plistlib.dumps(doc)); target.chmod(0o600)
    domain = f'gui/{os.getuid()}'
    subprocess.run(['launchctl', 'enable', domain + '/' + LABEL], check=True, capture_output=True, text=True)
    if start and subprocess.run(['launchctl', 'print', domain + '/' + LABEL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        subprocess.run(['launchctl', 'bootstrap', domain, str(target)], check=True, capture_output=True, text=True)
    return target


def running(profile):
    """Only reuse the supervisor belonging to this exact local profile."""
    try:
        value = json.loads((Path(profile) / 'state/supervisor.json').read_text())
        if value['profile'] != str(Path(profile).resolve()) or value['status'] != 'running': return False
        os.kill(value['pid'], 0)
        # A stale PID must not turn into a false positive after PID reuse.
        if abs(time.time() - value['updated']) > 90: return False
        return True
    except (OSError, ValueError, KeyError): return False


class Supervisor:
    def __init__(self, profile, commands, *, popen=subprocess.Popen, clock=time.monotonic):
        self.profile = Path(profile).resolve(); self.commands = commands; self.popen = popen; self.clock = clock
        self.workers = {}; self.files = ExitStack(); self.last_status = 0

    def start(self):
        for name in self.commands:
            self.workers[name] = {'process': None, 'failures': 0, 'next_start': 0, 'started': 0}
        self.tick()

    def tick(self):
        now = self.clock()
        for name, item in self.workers.items():
            process = item['process']
            if process is not None and process.poll() is not None:
                code = process.returncode
                item['process'] = None
                if now - item['started'] > 300: item['failures'] = 0
                item['failures'] += 1
                item['next_start'] = now + min(120, 2 ** min(item['failures'], 7))
                print(f'[supervisor] {name} exited={code}; retry_in={item["next_start"] - now:.0f}s; see {name}.log', flush=True)
            if item['process'] is None and now >= item['next_start']:
                output = self.files.enter_context((self.profile / 'logs' / (name + '.log')).open('ab', buffering=0)) if 'output' not in item else item['output']
                item['output'] = output
                try:
                    item['process'] = self.popen(self.commands[name], stdout=output, stderr=subprocess.STDOUT)
                    item['started'] = now
                except OSError as error:
                    item['failures'] += 1; item['next_start'] = now + min(120, 2 ** min(item['failures'], 7))
                    print(f'[supervisor] {name} start failed: {error}', flush=True)
        if now - self.last_status >= 10 or not self.last_status:
            self.write_status('running'); self.last_status = now

    def write_status(self, status):
        target=self.profile/'state/supervisor.json';target.parent.mkdir(parents=True,exist_ok=True)
        value={'pid': os.getpid(), 'profile': str(self.profile), 'status': status,
             'updated': time.time(), 'workers': {name: {'pid': item['process'].pid if item['process'] else None,
             'state': 'running' if item['process'] else 'restart_backoff', 'restarts': item['failures']} for name, item in self.workers.items()}}
        with tempfile.NamedTemporaryFile(mode='w',dir=target.parent,delete=False) as stream:
            temporary=Path(stream.name);os.chmod(temporary,0o600);json.dump(value,stream)
        temporary.replace(target)

    def close(self):
        # Stop producers first; leave the HTTP service until their shutdown completes.
        for name in ('runner', 'liquidity', 'backend'):
            process = self.workers.get(name, {}).get('process')
            if process is None or process.poll() is not None: continue
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill(); process.wait()
        self.write_status('stopped'); self.files.close()
