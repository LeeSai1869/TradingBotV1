"""Short-lived chart hints; never an enable/pause policy or a feature checkpoint."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from .paths import data_path

FILE=data_path('state/visible_charts.json',Path(__file__).with_name('visible_charts.json'))
_LOCK=threading.Lock()


def read():
    try:
        values=json.loads(FILE.read_text())
        return {k:v for k,v in values.items() if isinstance(v,dict) and isinstance(v.get('seen'),(int,float))} if isinstance(values,dict) else {}
    except (OSError,ValueError):return {}


def touch(account,symbol,interval):
    now=time.time()
    with _LOCK:
        values={k:v for k,v in read().items() if now-v.get('seen',0)<60}
        values[account]={'symbol':symbol,'interval':interval,'seen':now}
        values=dict(sorted(values.items(),key=lambda item:item[1]['seen'],reverse=True)[:8])
        FILE.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',dir=FILE.parent,delete=False) as stream:
            temporary=Path(stream.name);os.chmod(temporary,0o600);json.dump(values,stream)
        temporary.replace(FILE)


def pairs():
    now=time.time()
    return [(v['symbol'],v['interval']) for v in read().values()
            if now-v.get('seen',0)<60 and 'symbol' in v and 'interval' in v]
