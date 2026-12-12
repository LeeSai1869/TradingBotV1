"""Optional isolated FCM transport for a frozen app without google-auth bundled."""
import json
from .child_environment import isolated
from pathlib import Path
import subprocess
from types import SimpleNamespace

BASE=Path.home()/'Library/Application Support/TradingIndicator/PushRuntime'
PYTHON=BASE/'bin/python3'
MARKER=BASE/'transport-ready.json'


def available():
    try:return PYTHON.is_file() and json.loads(MARKER.read_text()).get('protocol')==1
    except (OSError,ValueError,AttributeError):return False


def send(configuration,payload):
    if not available():raise ValueError('Set up the Android push runtime on this Mac first')
    request=dict(project_id=configuration['project_id'],service_account_file=configuration['service_account_file'],payload=payload)
    result=subprocess.run([str(PYTHON),str(Path(__file__).with_name('fcm_send.py'))],input=json.dumps(request),capture_output=True,text=True,env=isolated(),timeout=15)
    try:packet=json.loads(result.stdout)
    except ValueError:raise RuntimeError('Android transport did not return a delivery result') from None
    if result.returncode or not packet.get('accepted'):
        error=RuntimeError('FCM rejected notification');error.response=SimpleNamespace(status_code=packet.get('status'));raise error
