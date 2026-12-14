"""Durable display preferences owned by the authenticated account, not market DBs."""
from contextlib import closing
import json
import os
import sqlite3
from . import auth, admin_routes, drawing_routes
from .public_access import same_origin
from Section_1_Global_Core.data_policy import INTERVALS

ENDPOINT='/api/chart_preferences'
MAX_BYTES=128*1024


def connection():
    path=auth.USERS_FILE.with_name('chart_preferences.sqlite3')
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.close(fd)
    conn=sqlite3.connect(path,timeout=5)
    conn.execute('CREATE TABLE IF NOT EXISTS chart_preferences '
        '(username TEXT, scope TEXT, symbol TEXT, timeframe TEXT, value TEXT NOT NULL, '
        'PRIMARY KEY(username,scope,symbol,timeframe))')
    conn.execute('CREATE TABLE IF NOT EXISTS chart_preference_order (username TEXT,scope TEXT,symbol TEXT,timeframe TEXT,revision INTEGER NOT NULL,apply_to_all INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(username,scope,symbol,timeframe))')
    return conn


def address(data):
    scope=data.get('scope');symbol=data.get('symbol');frame=data.get('timeframe')
    if scope not in ('default','coin','chart','workspace'):raise ValueError('Invalid preference scope')
    if scope in ('default','workspace'):
        if symbol is not None or frame is not None:raise ValueError('Unexpected preference address')
    else:
        symbol=drawing_routes.symbol(symbol)
        if scope=='chart' and frame not in INTERVALS:raise ValueError('Invalid timeframe')
        if scope=='coin' and frame is not None:raise ValueError('Unexpected coin timeframe')
    return scope,symbol or '',frame or ''


def validate_value(value,scope):
    if not isinstance(value,dict):raise ValueError('Settings must be an object')
    stack=[(value,0)]
    while stack:
        item,depth=stack.pop()
        if depth>16:raise ValueError('Settings nesting too deep')
        if isinstance(item,dict):stack.extend((v,depth+1) for v in item.values())
        elif isinstance(item,list):stack.extend((v,depth+1) for v in item)
    text=json.dumps(value,allow_nan=False,separators=(',',':'))
    if len(text.encode())>MAX_BYTES:raise ValueError('Settings too large')
    if scope=='workspace':
        if not {'symbol','timeframe'}<=set(value) or set(value)-{'symbol','timeframe','removedFeatures','hiddenFeatures','hudVisible'}:raise ValueError('Invalid chart selection')
        if 'hudVisible' in value and type(value['hudVisible']) is not bool:raise ValueError('Invalid HUD visibility')
        hidden=value.get('hiddenFeatures',[])
        if not isinstance(hidden,list) or len(hidden)>100 or any(not isinstance(x,str) or not 1<=len(x)<=80 for x in hidden):raise ValueError('Invalid hidden features')
        removed=value.get('removedFeatures',[])
        if not isinstance(removed,list) or len(removed)>100 or any(not isinstance(x,str) or not 1<=len(x)<=80 or any(ord(c)<32 for c in x) for x in removed):raise ValueError('Invalid removed features')
        drawing_routes.symbol(value['symbol'])
        if value['timeframe'] not in INTERVALS:raise ValueError('Invalid chart selection timeframe')
    return text


def handle_get(path,query,server):
    if path!=ENDPOINT:return None,None
    user=admin_routes.user(server)
    if user['role']=='guest':return 401,{'error':'Sign in required'}
    with closing(connection()) as conn,conn:
        rows=conn.execute('SELECT p.scope,p.symbol,p.timeframe,p.value,COALESCE(o.revision,0),COALESCE(o.apply_to_all,0) FROM chart_preferences p LEFT JOIN chart_preference_order o ON p.username=o.username AND p.scope=o.scope AND p.symbol=o.symbol AND p.timeframe=o.timeframe WHERE p.username=?',
                          (user['username'],)).fetchall()
    return 200,{'preferences':[{'scope':s,'symbol':coin or None,'timeframe':tf or None,
                              'value':json.loads(v),'revision':rev,'apply_to_all':bool(all_charts)} for s,coin,tf,v,rev,all_charts in rows]}


def handle_post(path,body,server):
    if path!=ENDPOINT:return None,None
    user=admin_routes.user(server)
    if user['role']=='guest':return 401,{'error':'Sign in required'}
    if not same_origin(server,server.headers.get('Origin')):return 403,{'error':'Cross-origin changes forbidden'}
    try:
        if len(body.encode())>MAX_BYTES:raise ValueError('Settings request too large')
        data=json.loads(body)
        if not isinstance(data,dict):raise ValueError('JSON object required')
        if set(data)-{'scope','symbol','timeframe','value','remove','apply_to_all'}:raise ValueError('Unexpected settings fields')
        scope,symbol,tf=address(data)
        all_charts=data.get('apply_to_all',False)
        if type(all_charts) is not bool or all_charts and scope!='default':raise ValueError('All-chart defaults require default scope')
        remove=data.get('remove',False)
        if type(remove) is not bool:raise ValueError('Invalid remove flag')
        text=None if remove else validate_value(data.get('value'),scope)
        key=(user['username'],scope,symbol,tf)
        metadata=None
        with closing(connection()) as conn,conn:
            conn.execute('BEGIN IMMEDIATE')
            if remove:
                conn.execute('DELETE FROM chart_preferences WHERE username=? AND scope=? AND symbol=? AND timeframe=?',key)
                conn.execute('DELETE FROM chart_preference_order WHERE username=? AND scope=? AND symbol=? AND timeframe=?',key)
            else:
                if not conn.execute('SELECT 1 FROM chart_preferences WHERE username=? AND scope=? AND symbol=? AND timeframe=?',key).fetchone():
                    if conn.execute('SELECT COUNT(*) FROM chart_preferences WHERE username=?',(user['username'],)).fetchone()[0]>=1024:
                        raise ValueError('Maximum 1024 saved preference scopes')
                conn.execute('INSERT OR REPLACE INTO chart_preferences VALUES (?,?,?,?,?)',(*key,text))
                revision=conn.execute('SELECT COALESCE(MAX(revision),0)+1 FROM chart_preference_order WHERE username=?',(user['username'],)).fetchone()[0]
                conn.execute('INSERT OR REPLACE INTO chart_preference_order VALUES (?,?,?,?,?,?)',(*key,revision,int(all_charts)))
                metadata={'revision':revision,'apply_to_all':all_charts}
        return 200,{'saved':True,'metadata':metadata}
    except (ValueError,TypeError,RecursionError) as error:return 400,{'error':str(error)}
