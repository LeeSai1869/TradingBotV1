"""Read-only desktop/mobile alert diagnostics. Never sends alerts or prints device tokens/keys."""
if __package__ in (None, ''):
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))

import argparse
from collections import Counter
import json
import sqlite3
import time
from pathlib import Path
from Section_11_UI_UX.server import auth, android_push, mobile_push, alerts


def inspect(path=None, owner=None, now=None):
    now=time.time() if now is None else now
    result={'android':android_push.status(),'web_push':mobile_push.status(),
            'accounts':[], 'devices':[], 'issues':[]}
    # Only public readiness/reasons are needed; no VAPID public key dump either.
    result['web_push'].pop('public_key',None)
    path=Path(path) if path is not None else auth.USERS_FILE.with_name('alerts.sqlite3')
    if not path.is_file():
        result['issues'].append('No alert database exists; device registration and event generation have not been confirmed.')
        return result
    conn=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
    conn.row_factory=sqlite3.Row
    try:
        tables={row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        owners=set()
        for table in ('signal_preferences','android_devices','push_devices','events','rules'):
            if table in tables:
                owners.update(row[0] for row in conn.execute(f'SELECT DISTINCT owner FROM {table}'))
        for user in sorted(owners):
            if owner is not None and user!=owner:continue
            prefs=dict(alerts.SIGNAL_DEFAULTS)
            saved=False
            if 'signal_preferences' in tables:
                row=conn.execute('SELECT spec FROM signal_preferences WHERE owner=?',(user,)).fetchone()
                if row:
                    saved=True
                    prefs.update(json.loads(row[0]))
            summary={'account':user,'signal_subscription_saved':saved,'delivery':{key:prefs.get(key) for key in
                ('enabled','notify','app','mobile','buy_notify','sell_notify','coins','timeframes')}}
            if not saved:result['issues'].append(f'{user}: no saved automatic BUY/SELL subscription; custom rules may still exist.')
            if not prefs.get('enabled'):result['issues'].append(f'{user}: automatic BUY/SELL generation is disabled.')
            if not prefs.get('notify'):result['issues'].append(f'{user}: desktop signal notifications are disabled.')
            if 'rules' in tables:
                rules=conn.execute('SELECT spec,status,cursor FROM rules WHERE owner=?',(user,)).fetchall()
                enabled=[r for r in rules if json.loads(r['spec']).get('enabled')]
                summary['rules']={'total':len(rules),'enabled':len(enabled),
                    'enabled_statuses':dict(Counter(r['status'] for r in enabled)),
                    'oldest_cursors':[{'symbol':json.loads(r['spec']).get('symbol'),
                        'interval':json.loads(r['spec']).get('interval'),'status':r['status'],'cursor':r['cursor']}
                        for r in sorted(enabled,key=lambda r:r['cursor'])[:8]]}
                rule_columns={r[1] for r in conn.execute('PRAGMA table_info(rules)')}
                if {'id','created'}<=rule_columns:
                    newest=conn.execute("SELECT id,spec,status,cursor,created FROM rules WHERE owner=? AND id NOT LIKE 'auto:%' AND id NOT LIKE 'scope:%' ORDER BY created DESC LIMIT 8",(user,)).fetchall()
                    summary['newest_custom_rules']=[{'name':json.loads(r['spec']).get('name'),
                        'symbol':json.loads(r['spec']).get('symbol'),'interval':json.loads(r['spec']).get('interval'),
                        'field':json.loads(r['spec']).get('field'),'operator':json.loads(r['spec']).get('operator'),
                        'enabled':json.loads(r['spec']).get('enabled'),'status':r['status'],'cursor':r['cursor'],
                        'created_utc_ms':r['created']} for r in newest]
                failed=sum(r['status'].startswith('Evaluation error:') for r in enabled)
                if failed:result['issues'].append(f'{user}: {failed} enabled alert rules are failing evaluation; delivery cannot recover until the evaluator is fixed.')
                if not enabled:result['issues'].append(f'{user}: no enabled alert rules.')
            if not prefs.get('mobile'):result['issues'].append(f'{user}: mobile signal delivery is disabled.')
            if 'events' in tables:
                row=conn.execute('SELECT COUNT(*),MAX(created),MAX(seq) FROM events WHERE owner=?',(user,)).fetchone()
                summary.update(event_count=row[0],latest_event_age_seconds=None if row[1] is None else round(now-row[1]/1000,1))
                event_columns={r[1] for r in conn.execute('PRAGMA table_info(events)')}
                if 'packet' in event_columns:
                    recent=conn.execute('SELECT seq,created,packet FROM events WHERE owner=? ORDER BY seq DESC LIMIT 5',(user,)).fetchall()
                    summary['latest_event_samples']=[{'seq':r['seq'],'created_utc_ms':r['created'],
                        'name':json.loads(r['packet']).get('name'),'field':json.loads(r['packet']).get('field'),
                        'message':json.loads(r['packet']).get('message'),
                        'signal_utc_ms':(json.loads(r['packet']).get('details') or {}).get('signal_ms')} for r in recent]

            result['accounts'].append(summary)
            registered=0
            for table,transport in (('android_devices','android'),('push_devices','web_push')):
                if table not in tables:continue
                fields='cursor,failures,next_try,last_error'+(',enabled,sound' if transport=='android' else ',last_sent')
                for row in conn.execute(f'SELECT {fields} FROM {table} WHERE owner=?',(user,)):
                    registered+=1
                    device={'account':user,'transport':transport,**dict(row)}
                    device['retry_in_seconds']=max(0,round(device.pop('next_try')-now,1))
                    if 'events' in tables:
                        device['recent_events_after_cursor']=conn.execute('SELECT COUNT(*) FROM events WHERE owner=? AND seq>? AND created>=?',(user,row['cursor'],(now-300)*1000)).fetchone()[0]
                    if 'rules' in tables:
                        rule_cols={r[1] for r in conn.execute('PRAGMA table_info(rules)')}
                        if {'revision','created','spec','id'}<=rule_cols and 'events' in tables:
                            pending=conn.execute('SELECT rule_id,packet FROM events WHERE owner=? AND seq>? ORDER BY seq LIMIT 100',(user,row['cursor'])).fetchall()
                            reasons=Counter(alerts.delivery_block_reason(conn,user,json.loads(e['packet'])|{'rule_id':e['rule_id']}) or 'eligible' for e in pending)
                            device['next_batch_delivery']=dict(reasons)
                    result['devices'].append(device)
                    if device.get('enabled')==0:result['issues'].append(f'{user}: Android device notifications are disabled.')
                    if device['last_error']:result['issues'].append(f"{user}: {transport}: {device['last_error']}")
            if not registered:result['issues'].append(f'{user}: no registered mobile device.')
        if not result['android']['ready'] and not result['web_push']['ready']:
            result['issues'].append('Neither Android FCM nor browser Web Push is configured in this Python environment.')
        if not result['accounts']:result['issues'].append('No matching account activity or registered devices found.')
    finally:conn.close()
    result['note']='Configuration/registration does not prove phone receipt. Check phone permission/channel settings and backend uptime. Events older than 5 minutes are not pushed.'
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user',help='Limit output to one account')
    args=parser.parse_args()
    print(json.dumps(inspect(owner=args.user),indent=2))
