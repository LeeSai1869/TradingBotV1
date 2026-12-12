"""Read-only notification pipeline status; never exposes credentials/device tokens."""
import json
from contextlib import closing
import sqlite3
import os
import sys
from . import auth,android_push,mobile_push,public_access,desktop_native,fcm_runtime


def report():
    result=dict(profile=os.environ.get('TRADINGBOT_DATA_DIR'),account_store=str(auth.USERS_FILE.parent),runtime=sys.executable,android=android_push.status(),web_push=mobile_push.status(),origin_consistent=True,
                store='MISSING',accounts=[],devices={})
    result['android_transport']=dict(bundled_dependencies=android_push.native_dependencies(),isolated_runtime=fcm_runtime.available())
    result['native_desktop']=dict(helper_installed=sys.platform=='darwin' and desktop_native.HELPER.is_file(),enrollments=[])
    if desktop_native.STORE.is_file():
        with closing(sqlite3.connect(desktop_native.STORE.resolve().as_uri()+'?mode=ro',uri=True,timeout=.5)) as c:
            result['native_desktop']['enrollments']=[dict(account=r[0],enabled=bool(r[1]),last_error=r[2]) for r in c.execute('SELECT owner,enabled,last_error FROM desktop')]
    try:public_access.configured_origin()
    except (ValueError,OSError):result['origin_consistent']=False
    path=auth.USERS_FILE.with_name('alerts.sqlite3')
    if not path.is_file():return result
    conn=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.5)
    try:
        conn.execute('BEGIN')
        tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        result['store']='READABLE'
        if 'events' in tables:
            row=conn.execute('SELECT COUNT(*),MAX(created) FROM events').fetchone()
            result['stored_events']=row[0];result['last_event_created_ms']=row[1]
        if 'signal_preferences' in tables:
            for owner,encoded in conn.execute('SELECT owner,spec FROM signal_preferences ORDER BY owner'):
                spec=json.loads(encoded)
                result['accounts'].append(dict(account=owner,monitoring=spec.get('enabled',True),desktop=spec.get('notify',True),
                    mobile=spec.get('mobile',False),buy=spec.get('buy_notify',True),sell=spec.get('sell_notify',True),
                    muted_mobile_coins=sum(flags.get('mobile') is False for flags in spec.get('coins',{}).values()),
                    muted_mobile_timeframes=sum(flags.get('mobile') is False for flags in spec.get('timeframes',{}).values())))
        for name,table in (('android','android_devices'),('web_push','push_devices')):
            if table not in tables:continue
            columns={r[1] for r in conn.execute('PRAGMA table_info('+table+')')}
            enabled='SUM(CASE WHEN enabled=1 THEN 1 ELSE 0 END)' if 'enabled' in columns else 'COUNT(*)'
            row=conn.execute('SELECT COUNT(*),'+enabled+',SUM(CASE WHEN failures>0 THEN 1 ELSE 0 END) FROM '+table).fetchone()
            result['devices'][name]=dict(registered=row[0],enabled=row[1] or 0,retrying=row[2] or 0)
            result.setdefault('devices_by_account',{})[name]={owner:count for owner,count in conn.execute('SELECT owner,COUNT(*) FROM '+table+' GROUP BY owner')}
        if 'rules' in tables:
            result['rule_status_counts']={status:count for status,count in conn.execute('SELECT status,COUNT(*) FROM rules GROUP BY status')}
        return result
    finally:conn.close()
