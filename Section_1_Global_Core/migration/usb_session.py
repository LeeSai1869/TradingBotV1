"""Resumable USB staging sessions. No activation, service stopping or source cleanup."""
from contextlib import closing
import copy
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
import time
import uuid
from . import usb

RESERVE=8_000_000_000
PACKET_PLAIN=32*1024**2
TARGETS={'storage/klines.db','storage/features.db','storage/ADCN.db','storage/metadata.db','storage/liquidity/liquidity.db','storage/sentiment_sources.db','accounts/alerts.sqlite3','accounts/drawings.sqlite3','accounts/chart_preferences.sqlite3','accounts/paper-bot.sqlite3'}

def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile(mode='wb',dir=path.parent,delete=False) as stream:
        temp=Path(stream.name);os.chmod(temp,0o600);stream.write(usb.canonical(value));stream.flush();os.fsync(stream.fileno())
    temp.replace(path)

def load(path):return usb.decoded(json.loads(Path(path).read_text()))
def key(state):return bytes.fromhex(state['key'])
def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def safe_file(folder,name):
    if name!=Path(name).name or not name.endswith('.tiu'):raise ValueError('Invalid packet filename')
    result=(folder/name).resolve()
    if not result.is_relative_to(folder.resolve()):raise ValueError('Packet escaped its USB batch folder')
    return result

def validate_sender(state):
    for item in state['databases']:
        with closing(usb.readonly(item['source'])) as conn:usb.check_capture(conn,state['session'],item['signature'])

def start(databases,session_file,password,journal_limit=10000000,minimum_free_bytes=None,source_info=None):
    """Explicitly register capture, leaving all existing business rows intact."""
    path=Path(session_file);minimum_free_bytes=RESERVE if minimum_free_bytes is None else minimum_free_bytes
    if path.exists():raise ValueError('Session already exists; resume it rather than starting another')
    if not databases:raise ValueError('No source databases selected')
    salt=secrets.token_bytes(16);master=usb.password_key(password,salt);items=[]
    for source,target in databases:
        source=Path(source).resolve()
        if target not in TARGETS or not source.is_file():raise ValueError('Unknown or missing source database')
        if shutil.disk_usage(source.parent).free<minimum_free_bytes:raise ValueError('Source needs at least 8 GB free; nothing was captured')
        with closing(usb.readonly(source)) as conn:usb.inventory(conn)
        items.append({'source':str(source),'target':target})
    if len({item['target'] for item in items})!=len(items):raise ValueError('Duplicate destination database')
    state={'format':1,'session':uuid.uuid4().hex,'salt':salt.hex(),'key':master.hex(),'databases':items,'next_packet':1,'next_batch':1,'catalog':False,'pending':None,'status':'initializing','source_info':source_info or {}}
    save(path,state)
    return finish_initialization(path,journal_limit)

def finish_initialization(session_file,journal_limit=10000000):
    state=load(session_file)
    if state['status']!='initializing':return state
    for item in state['databases']:
        if 'tables' in item:continue
        item['tables']=usb.capture(item['source'],state['session'],journal_limit)
        with closing(usb.readonly(item['source'])) as conn:item['signature']=usb.schema_hash(conn);item['schema']=usb.schema(conn)
        save(session_file,state)
    state['status']='staging';save(session_file,state);return state

def manifest(state):
    pending=state['pending']
    value={'format':1,'session':state['session'],'salt':state['salt'],'batch':pending['batch'],'packets':pending['packets'],'baseline_complete':all(table['done'] for db in state['databases'] for table in db['tables']),'activation_allowed':False}
    return {'manifest':value,'mac':usb.sign(key(state),value)}

def packet_records(state,db_index,mode,limit,update):
    db=state['databases'][db_index];total=0
    yield {'type':'header','session':state['session'],'database':db_index,'mode':mode}
    if mode=='delta':
        after=state['pending']['delta_after'].get(str(db_index),0)
        ceiling=state['pending']['delta_ceilings'][str(db_index)]
        while total<limit:
            records=[row for row in usb.read_changes(db['source'],db['tables'],after,4) if row['seq']<=ceiling]
            if not records:update.update(done=True,ack=ceiling);break
            for record in records:
                line={'type':'row',**record};size=len(usb.canonical(line))
                if total and total+size>limit:return
                yield line;total+=size;after=record['seq'];update['ack']=after
        return
    table=db['tables'][update['table_index']]
    # Prepared reads can be reused, but each SELECT is exhausted before yielding
    # to the slow USB writer. No long-lived read transaction is held.
    with closing(usb.readonly(db['source'])) as reader:
        while not table['done'] and total<limit:
            rows=usb.read_base(db['source'],table,4,connection=reader)
            if not rows:table['done']=True;break
            for row in rows:
                record={'type':'row','table':table['name'],**row};size=len(usb.canonical(record))
                if total and total+size>limit:return
                yield record;total+=size;table['cursor']=row['key']


def export_batch(session_file,usb_root,max_bytes=50_000_000_000,packet_plain=PACKET_PLAIN,progress=None,time_budget=3600,reserve_bytes=None):
    state=finish_initialization(session_file);validate_sender(state);root=Path(usb_root).resolve()
    if not root.is_dir():raise ValueError('Select the mounted USB drive')
    if state['pending'] and state['pending'].get('sealed'):raise ValueError('Import the previous batch and acknowledge its receipt before creating another')
    reserve=RESERVE if reserve_bytes is None else reserve_bytes
    budget=min(max_bytes,shutil.disk_usage(root).free-reserve)
    if budget<packet_plain*2:raise ValueError('USB has insufficient free space; original files were not changed')
    if state['pending'] is None:
        ceilings={}
        for i,item in enumerate(state['databases']):
            with closing(usb.readonly(item['source'])) as conn:ceilings[str(i)]=conn.execute(f'SELECT MAX(seq) FROM {usb.PREFIX}changes').fetchone()[0] or 0
        state['pending']={'batch':state['next_batch'],'packets':[],'sealed':False,'delta_done':[],'delta_after':dict(state.get('sent_through',{})),'delta_ceilings':ceilings};save(session_file,state)
    batch=root/'TradingIndicator-Transfer'/state['session']/f'batch-{state["pending"]["batch"]:05d}';batch.mkdir(parents=True,exist_ok=True)
    for item in state['pending']['packets']:
        if digest(safe_file(batch,item['file']))!=item['sha256']:raise ValueError('An unfinished batch is missing or damaged; do not advance its source cursor')
    used=0;deadline=time.monotonic()+time_budget
    while used+packet_plain*2<=budget and time.monotonic()<deadline:
        working=copy.deepcopy(state);update={};db_index=None;mode=None
        if not state['catalog']:
            catalog=[{k:v for k,v in item.items() if k!='source'} for item in state['databases']]
            records=iter([{'type':'catalog','session':state['session'],'databases':catalog,'source_info':state['source_info']}]);mode='catalog'
        else:
            pending=working['pending']
            for i,db in enumerate(working['databases']):
                if i in pending['delta_done']:continue
                with closing(usb.readonly(db['source'])) as conn:count=conn.execute(f'SELECT 1 FROM {usb.PREFIX}changes LIMIT 1').fetchone()
                if count and pending['delta_after'].get(str(i),0)<pending['delta_ceilings'][str(i)]:db_index=i;mode='delta';break
                pending['delta_done'].append(i)
            if db_index is None:
                for i,db in enumerate(working['databases']):
                    table_index=next((n for n,t in enumerate(db['tables']) if not t['done']),None)
                    if table_index is not None:db_index=i;mode='base';update['table_index']=table_index;break
            if db_index is None:
                state=working;save(session_file,state);break
            records=packet_records(working,db_index,mode,packet_plain,update)
        number=state['next_packet'];filename=f'{number:012d}-{secrets.token_hex(4)}.tiu';partial=batch/(filename+'.part')
        try:descriptor=usb.write_packet(partial,key(state),records)
        except BaseException:
            # Leave only the new incomplete transport file; never delete source data.
            raise
        partial.rename(batch/filename);descriptor.update(file=filename,number=number,database=db_index,ack=update.get('ack',0))
        if mode=='catalog':working['catalog']=True
        if mode=='delta':
            working['pending']['delta_after'][str(db_index)]=update.get('ack',0)
            if update.get('done'):working['pending']['delta_done'].append(db_index)
        working['pending']['packets'].append(descriptor);working['next_packet']+=1
        state=working;save(session_file,state);used+=descriptor['bytes']
        if progress:progress({'packet':number,'bytes':used,'database':db_index,'mode':mode})
        # Seal early if capture pressure rises; never clear unacknowledged keys.
        pressure=False
        for item in state['databases']:
            if shutil.disk_usage(Path(item['source']).parent).free<RESERVE:raise ValueError('Source free space is low; originals and partial progress are retained')
            with closing(usb.readonly(item['source'])) as conn:
                usb.check_capture(conn,state['session'],item['signature'])
                n,maximum=conn.execute(f'SELECT nkeys,maxkeys FROM {usb.PREFIX}state').fetchone();pressure=pressure or n>=maximum//4
        if pressure:break
    state['pending']['sealed']=True;save(session_file,state);save(batch/'manifest.json',manifest(state))
    return {'batch':str(batch),'packets':len(state['pending']['packets']),'bytes':sum(p['bytes'] for p in state['pending']['packets']),'baseline_complete':all(t['done'] for d in state['databases'] for t in d['tables']),'activation_allowed':False}

def archive_packet(source,destination,sha):
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        if digest(destination)!=sha:raise ValueError('Existing archive differs; no files were overwritten')
        return
    partial=destination.with_name(destination.name+'.partial-'+secrets.token_hex(4))
    with source.open('rb') as src,partial.open('xb') as out:
        shutil.copyfileobj(src,out,1024*1024);out.flush();os.fsync(out.fileno())
    if digest(partial)!=sha:raise ValueError('Archive checksum failed; USB copy is retained')
    partial.rename(destination)

def create_schema(conn,catalog):
    for kind in ('table','index','view'):
        for entry_kind,name,table,sql in catalog['schema']:
            if entry_kind==kind:
                existing=conn.execute('SELECT sql FROM sqlite_master WHERE type=? AND name=?',(kind,name)).fetchone()
                if existing and existing[0]!=sql:raise ValueError('Existing staging schema differs')
                if not existing:conn.execute(sql)

def import_batch(profile,batch,password,progress=None):
    profile=Path(profile).resolve();batch=Path(batch).resolve()
    if not (profile/'migration-pending.json').is_file():raise ValueError('Destination must be in migration holding mode')
    envelope=load(batch/'manifest.json');value=envelope['manifest'];session=value.get('session','')
    if len(session)!=32 or any(c not in '0123456789abcdef' for c in session):raise ValueError('Invalid migration session')
    salt=bytes.fromhex(value['salt'])
    if len(salt)!=16:raise ValueError('Invalid transfer salt')
    master=usb.password_key(password,salt);usb.verify(master,value,envelope['mac'])
    if value.get('activation_allowed') is not False:raise ValueError('Only inactive staging batches are supported')
    home=profile/'migrations'/session;home.mkdir(parents=True,exist_ok=True,mode=0o700);os.chmod(home,0o700)
    stage=home/'stage';archive=home/'archive'/f'batch-{value["batch"]:05d}'
    stage.mkdir(parents=True,exist_ok=True,mode=0o700);ledger=home/'receiver.sqlite3'
    with closing(sqlite3.connect(ledger)) as conn:conn.execute('CREATE TABLE IF NOT EXISTS received(number INTEGER PRIMARY KEY,sha TEXT NOT NULL)');conn.commit()
    catalog_file=home/'catalog.json'
    for packet in value['packets']:
        source=safe_file(batch,packet['file']);saved=archive/source.name
        archive_packet(source,saved,packet['sha256'])
        with closing(sqlite3.connect(ledger)) as conn:
            prior=conn.execute('SELECT sha FROM received WHERE number=?',(packet['number'],)).fetchone()
            last=conn.execute('SELECT MAX(number) FROM received').fetchone()[0] or 0
        if prior:
            if prior[0]!=packet['sha256']:raise ValueError('Packet replay has a different checksum')
            continue
        if packet['number']!=last+1:raise ValueError('Import batches in order; an earlier packet is missing')
        records=iter(usb.read_packet(saved,master,packet['sha256'],home));header=next(records)
        if header.get('session')!=session:raise ValueError('Packet belongs to another session')
        if header.get('type')=='catalog':
            if next(records,None) is not None:raise ValueError('Unexpected records after catalog')
            if catalog_file.exists() and load(catalog_file)!=header['databases']:raise ValueError('Unexpected different database catalog')
            for db in header['databases']:
                if db['target'] not in TARGETS:raise ValueError('Unknown destination database')
                path=stage/db['target'];path.parent.mkdir(parents=True,exist_ok=True)
                with closing(sqlite3.connect(path)) as conn:create_schema(conn,db);conn.commit()
            save(catalog_file,header['databases']);save(home/'source-info.json',header.get('source_info',{}))
            with closing(sqlite3.connect(ledger)) as conn:conn.execute('INSERT INTO received VALUES (?,?)',(packet['number'],packet['sha256']));conn.commit()
        else:
            catalogs=load(catalog_file);index=header['database']
            if not isinstance(index,int) or not 0<=index<len(catalogs):raise ValueError('Invalid database index')
            db=catalogs[index];path=stage/db['target'];metas={t['name']:t for t in db['tables']}
            with closing(sqlite3.connect(path)) as conn:
                conn.execute('PRAGMA foreign_keys=OFF');conn.execute('ATTACH DATABASE ? AS receipt',(str(ledger),));conn.execute('BEGIN IMMEDIATE')
                try:
                    for record in records:
                        if record.get('type')!='row' or record['table'] not in metas:raise ValueError('Unknown packet record')
                        usb.apply_rows(conn,metas[record['table']],[record])
                    conn.execute('INSERT INTO receipt.received VALUES (?,?)',(packet['number'],packet['sha256']));conn.commit()
                except BaseException:conn.rollback();raise
        if progress:progress({'packet':packet['number'],'batch':value['batch']})
    receipt={'session':session,'batch':value['batch'],'packets':value['packets'],'archived_and_imported':True,'activation_allowed':False}
    save(archive/'manifest.json',envelope);save(archive/'receipt.json',{'receipt':receipt,'mac':usb.sign(master,receipt)})
    save(batch/'receipt.json',{'receipt':receipt,'mac':usb.sign(master,receipt)})
    return {'status':'STAGED_ONLY','batch':value['batch'],'archive':str(archive),'baseline_complete':value['baseline_complete'],'activation_allowed':False}

def queue_batch(session_file):
    """Keep a sealed batch unacknowledged while preparing the other USB."""
    state=load(session_file);pending=state['pending']
    if not pending or not pending.get('sealed'):raise ValueError('Finish the current batch before queueing another')
    if pending.get('clearing'):raise ValueError('Finish acknowledged USB cleanup before queueing another')
    outstanding=state.setdefault('outstanding',[])
    if outstanding:raise ValueError('Two batches are already outstanding; import and acknowledge the oldest first')
    validate_sender(state)
    outstanding.append(pending)
    through=state.setdefault('sent_through',{})
    for packet in pending['packets']:
        if packet['database'] is not None:
            name=str(packet['database']);through[name]=max(through.get(name,0),packet.get('ack',0))
    state['next_batch']=max(state['next_batch'],pending['batch']+1)
    state['pending']=None;save(session_file,state)
    return {'status':'PREVIOUS_BATCH_RETAINED','batch':pending['batch']}


def acknowledge_batch(session_file,usb_root,clear_transport=False):
    state=load(session_file);outstanding=state.get('outstanding',[]);pending=outstanding[0] if outstanding else state['pending']
    if not pending or not pending.get('sealed'):raise ValueError('No completed outgoing batch is waiting for a receipt')
    batch=Path(usb_root).resolve()/'TradingIndicator-Transfer'/state['session']/f'batch-{pending["batch"]:05d}'
    envelope=load(batch/'receipt.json');receipt=envelope['receipt'];usb.verify(key(state),receipt,envelope['mac'])
    if receipt.get('session')!=state['session'] or receipt.get('batch')!=pending['batch'] or receipt.get('packets')!=pending['packets'] or receipt.get('archived_and_imported') is not True:raise ValueError('Receipt does not acknowledge the exact outgoing batch')
    validate_sender(state)
    if not clear_transport:raise ValueError('Archive is verified. Explicitly confirm reusing only the USB transport copies; source and destination archives will be retained')
    for packet in pending['packets']:
        file=safe_file(batch,packet['file'])
        if not file.exists() and pending.get('clearing'):continue
        if digest(file)!=packet['sha256']:raise ValueError('USB copy changed after import; no transport files cleared')
    pending['clearing']=True;save(session_file,state)
    for i,item in enumerate(state['databases']):
        through=max((p['ack'] for p in pending['packets'] if p['database']==i),default=0)
        if through:usb.acknowledge(item['source'],state['session'],item['signature'],through)
    # Only authenticated transport copies are cleared. Originals and receiver
    # archives remain; the saved cleanup phase makes interruption resumable.
    for packet in pending['packets']:
        file=safe_file(batch,packet['file'])
        if file.exists():file.unlink()
    if outstanding:
        outstanding.pop(0)
    else:
        state['next_batch']=max(state['next_batch'],pending['batch']+1);state['pending']=None
    save(session_file,state)
    return {'status':'READY_FOR_NEXT_BATCH','source_data_retained':True,'receiver_archive_retained':True}
