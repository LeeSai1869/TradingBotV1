"""Per-account stored-candle alerts. No exchange requests and no chart dependency."""
import base64
import binascii
import json
import math
import os
import sqlite3
import threading
import time
import uuid
from . import auth, live_candle, notification_payload
from Section_1_Global_Core import data_policy, data_admin
from Section_1_Global_Core.memory_storage.Storage import db, features_store
from Section_1_Global_Core.memory_storage.market_data.update_klines import INTERVAL_MS

FIELDS = {f'client.{key}': f'Candle {key}' for key in ('high','low','close')}
FIELDS.update({f'features.{key}': key.replace('_',' ').upper() for key in features_store.COLUMNS if key not in {'symbol','interval','open_time'}})
LIVE_FIELDS = {f'client.{key}' for key in ('high','low','close')} | {f'features.ema{p}' for p in (7,25,50,100,200,300)} | {'features.rsi','features.prev_rsi','features.rsi_change'}
FIELDS.update({'features.di_plus':'+DI','features.di_minus':'−DI','features.di_direction':'DI direction (signed)','features.di_spread':'DI spread'})
FIELDS.update({'decision.buy':'BUY · current Decision Engine','decision.sell':'SELL · current Decision Engine'})
FIELDS.pop('features.formula_version', None)
FIELDS['features.change_percent'] = 'Close change (fraction: 0.01 = 1%; formula v2)'
OPERATORS = {'above','at_or_above','below','at_or_below','equals','crosses_above','crosses_below'}
SOUNDS = {'chime','bell','alarm','none'}


def display_value(value, field):
    """Round presentation only; rule evaluation keeps the original number."""
    raw = {'client.high','client.low','client.close'} | {
        f'features.{key}' for key in ('c','o','h','l','c1','o1','h1','l1','current_price','prev_close')}
    return str(value) if field in raw else f'{value:.2f}'


def condition_message(spec,value,target,*,live=False):
    labels={'features.di_minus':'DI−','features.di_plus':'DI+',
            'features.di_spread':'Absolute DI spread','features.rsi':'RSI'}
    def label(field):return labels.get(field,FIELDS.get(field,field))
    field=spec['field'];other=spec.get('target_field')
    threshold=display_value(target,other or field)
    comparison=f"{label(other)} ({threshold})" if other else threshold
    wording={'above':'is above','at_or_above':'is at or above',
             'below':'is below','at_or_below':'is at or below','equals':'equals',
             'crosses_above':'crossed above','crosses_below':'crossed below'}
    return (f"{spec['symbol']} {spec['interval']}: {'Live ' if live else ''}"
            f"{label(field)} {wording[spec['operator']]} {comparison}. "
            f"Current {label(field)}: {display_value(value,field)}.")


def open_db():
    path = auth.USERS_FILE.with_name('alerts.sqlite3')
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(path,os.O_CREAT | os.O_RDWR,0o600);os.close(fd)
    conn=sqlite3.connect(path,timeout=5)
    conn.row_factory=sqlite3.Row
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS rules(id TEXT PRIMARY KEY,owner TEXT NOT NULL,spec TEXT NOT NULL,
            cursor INTEGER NOT NULL,epoch TEXT NOT NULL,created INTEGER NOT NULL,revision TEXT NOT NULL,status TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS rules_owner ON rules(owner);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,owner TEXT NOT NULL,rule_id TEXT NOT NULL,
            epoch TEXT NOT NULL,bar_time INTEGER NOT NULL,created INTEGER NOT NULL,packet TEXT NOT NULL,
            UNIQUE(rule_id,epoch,bar_time));
        CREATE TABLE IF NOT EXISTS android_devices(id TEXT PRIMARY KEY,owner TEXT NOT NULL,token TEXT NOT NULL,cursor INTEGER NOT NULL,enabled INTEGER NOT NULL DEFAULT 1,sound INTEGER NOT NULL DEFAULT 1,failures INTEGER NOT NULL DEFAULT 0,next_try REAL NOT NULL DEFAULT 0,last_error TEXT NOT NULL DEFAULT '',touched REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS android_devices_owner ON android_devices(owner);
        CREATE TABLE IF NOT EXISTS push_devices(id TEXT PRIMARY KEY,owner TEXT NOT NULL,subscription TEXT NOT NULL,cursor INTEGER NOT NULL,failures INTEGER NOT NULL,next_try REAL NOT NULL,last_error TEXT NOT NULL,last_sent INTEGER,touched REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS push_devices_owner ON push_devices(owner);
        CREATE TABLE IF NOT EXISTS custom_sounds(id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, mime TEXT NOT NULL, data BLOB NOT NULL);
        CREATE INDEX IF NOT EXISTS custom_sounds_owner ON custom_sounds(owner);
        CREATE TABLE IF NOT EXISTS signal_preferences(owner TEXT PRIMARY KEY,spec TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS live_state(rule_id TEXT PRIMARY KEY,value REAL,target REAL,revision TEXT);
        CREATE INDEX IF NOT EXISTS events_owner ON events(owner,seq);
    ''')
    columns={row[1] for row in conn.execute('PRAGMA table_info(push_devices)')}
    for name in ('enabled','sound'):
        if name not in columns:conn.execute(f'ALTER TABLE push_devices ADD COLUMN {name} INTEGER NOT NULL DEFAULT 1')
    conn.commit()
    return conn


def epoch(symbol, interval):
    state=data_policy.read()['epochs']
    return f"{state.get(f'symbol:{symbol}',0)}:{state.get(f'interval:{interval}',0)}"


def validate(data,owner=None):
    known={r['symbol'] for key in ('approved','disapproved','staged','pending','top50') for r in data_admin.catalog().get(key,[])}
    if data.get('symbol') not in known|{'ALL'} or data.get('interval') not in set(data_policy.INTERVALS)|{'ALL'}:
        raise ValueError('Choose a registered coin and supported timeframe')
    if data.get('field') not in FIELDS or data.get('operator') not in OPERATORS:
        raise ValueError('Choose a supported field and condition')
    mode=data.get('mode','closed')
    if mode not in {'live','closed'}: raise ValueError('Choose live price or closed-candle evaluation')
    target_field=data.get('target_field') or None
    if target_field is not None and target_field not in FIELDS:
        raise ValueError('Unsupported comparison field')
    if mode=='live' and any(field and field not in LIVE_FIELDS for field in (data['field'],target_field)):
        raise ValueError('Live rules support candle high, low, close, EMA and RSI. Other features require closed candles.')
    value=data.get('value',0)
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise ValueError('Threshold must be a finite number')
    if not valid_sound(owner,data.get('sound')) or data.get('repeat') not in {'once','per_bar'}:
        raise ValueError('Unsupported sound or repeat mode')
    name=data.get('name','')
    if not isinstance(name,str) or not 1 <= len(name.strip()) <= 120:
        raise ValueError('Name must contain 1..120 characters')
    for key in ('enabled','notify'):
        if not isinstance(data.get(key),bool): raise ValueError(f'{key} must be true or false')
    return {key:data[key] for key in ('symbol','interval','field','operator','sound','repeat','enabled','notify')} | {'name':name.strip(),'target_field':target_field,'value':value,'mode':mode}


def list_rules(owner):
    conn=open_db()
    try:
        return [json.loads(r['spec']) | {'id':r['id'],'status':r['status']} for r in conn.execute("SELECT * FROM rules WHERE owner=? AND id NOT LIKE 'auto:%' AND id NOT LIKE 'scope:%' ORDER BY created DESC",(owner,))]
    finally: conn.close()


def scoped(spec):
    return spec['symbol']=='ALL' or spec['interval']=='ALL'


def scope_prefix(owner,key):
    return 'scope:'+uuid.uuid5(uuid.NAMESPACE_URL,owner+'|'+key).hex+':'


def clear_scopes(conn,owner,key):
    prefix=scope_prefix(owner,key)+'%'
    conn.execute('DELETE FROM live_state WHERE rule_id IN (SELECT id FROM rules WHERE owner=? AND id LIKE ?)',(owner,prefix))
    conn.execute('DELETE FROM rules WHERE owner=? AND id LIKE ?',(owner,prefix))


def save(owner,data):
    spec=validate(data,owner); key=data.get('id') or uuid.uuid4().hex
    if not isinstance(key,str) or key.startswith(('auto:','scope:')): raise ValueError('Invalid rule ID')
    with data_policy.snapshot_guard():
        last=0 if scoped(spec) else db.last_kline_time(spec['symbol'],spec['interval']) or 0
        version='' if scoped(spec) else epoch(spec['symbol'],spec['interval'])
    conn=open_db()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            old=conn.execute('SELECT owner FROM rules WHERE id=?',(key,)).fetchone()
            if old and old['owner']!=owner: raise ValueError('Unknown alert')
            if not old and conn.execute("SELECT COUNT(*) FROM rules WHERE owner=? AND id NOT LIKE 'auto:%' AND id NOT LIKE 'scope:%'",(owner,)).fetchone()[0]>=50:
                raise ValueError('Maximum 50 alert rules per account')
            conn.execute('DELETE FROM live_state WHERE rule_id=?',(key,))
            clear_scopes(conn,owner,key)
            conn.execute('INSERT OR REPLACE INTO rules VALUES (?,?,?,?,?,?,?,?)',(key,owner,json.dumps(spec),last,version,int(time.time()*1000),uuid.uuid4().hex,('Armed for live price' if spec['mode']=='live' else 'Armed for new closed candles') if spec['enabled'] else 'Paused'))
        if scoped(spec):sync_scoped_rules()
        return key
    finally: conn.close()


def delete(owner,key):
    if not isinstance(key,str) or key.startswith(('auto:','scope:')):raise ValueError('Invalid rule ID')
    conn=open_db()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            if conn.execute('SELECT 1 FROM rules WHERE owner=? AND id=?',(owner,key)).fetchone():
                clear_scopes(conn,owner,key)
                conn.execute('DELETE FROM live_state WHERE rule_id=?',(key,))
                conn.execute('DELETE FROM rules WHERE owner=? AND id=?',(owner,key))
    finally: conn.close()


def delivery_block_reason(conn,owner,event):
    """Revalidate queued alarms; history stays intact and cursors still advance."""
    rule=conn.execute('SELECT revision,created,spec FROM rules WHERE owner=? AND id=?',
                      (owner,event.get('rule_id'))).fetchone()
    if not rule:return 'Alert deleted'
    revision=event.get('rule_revision')
    if revision is not None and revision!=rule['revision']:return 'Alert edited'
    if revision is None and event.get('created',0)<rule['created']:return 'Alert edited'
    if str(event.get('rule_id','')).startswith('auto:') and not json.loads(rule['spec']).get('enabled'):
        return 'Signal subscription disabled'
    # Delayed calculations must not turn an old closed-candle signal into a
    # fresh alarm merely by stamping its queue insertion time as "now".
    stamp=event.get('created',0)
    if event.get('mode')!='live':
        signal=notification_payload.number((event.get('details') or {}).get('signal_ms'))
        if signal is not None:stamp=min(stamp,signal)
    if time.time()*1000-stamp>300000:return 'Signal older than five minutes'
    return None


def events(owner,after,*,history_before=None,history_limit=20,history_since=None,history_until=None,history_source='all'):
    conn=open_db()
    try:
        row=conn.execute('SELECT spec FROM signal_preferences WHERE owner=?',(owner,)).fetchone()
        prefs=dict(SIGNAL_DEFAULTS)|(json.loads(row[0]) if row else {})
        def packet(row):
            event=json.loads(row['packet'])|{'seq':row['seq'],'rule_id':row['rule_id'],'source':'signal' if row['rule_id'].startswith('auto:') else 'custom'}
            timeframe=prefs.get('timeframes',{}).get(event['interval'],{})
            coin=prefs.get('coins',{}).get(event['symbol'],{})
            desktop=prefs['notify'] and timeframe.get('desktop',True) and coin.get('desktop',True)
            side=event.get('field','').removeprefix('decision.')
            if side in ('buy','sell'):desktop=desktop and prefs[side+'_notify']
            mobile=prefs['mobile'] and timeframe.get('mobile',True) and coin.get('mobile',True)
            if side in ('buy','sell'):mobile=mobile and prefs[side+'_notify']
            event['mobile']=mobile
            event['app']=prefs['app'] and desktop
            event['notify']=event.get('notify',False) and desktop
            if after is not None:
                reason=delivery_block_reason(conn,owner,event)
                event['delivery_eligible']=reason is None
                if reason:
                    event.update(mobile=False,app=False,notify=False,sound='none',delivery_block_reason=reason)
            return event
        latest=conn.execute('SELECT COALESCE(MAX(seq),0) FROM events WHERE owner=?',(owner,)).fetchone()[0]
        if after is None:
            if history_source not in {'all','custom'}:raise ValueError('Invalid history source')
            if not 1<=history_limit<=100 or history_before is not None and (type(history_before) is not int or history_before<1):raise ValueError('Invalid history page')
            if any(value is not None and (type(value) is not int or not 0<=value<=9223372036854775807) for value in (history_since,history_until)) or history_since is not None and history_until is not None and history_since>history_until:raise ValueError('Invalid history time range')
            sql='SELECT seq,rule_id,packet FROM events WHERE owner=?';args=[owner]
            if history_source=='custom':sql+=" AND rule_id NOT LIKE 'auto:%'"
            for clause,value in (('seq<?',history_before),('created>=?',history_since),('created<=?',history_until)):
                if value is not None:sql+=' AND '+clause;args.append(value)
            sql+=' ORDER BY seq DESC LIMIT ?';args.append(history_limit+1)
            rows=conn.execute(sql,args).fetchall();history=rows[:history_limit]
            return {'events':[],'cursor':latest,'history':[packet(r) for r in reversed(history)],'has_more':len(rows)>history_limit,'next_before':history[-1]['seq'] if history else None}
        rows=conn.execute('SELECT seq,rule_id,packet FROM events WHERE owner=? AND seq>? ORDER BY seq LIMIT 100',(owner,after)).fetchall()
        return {'events':[packet(r) for r in rows],'cursor':rows[-1]['seq'] if rows else max(after,latest)}
    finally: conn.close()


def number(bar,field):
    if not bar: return None
    group,key=field.split('.',1)
    if group=='decision':
        decision=bar.get('adcn')
        if not decision:return None
        if decision.get('signal_type') is None:return 0
        if decision.get('trigger')!='DI_TURNING_POINT_V3':return None
        return int(decision.get('signal_type')==key.upper())
    packet=bar.get(group)
    value=packet.get(key) if packet else None
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) else None


def matches(operator,value,target,previous=None,previous_target=None):
    if value is None or target is None: return False
    if operator=='above': return value>target
    if operator=='at_or_above': return value>=target
    if operator=='below': return value<target
    if operator=='at_or_below': return value<=target
    if operator=='equals': return value==target
    if previous is None or previous_target is None: return False
    if operator=='crosses_above': return previous<=previous_target and value>target
    if operator=='crosses_below': return previous>=previous_target and value<target
    return False


def evaluate_live(rule,spec):
    symbol,iv=spec['symbol'],spec['interval']
    snapshot=live_candle.get_snapshot(symbol,iv) if data_policy.enabled(symbol,iv) else {'bar':None,'status':'inactive'}
    bar=snapshot.get('bar')
    with data_policy.locked():
        if not data_policy.enabled(symbol,iv): bar=None
        version=epoch(symbol,iv)
        conn=open_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                current=conn.execute('SELECT revision FROM rules WHERE id=?',(rule['id'],)).fetchone()
                if not current or current['revision']!=rule['revision']: return
                status='Waiting for live feed' if snapshot.get('status')!='inactive' else 'Suspended: coin or timeframe inactive'
                if snapshot.get('error'): status=f'Live feed unavailable: {snapshot["error"]}'
                if bar is None and snapshot.get('status')=='inactive': conn.execute('DELETE FROM live_state WHERE rule_id=?',(rule['id'],))
                if bar is not None:
                    value=number(bar,spec['field'])
                    target=number(bar,spec['target_field']) if spec['target_field'] else spec['value']
                    previous=conn.execute('SELECT * FROM live_state WHERE rule_id=?',(rule['id'],)).fetchone()
                    if previous and (previous['revision']!=rule['revision'] or version!=rule['epoch']): previous=None
                    fired=matches(spec['operator'],value,target,previous['value'] if previous else None,previous['target'] if previous else None)
                    conn.execute('INSERT OR REPLACE INTO live_state VALUES (?,?,?,?)',(rule['id'],value,target,rule['revision']))
                    status='Watching live price'
                    if fired:
                        message=condition_message(spec,value,target,live=True)
                        event={'rule_revision':rule['revision'],'details':notification_payload.details(bar),'name':spec['name'],'message':message,'symbol':symbol,'interval':iv,'field':spec['field'],'value':value,'target':target,'bar_time':bar['open_time'],'sound':spec['sound'],'notify':spec['notify'],'created':int(time.time()*1000),'mode':'live'}
                        inserted=conn.execute('INSERT OR IGNORE INTO events(owner,rule_id,epoch,bar_time,created,packet) VALUES(?,?,?,?,?,?)',(rule['owner'],rule['id'],version,bar['open_time'],event['created'],json.dumps(event))).rowcount
                        status='Triggered' if inserted else 'Already triggered on this candle'
                        if inserted and spec['repeat']=='once': spec['enabled']=False
                conn.execute('UPDATE rules SET spec=?,epoch=?,status=? WHERE id=?',(json.dumps(spec),version,status,rule['id']))
        finally: conn.close()


def evaluate_rule(rule,details_cache=None):
    spec=json.loads(rule['spec'])
    if not spec['enabled'] or scoped(spec): return
    if spec.get('mode')=='live':
        evaluate_live(rule,spec); return
    symbol,iv=spec['symbol'],spec['interval']
    cursor=rule['cursor']; created=rule['created']; updates=[]; status='Waiting for next closed candle'
    # Preparing a notification is a read. It must not hold the market writer
    # lock across wide candle reads and opportunity/context calculations.
    with data_policy.snapshot_guard():
        version=epoch(symbol,iv)
        active=data_policy.enabled(symbol,iv)
        if version!=rule['epoch']:
            cursor=0;created=int(time.time()*1000)
        if not active:
            status='Suspended: coin or timeframe inactive'
        else:
            if rule['status'].startswith('Suspended'):
                created=int(time.time()*1000)
            # Skip pre-creation history without scanning years of a new coin's backfill.
            start=max(cursor,created-2*INTERVAL_MS[iv])
            bars=db.read_state_after(symbol,iv,start,200)
            from Section_1_Global_Core.memory_storage.Storage import ema_reads
            needs_ema=any(field and field.removeprefix('features.') in ema_reads.FIELDS for field in (spec['field'],spec.get('target_field')))
            if needs_ema:
                ema_reads.overlay(symbol,iv,bars)
            previous=None
            if bars and spec['operator'].startswith('crosses_'):
                prior=db.read_state_page(symbol,iv,1,before=bars[0]['open_time'],resolve_emas=needs_ema)['bars']
                previous=prior[-1] if prior else None
            for bar in bars:
                if bar['client']['close_time']<created:
                    cursor=bar['open_time']; previous=bar; continue
                if bar['client']['close_time']>=int(time.time()*1000):break
                needed=[spec['field'],spec['target_field']]
                if any(field and field.startswith('decision.') for field in needed) and number(bar,next(field for field in needed if field and field.startswith('decision.'))) is None:
                    status='Waiting for current Decision Engine'; break
                if any(field and field.startswith('features.') for field in needed) and bar['features'] is None:
                    status='Waiting for stored features'; break
                if spec['operator'].startswith('crosses_') and previous and previous['features'] is None and any(field and field.startswith('features.') for field in needed):
                    status='Waiting for preceding stored features'; break
                value=number(bar,spec['field'])
                target=number(bar,spec['target_field']) if spec['target_field'] else spec['value']
                pvalue=number(previous,spec['field'])
                ptarget=number(previous,spec['target_field']) if spec['target_field'] else spec['value']
                fired=matches(spec['operator'],value,target,pvalue,ptarget)
                cursor=bar['open_time']; previous=bar
                status='Watching new closed candles' if value is not None and target is not None else 'Field has no numeric value on last candle'
                if fired:
                    message=condition_message(spec,value,target)
                    if spec['field'].startswith('decision.'):
                        message=f"{symbol} {iv} {spec['field'].split('.')[1].upper()} · {bar['client']['close']}"
                    side=spec['field'].split('.')[1].upper() if spec['field'].startswith('decision.') else None
                    cache=details_cache if details_cache is not None else {}
                    key=(symbol,iv,bar['open_time'],side,bar['client']['close'],version)
                    if key not in cache:
                        context=None
                        if side in ('BUY','SELL'):
                            page=db.read_state_page(symbol,iv,1,before=bar['open_time']+1)
                            exact=page['bars'][-1] if page['bars'] else None
                            if exact and exact['open_time']==bar['open_time']:context=exact.get('signal_context')
                        cache[key]=notification_payload.details(bar,side,context)
                    updates.append({'rule_revision':rule['revision'],'details':cache[key],'name':spec['name'],'message':message,'symbol':symbol,'interval':iv,'field':spec['field'],'value':value,'target':target,'bar_time':bar['open_time'],'sound':spec['sound'],'notify':spec['notify'],'created':int(time.time()*1000),'mode':'closed'})
                    status='Triggered'
                    if spec['repeat']=='once': spec['enabled']=False; break
    # Release the reader guard before acquiring the writer lock: deletion takes
    # these in the opposite phases. Revalidate the prepared snapshot at commit.
    with data_policy.locked():
        if epoch(symbol,iv)!=version or data_policy.enabled(symbol,iv)!=active:return
        conn=open_db()
        try:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                current=conn.execute('SELECT revision FROM rules WHERE id=?',(rule['id'],)).fetchone()
                if not current or current['revision']!=rule['revision']: return
                for event in updates:
                    conn.execute('INSERT OR IGNORE INTO events(owner,rule_id,epoch,bar_time,created,packet) VALUES(?,?,?,?,?,?)',(rule['owner'],rule['id'],version,event['bar_time'],event['created'],json.dumps(event)))
                conn.execute('UPDATE rules SET spec=?,cursor=?,epoch=?,created=?,status=? WHERE id=?',(json.dumps(spec),cursor,version,created,status,rule['id']))
        finally: conn.close()


def evaluate_once():
    sync_signal_rules()
    sync_scoped_rules()
    conn=open_db()
    try: rules=conn.execute('SELECT * FROM rules').fetchall()
    finally: conn.close()
    details_cache={}
    for rule in rules:
        try: evaluate_rule(rule,details_cache)
        except Exception as error:
            print(f'[alerts] evaluation failed for rule {rule["id"]}: {type(error).__name__}',flush=True)
            conn=open_db()
            try:
                with conn:
                    conn.execute('UPDATE rules SET status=? WHERE id=? AND revision=?',
                                 (f'Evaluation error: {type(error).__name__}',rule['id'],rule['revision']))
            finally: conn.close()


def start():
    stop=threading.Event()
    def work():
        while not stop.is_set():
            try: evaluate_once()
            except Exception as error: print(f'[alerts] worker: {type(error).__name__}',flush=True)
            stop.wait(1)
    thread=threading.Thread(target=work,name='stored-alerts',daemon=True);thread.start()
    return stop


def sync_scoped_rules():
    """Keep one private evaluation cursor per pair; ALL remains one editable rule.

    New active pairs start at their current stored candle. Existing children keep
    their watermarks and once-only state across restarts and policy changes.
    Saving/deleting the parent invalidates its children in the same transaction.
    """
    conn=open_db()
    try:
        parents=conn.execute("SELECT * FROM rules WHERE id NOT LIKE 'auto:%' AND id NOT LIKE 'scope:%'").fetchall()
        parents=[row for row in parents if scoped(json.loads(row['spec'])) and json.loads(row['spec'])['enabled']]
        if not parents:return
        with data_policy.snapshot_guard():
            symbols=set(data_policy.active_symbols());intervals=set(data_policy.active_intervals())
        for parent in parents:
            spec=json.loads(parent['spec']);prefix=scope_prefix(parent['owner'],parent['id'])
            existing={row['id']:row for row in conn.execute('SELECT * FROM rules WHERE owner=? AND id LIKE ?',(parent['owner'],prefix+'%'))}
            pairs={(symbol,iv) for symbol in (symbols if spec['symbol']=='ALL' else {spec['symbol']} & symbols)
                   for iv in (intervals if spec['interval']=='ALL' else {spec['interval']} & intervals)}
            pending=[];watching=0
            with data_policy.snapshot_guard():
                for symbol,iv in sorted(pairs):
                    key=prefix+uuid.uuid5(uuid.NAMESPACE_URL,symbol+'|'+iv).hex
                    if key in existing:
                        watching+=bool(json.loads(existing[key]['spec'])['enabled']);continue
                    child=dict(spec,symbol=symbol,interval=iv)
                    pending.append((key,parent['owner'],json.dumps(child),db.last_kline_time(symbol,iv) or 0,epoch(symbol,iv),int(time.time()*1000),uuid.uuid4().hex,'Armed for new candles'))
                    watching+=1
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                current=conn.execute('SELECT revision FROM rules WHERE id=?',(parent['id'],)).fetchone()
                if not current or current['revision']!=parent['revision']:continue
                conn.executemany('INSERT OR IGNORE INTO rules VALUES (?,?,?,?,?,?,?,?)',pending)
                conn.execute('UPDATE rules SET status=? WHERE id=?',(f'{watching} of {len(pairs)} active coin/timeframe pairs watching',parent['id']))
    finally:conn.close()


SIGNAL_DEFAULTS={'enabled':True,'buy':'chime','sell':'bell','notify':True,'app':True,'buy_notify':True,'sell_notify':True,'timeframes':{},'coins':{},'mobile':False}


def signal_preferences(owner, changes=None):
    conn=open_db()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute('SELECT spec FROM signal_preferences WHERE owner=?',(owner,)).fetchone()
            spec=dict(SIGNAL_DEFAULTS) | (json.loads(row[0]) if row else {})
            if changes is not None:
                if any(key not in SIGNAL_DEFAULTS for key in changes):raise ValueError('Unknown signal preference')
                updates=dict(changes)
                for scope in ('timeframes','coins'):
                    if scope not in updates:continue
                    patch=updates[scope]
                    if not isinstance(patch,dict):raise ValueError('Invalid notification scope')
                    known=set(data_policy.INTERVALS) if scope=='timeframes' else {r['symbol'] for group in ('approved','disapproved','staged','pending','top50') for r in data_admin.catalog().get(group,[])}
                    if set(patch)-known:raise ValueError('Choose a registered coin or supported timeframe')
                    merged=dict(spec.get(scope,{}))
                    for key,flags in patch.items():
                        if not isinstance(flags,dict) or set(flags)-{'desktop','mobile'} or any(type(value) is not bool for value in flags.values()):raise ValueError('Invalid notification delivery switch')
                        if flags.get('mobile'):
                            from . import mobile_push
                            if not mobile_available():raise ValueError('Mobile notifications require HTTPS and push setup first')
                        merged[key]={**merged.get(key,{}),**flags}
                    updates[scope]=merged
                if updates.get('mobile'):
                    from . import mobile_push
                    if not mobile_available():raise ValueError('Mobile notifications require HTTPS and push setup first')
                spec.update(updates)
                if any(type(spec[k]) is not bool for k in ('enabled','notify','app','mobile','buy_notify','sell_notify')) or any(not valid_sound(owner,spec[k],conn) for k in ('buy','sell')):raise ValueError('Invalid signal preferences')
            conn.execute('INSERT OR REPLACE INTO signal_preferences VALUES (?,?)',(owner,json.dumps(spec)))
        return spec
    finally:conn.close()


def sync_signal_rules():
    """Account subscriptions follow active pairs, independently of chart selection.

    Each generated rule retains its original watermark across restarts. New pairs
    start now; no historical signals are announced. Explicit settings edits retain
    cursors and revise workers atomically. No changes to decisions or features.
    """
    conn=open_db()
    try:
        subscriptions=conn.execute('SELECT * FROM signal_preferences').fetchall()
        if not subscriptions:return
        active={(s,iv) for s in data_policy.active_symbols() for iv in data_policy.active_intervals()}
        occupied={r['id'] for r in conn.execute("SELECT id FROM rules WHERE id LIKE 'auto:%'")}
        for account in subscriptions:
            owner=account['owner'];prefs=dict(SIGNAL_DEFAULTS)|json.loads(account['spec'])
            # Account renaming can leave an old deterministic ID under another
            # owner. Match subscriptions by their actual owner/pair/side, not ID.
            existing={}
            for row in conn.execute("SELECT * FROM rules WHERE owner=? AND id LIKE 'auto:%'",(owner,)):
                if row['status']=='Superseded signal subscription':continue
                saved=json.loads(row['spec'])
                existing.setdefault((saved['symbol'],saved['interval'],saved['field']),[]).append(row)
            for symbol,iv in active|{key[:2] for key in existing}:
                for side in ('buy','sell'):
                    preferred='auto:'+uuid.uuid5(uuid.NAMESPACE_URL,owner+'|'+symbol+'|'+iv+'|'+side).hex
                    group=existing.get((symbol,iv,'decision.'+side),[])
                    # Keep the furthest watermark when legacy duplicates exist.
                    old=max(group,key=lambda row:(row['cursor'],row['created'],row['id']==preferred,row['id'])) if group else None
                    key=old['id'] if old else preferred if preferred not in occupied else 'auto:'+uuid.uuid4().hex
                    enabled=prefs['enabled'] and (symbol,iv) in active
                    spec=dict(name=side.upper(),symbol=symbol,interval=iv,field='decision.'+side,operator='equals',value=1,target_field=None,repeat='per_bar',sound=prefs[side],notify=prefs['notify'] and prefs[side+'_notify'],enabled=enabled,mode='closed')
                    duplicates=[row for row in group if row['id']!=key]
                    if old and json.loads(old['spec'])==spec and not duplicates:continue
                    now=int(time.time()*1000)
                    with conn:
                        for duplicate in duplicates:
                            paused=dict(json.loads(duplicate['spec']),enabled=False)
                            conn.execute('UPDATE rules SET spec=?,revision=?,status=? WHERE id=? AND owner=? AND revision=?',
                                         (json.dumps(paused),uuid.uuid4().hex,'Superseded signal subscription',duplicate['id'],owner,duplicate['revision']))
                        if old:
                            if enabled and not json.loads(old['spec'])['enabled']:
                                conn.execute('UPDATE rules SET created=?,cursor=? WHERE id=?',(now,db.last_kline_time(symbol,iv) or 0,key))
                            if json.loads(old['spec'])!=spec:
                                conn.execute('UPDATE rules SET spec=?,revision=? WHERE id=? AND owner=?',(json.dumps(spec),uuid.uuid4().hex,key,owner))
                        elif enabled:
                            last=db.last_kline_time(symbol,iv) or 0
                            conn.execute('INSERT OR IGNORE INTO rules VALUES (?,?,?,?,?,?,?,?)',(key,owner,json.dumps(spec),last,epoch(symbol,iv),now,uuid.uuid4().hex,'Armed for new decisions'))
                            occupied.add(key)
    finally:conn.close()


MAX_SOUND_BYTES=2*1024*1024


def valid_sound(owner,key,conn=None):
    if isinstance(key,str) and key in SOUNDS:return True
    if not owner or not isinstance(key,str) or not key.startswith('custom:'):return False
    own=conn is None
    conn=open_db() if own else conn
    try:return conn.execute('SELECT 1 FROM custom_sounds WHERE id=? AND owner=?',(key,owner)).fetchone() is not None
    finally:
        if own:conn.close()


def sounds(owner,key=None):
    conn=open_db()
    try:
        if key:
            row=conn.execute('SELECT * FROM custom_sounds WHERE id=? AND owner=?',(key,owner)).fetchone()
            if not row:raise ValueError('Unknown custom sound')
            return dict(id=row['id'],name=row['name'],mime=row['mime'],data=base64.b64encode(row['data']).decode())
        return {'sounds':[dict(id=r['id'],name=r['name'],mime=r['mime'],bytes=r['bytes']) for r in conn.execute('SELECT id,name,mime,length(data) AS bytes FROM custom_sounds WHERE owner=? ORDER BY name,id',(owner,))]}
    finally:conn.close()


def upload_sound(owner,packet):
    name=packet.get('name');encoded=packet.get('data')
    if not isinstance(name,str) or not 1<=len(name.strip())<=120:raise ValueError('Sound name must contain 1..120 characters')
    if not isinstance(encoded,str) or len(encoded)>4*((MAX_SOUND_BYTES+2)//3):raise ValueError('Audio file must be at most 2 MB')
    try:raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):raise ValueError('Invalid audio upload') from None
    if not raw or len(raw)>MAX_SOUND_BYTES:raise ValueError('Audio file must be at most 2 MB')
    mime=('audio/wav' if raw.startswith(b'RIFF') and raw[8:12]==b'WAVE' else
          'audio/ogg' if raw.startswith(b'OggS') else 'audio/flac' if raw.startswith(b'fLaC') else
          'audio/mp4' if raw[4:8]==b'ftyp' else 'audio/mpeg' if raw.startswith(b'ID3') or len(raw)>1 and raw[0]==255 and raw[1]&224==224 else None)
    if mime is None:raise ValueError('Use a WAV, MP3, OGG, FLAC or M4A audio file')
    key='custom:'+uuid.uuid4().hex;conn=open_db()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            count,total=conn.execute('SELECT COUNT(*),COALESCE(SUM(length(data)),0) FROM custom_sounds WHERE owner=?',(owner,)).fetchone()
            if count>=10 or total+len(raw)>10*1024*1024:raise ValueError('Custom sound library limit: 10 files / 10 MB')
            conn.execute('INSERT INTO custom_sounds VALUES (?,?,?,?,?)',(key,owner,name.strip(),mime,raw))
        return {'id':key,'name':name.strip(),'mime':mime}
    finally:conn.close()


def delete_sound(owner,key):
    conn=open_db()
    try:
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            if not conn.execute('DELETE FROM custom_sounds WHERE id=? AND owner=?',(key,owner)).rowcount:raise ValueError('Unknown custom sound')
            row=conn.execute('SELECT spec FROM signal_preferences WHERE owner=?',(owner,)).fetchone()
            if row:
                spec=json.loads(row[0])
                for side in ('buy','sell'):
                    if spec.get(side)==key:spec[side]='none'
                conn.execute('UPDATE signal_preferences SET spec=? WHERE owner=?',(json.dumps(spec),owner))
            for row in conn.execute('SELECT id,spec FROM rules WHERE owner=?',(owner,)).fetchall():
                spec=json.loads(row['spec'])
                if spec.get('sound')==key:
                    spec['sound']='none'
                    conn.execute('UPDATE rules SET spec=?,revision=? WHERE id=?',(json.dumps(spec),uuid.uuid4().hex,row['id']))
        return {'ok':True}
    finally:conn.close()



def mobile_available():
    from . import mobile_push,android_push
    return mobile_push.status()['ready'] or android_push.status()['ready']
