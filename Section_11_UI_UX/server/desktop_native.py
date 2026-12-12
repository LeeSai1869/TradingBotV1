"""Local macOS banner delivery, independent of a chart window being open."""
from contextlib import closing
import json
import math
from .child_environment import isolated
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import urlencode
from . import alerts,auth,admin_routes
from .public_access import same_origin
from Section_1_Global_Core.paths import data_path

HELPER=Path.home()/'Library/Application Support/TradingIndicator/Notifications.app/Contents/MacOS/NotificationHelper'
STORE=data_path('accounts/desktop_delivery.sqlite3',Path.home()/'.tradingbot/desktop_delivery.sqlite3')
_LOCK=threading.RLock()


def helper(command,payload=None):
    result=subprocess.run([str(HELPER),command],input=None if payload is None else json.dumps(payload),text=True,capture_output=True,env=isolated(),timeout=60 if command=='--request' else 15)
    try:packet=json.loads(result.stdout)
    except ValueError:raise ValueError('Native notification helper did not return its status') from None
    if result.returncode or packet.get('error'):raise ValueError(packet.get('error','macOS notification delivery failed'))
    return packet


def connect():
    STORE.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(STORE,os.O_CREAT|os.O_RDWR,0o600);os.close(fd)
    c=sqlite3.connect(STORE,timeout=1)
    c.execute('CREATE TABLE IF NOT EXISTS desktop(owner TEXT PRIMARY KEY,cursor INTEGER NOT NULL,enabled INTEGER NOT NULL,last_error TEXT NOT NULL DEFAULT \'\')')
    return c


def enrollment(owner):
    if not STORE.is_file():return None
    with closing(sqlite3.connect(STORE.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as c:
        return c.execute('SELECT cursor,enabled,last_error FROM desktop WHERE owner=?',(owner,)).fetchone()


def status(owner):
    if sys.platform!='darwin' or not HELPER.is_file():return dict(available=False,permission='unavailable',enabled=False)
    row=enrollment(owner);packet=helper('--status')
    return dict(available=True,permission=packet['permission'],enabled=bool(row and row[1]),last_error=row[2] if row else '')


def enable(owner):
    result=helper('--request')
    if result.get('permission')!='granted':return dict(available=True,enabled=False,permission=result.get('permission','denied'))
    with _LOCK:
        cursor=alerts.events(owner,None)['cursor']
        with closing(connect()) as c,c:
            c.execute('INSERT OR REPLACE INTO desktop(owner,cursor,enabled,last_error) VALUES (?,?,1,\'\')',(owner,cursor))
    return dict(available=True,permission='granted',enabled=True)


def notification(event,owner):
    symbol=str(event.get('symbol',''));interval=str(event.get('interval',''))
    details=event.get('details') if isinstance(event.get('details'),dict) else {}
    side=details.get('side') or {'decision.buy':'BUY','decision.sell':'SELL'}.get(event.get('field'))
    title=' '.join((symbol,interval,str(side or event.get('name','Trading signal')))).strip()
    def number(value):return format(value,'.10g') if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) else 'Unavailable'
    if side in ('BUY','SELL'):
        upper=details.get('upper') or {};lower=details.get('lower') or {}
        body='Price '+number(details.get('price'))+' · Confidence '+number(details.get('confidence'))+'/100\nSell zone upper '+number(upper.get('high'))+'\nBuy zone lower '+number(lower.get('low'))
    else:body=str(event.get('message') or 'Stored trading alert')
    query=urlencode(dict(symbol=symbol,interval=interval,at=event.get('bar_time','')))
    return dict(id='trading:'+owner+':'+str(event['seq']),title=title[:200],body=body[:3000],sound=event.get('sound','none')!='none',url='http://127.0.0.1:8000/?'+query)


def deliver_once():
    if not HELPER.is_file() or not STORE.is_file():return
    with closing(connect()) as c:rows=c.execute('SELECT owner,cursor FROM desktop WHERE enabled=1').fetchall()
    for owner,cursor in rows:
        if owner not in auth.users():continue
        previous=cursor;error=''
        for event in alerts.events(owner,cursor)['events'][:20]:
            with _LOCK:
                row=enrollment(owner)
                if not row or not row[1] or row[0]!=previous:break
                if not event.get('notify') or event.get('delivery_eligible') is False or time.time()*1000-event['created']>300000:
                    cursor=event['seq']
                else:
                    try:
                        with closing(alerts.open_db()) as source:blocked=alerts.delivery_block_reason(source,owner,event)
                        if not blocked:helper('--deliver',notification(event,owner))
                        cursor=event['seq']
                    except (OSError,ValueError,subprocess.SubprocessError):error='Native desktop delivery failed; check permission in Alerts settings'
                with closing(connect()) as c,c:
                    c.execute('UPDATE desktop SET cursor=?,last_error=? WHERE owner=? AND cursor=?',(cursor,error,owner,previous))
                previous=cursor
            if error:break


def start():
    stop=threading.Event()
    def loop():
        while not stop.is_set():
            try:deliver_once()
            except Exception as error:print('[desktop delivery] '+type(error).__name__,flush=True)
            stop.wait(2)
    threading.Thread(target=loop,name='desktop-notifications',daemon=True).start();return stop


def local(server):
    return server.client_address[0] in ('127.0.0.1','::1') and server.headers.get('Host') in ('127.0.0.1:'+str(server.server.server_port),'localhost:'+str(server.server.server_port))


def handle_get(path,server):
    if path!='/api/desktop/status':return None,None
    owner=admin_routes.user(server)
    if owner['role']=='guest':return 401,{'error':'Sign in required'}
    if not local(server):return 403,{'error':'Desktop setup is local to the Intel Mac'}
    try:return 200,status(owner['username'])
    except (OSError,ValueError,subprocess.SubprocessError):return 503,{'error':'Native desktop notification status unavailable'}


def handle_post(path,body,server):
    if path not in ('/api/desktop/enable','/api/desktop/test','/api/desktop/disable'):return None,None
    identity=admin_routes.user(server)
    if identity['role']=='guest':return 401,{'error':'Sign in required'}
    if not local(server) or not same_origin(server,server.headers.get('Origin')):return 403,{'error':'Desktop setup must be opened in the local app'}
    owner=identity['username']
    try:
        if not HELPER.is_file():raise ValueError('Install the native notification helper with the Git updater first')
        if path.endswith('/enable'):return 200,enable(owner)
        if path.endswith('/disable'):
            with _LOCK,closing(connect()) as c,c:c.execute('UPDATE desktop SET enabled=0 WHERE owner=?',(owner,))
            return 200,{'enabled':False}
        if not enrollment(owner) or not enrollment(owner)[1]:raise ValueError('Allow desktop notifications first')
        helper('--deliver',dict(id='test:'+owner+':'+str(time.time_ns()),title='Trading Indicator desktop test',body='This Intel Mac accepted a test delivery request.',sound=True,url='http://127.0.0.1:8000/'))
        return 200,{'accepted':True,'note':'macOS controls display, sound and Focus settings'}
    except (OSError,ValueError,subprocess.SubprocessError) as error:return 400,{'error':str(error) if isinstance(error,ValueError) else 'Native desktop notification request failed'}
