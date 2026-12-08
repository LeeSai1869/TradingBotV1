"""Direct encrypted file-byte transport. No SQLite row serialization or replay."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
import time
from . import usb,usb_session as session

MAGIC=b'TIRAW001'
CHUNK=256*1024**2
BLOCK=1024**2
MIN_SOURCE_FREE=20_000_000_000


def target_path(root,name):
    if not isinstance(name,str) or name.startswith('/') or '\\' in name or any(p in ('','..','.') for p in name.split('/')):raise ValueError('Invalid transfer target')
    if name.split('/')[0] not in ('storage','config','state','accounts'):raise ValueError('Unknown transfer target')
    path=(Path(root)/name).resolve()
    if not path.is_relative_to(Path(root).resolve()):raise ValueError('Transfer target escaped staging')
    return path


def check_source(state):
    if state['phase']!='ready':raise ValueError('Snapshot is not ready; do not export live source files')
    if shutil.disk_usage(state['snapshot']).free<MIN_SOURCE_FREE:raise ValueError('Snapshot growth has left less than 20 GB free. Pause transfer and review source disk usage')
    for item in state['files']:
        stat=Path(item['path']).stat()
        if stat.st_size!=item['size'] or stat.st_mtime_ns!=item['mtime_ns']:raise ValueError('Frozen snapshot changed; no live-file fallback is allowed')


def write_chunk(path,key,source,offset,length):
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    nonce=secrets.token_bytes(12);header=MAGIC+nonce
    cipher=Cipher(algorithms.AES(key),modes.GCM(nonce)).encryptor();cipher.authenticate_additional_data(header)
    plain=hashlib.sha256();encrypted=hashlib.sha256()
    with Path(source).open('rb',buffering=BLOCK) as src,Path(path).open('xb',buffering=BLOCK) as dst:
        def emit(data):dst.write(data);encrypted.update(data)
        emit(header);src.seek(offset);remaining=length
        while remaining:
            data=src.read(min(BLOCK,remaining))
            if not data:raise ValueError('Snapshot ended unexpectedly')
            plain.update(data);emit(cipher.update(data));remaining-=len(data)
        emit(cipher.finalize());emit(cipher.tag);dst.flush();os.fsync(dst.fileno())
    return {'sha256':encrypted.hexdigest(),'plain_sha256':plain.hexdigest(),'bytes':length+len(header)+16,'length':length}


def export(state_file,drive,max_bytes=28_000_000_000,progress=None,chunk_size=CHUNK):
    state=session.load(state_file);check_source(state);drive=Path(drive).resolve()
    if state.get('pending') and state['pending'].get('sealed'):raise ValueError('Queue the sealed batch on another USB or acknowledge its import before reuse')
    available=min(max_bytes,shutil.disk_usage(drive).free-2_000_000_000)
    if available<chunk_size+128:raise ValueError('Insufficient USB space; existing files are retained')
    if state['pending'] is None:state['pending']={'batch':state['batch'],'packets':[],'sealed':False};session.save(state_file,state)
    pending=state['pending'];folder=drive/'TradingIndicator-RawTransfer'/state['session']/f'batch-{pending["batch"]:05d}';folder.mkdir(parents=True,exist_ok=True)
    for packet in pending['packets']:
        if session.digest(session.safe_file(folder,packet['file']))!=packet['sha256']:raise ValueError('Partial batch is missing or damaged; use its original USB')
    existing=sum(p['bytes'] for p in pending['packets']);available=min(available,max_bytes-existing)
    used=0;started=time.monotonic()
    while used+64<available:
        check_source(state)
        index=next((i for i,f in enumerate(state['files']) if not state.get('done',{}).get(str(i))),None)
        if index is None:break
        item=state['files'][index];offset=state['offsets'].get(str(index),0)
        length=min(chunk_size,item['size']-offset,available-used-64)
        if length<0:raise ValueError('Invalid snapshot cursor')
        number=state['next_chunk'];name=f'{number:012d}-{secrets.token_hex(4)}.tiu';partial=folder/(name+'.part')
        packet=write_chunk(partial,bytes.fromhex(state['key']),item['path'],offset,length)
        partial.rename(folder/name);packet.update(file=name,number=number,index=index,offset=offset)
        pending['packets'].append(packet);state.setdefault('sent',[]).append(packet);state['offsets'][str(index)]=offset+length;state['next_chunk']+=1
        if offset+length==item['size']:state.setdefault('done',{})[str(index)]=True
        session.save(state_file,state);used+=packet['bytes']
        if progress:progress({'batch':pending['batch'],'chunk':number,'batch_bytes':existing+used,'total_bytes':sum(state['offsets'].values()),'mbps':used/max(.001,time.monotonic()-started)/1e6})
    pending['sealed']=True;session.save(state_file,state)
    files=[{k:v for k,v in item.items() if k in ('target','size','database')} for item in state['files']]
    value={'format':2,'mode':'DIRECT_FILE_BYTES','session':state['session'],'salt':state['salt'],'batch':pending['batch'],'packets':pending['packets'],'files':files,'baseline_complete':len(state.get('done',{}))==len(files),'activation_allowed':False}
    session.save(folder/'manifest.json',{'manifest':value,'mac':usb.sign(bytes.fromhex(state['key']),value)})
    session.save(drive/'TradingIndicator-RawTransfer/current.json',{'mode':'DIRECT_FILE_BYTES','batch':str(folder.relative_to(drive))})
    return {'batch':pending['batch'],'bytes':sum(p['bytes'] for p in pending['packets']),'baseline_complete':value['baseline_complete'],'activation_allowed':False}


def queue(state_file):
    state=session.load(state_file);check_source(state)
    if state.get('outstanding'):raise ValueError('Two batches are already outstanding; acknowledge the oldest first')
    if not state['pending'] or not state['pending']['sealed']:raise ValueError('Finish the current raw batch before queueing another')
    state['outstanding']=[state['pending']];state['batch']=state['pending']['batch']+1;state['pending']=None;session.save(state_file,state)


def acknowledge(state_file,drive):
    state=session.load(state_file);outstanding=state.get('outstanding',[]);pending=outstanding[0] if outstanding else state['pending']
    if not pending or not pending['sealed']:raise ValueError('No sealed raw batch is awaiting a receipt')
    folder=Path(drive)/'TradingIndicator-RawTransfer'/state['session']/f'batch-{pending["batch"]:05d}'
    envelope=session.load(folder/'receipt.json');receipt=envelope['receipt'];usb.verify(bytes.fromhex(state['key']),receipt,envelope['mac'])
    if receipt!={'session':state['session'],'batch':pending['batch'],'packets':pending['packets'],'archived_and_imported':True,'activation_allowed':False}:raise ValueError('Receipt does not acknowledge this exact raw batch')
    missing=0
    for packet in pending['packets']:
        path=session.safe_file(folder,packet['file'])
        # The authenticated exact receipt already proves archived/imported bytes.
        # A lost transport copy must not block retiring that completed batch.
        if not path.exists():
            missing+=1;continue
        if session.digest(path)!=packet['sha256']:raise ValueError('USB transport bytes changed; no cleanup allowed')
    pending['clearing']=True;session.save(state_file,state)
    for packet in pending['packets']:
        path=session.safe_file(folder,packet['file'])
        if path.exists():path.unlink()
    if outstanding:state['outstanding'].pop(0)
    else:state['batch']=pending['batch']+1;state['pending']=None
    session.save(state_file,state)
    return {'source_data_retained':True,'snapshot_retained':True,'receiver_archive_retained':True,'already_missing_transport_chunks':missing}


def decrypt(path,key,packet,temporary):
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    from cryptography.exceptions import InvalidTag
    if path.stat().st_size!=packet['length']+len(MAGIC)+28 or not 0<=packet['length']<=CHUNK:raise ValueError('Invalid raw chunk size')
    with path.open('rb') as src:
        header=src.read(len(MAGIC)+12)
        if not header.startswith(MAGIC):raise ValueError('Unknown raw chunk format')
        src.seek(-16,2);tag=src.read(16);src.seek(len(header))
        cipher=Cipher(algorithms.AES(key),modes.GCM(header[len(MAGIC):],tag)).decryptor();cipher.authenticate_additional_data(header)
        with tempfile.TemporaryFile(dir=temporary) as out:
            remaining=packet['length'];sha=hashlib.sha256()
            while remaining:
                block=src.read(min(BLOCK,remaining))
                if not block:raise ValueError('Truncated raw chunk')
                data=cipher.update(block);out.write(data);sha.update(data);remaining-=len(block)
            try:out.write(cipher.finalize())
            except InvalidTag as error:raise ValueError('Raw chunk authentication failed') from error
            if sha.hexdigest()!=packet['plain_sha256']:raise ValueError('Database-byte checksum mismatch')
            out.seek(0);yield out


def receive(profile,batch,password,progress=None):
    profile=Path(profile).resolve();batch=Path(batch).resolve()
    if not (profile/'migration-pending.json').is_file():raise ValueError('Destination must remain in migration holding mode')
    envelope=session.load(batch/'manifest.json');value=envelope['manifest'];identity=value['session']
    if value.get('format')!=2 or value.get('mode')!='DIRECT_FILE_BYTES' or len(identity)!=32 or any(c not in '0123456789abcdef' for c in identity):raise ValueError('Invalid raw session')
    from . import raw_recovery
    saved_recovery=(profile/'raw-migrations'/identity/'archive').glob('*/unlock-*.json')
    key=raw_recovery.authenticate(batch,envelope,password,recovery_files=saved_recovery)
    if value.get('activation_allowed') is not False:raise ValueError('Only inactive raw imports are permitted')
    home=profile/'raw-migrations'/identity;home.mkdir(parents=True,exist_ok=True,mode=0o700);os.chmod(home,0o700)
    catalog=home/'catalog.json'
    for item in value['files']:target_path(home/'parts',item['target'])
    if catalog.exists() and session.load(catalog)!=value['files']:raise ValueError('Raw file catalog changed')
    if not catalog.exists():
        required=2*sum(item['size'] for item in value['files'])+20_000_000_000
        if shutil.disk_usage(home).free<required:raise ValueError('Receiver needs space for the reconstructed files plus retained encrypted archives')
        session.save(catalog,value['files'])
    ledger=home/'receiver.sqlite3';archive=home/'archive'/f'batch-{value["batch"]:05d}';archive.mkdir(parents=True,exist_ok=True)
    recovery=batch.parent/'unlock.json'
    if recovery.is_file():
        if recovery.stat().st_size>16384:raise ValueError('Recovery file exceeds its size limit')
        recovery_sha=session.digest(recovery)
        session.archive_packet(recovery,archive/('unlock-'+recovery_sha+'.json'),recovery_sha)
    with closing(sqlite3.connect(ledger)) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS chunks(number INTEGER PRIMARY KEY,sha TEXT NOT NULL,idx INTEGER,position INTEGER,length INTEGER,plain_sha TEXT)');conn.execute('CREATE TABLE IF NOT EXISTS files(idx INTEGER PRIMARY KEY,offset INTEGER NOT NULL)');conn.commit()
        for packet in value['packets']:
            source=session.safe_file(batch,packet['file']);saved=archive/source.name;session.archive_packet(source,saved,packet['sha256'])
            prior=conn.execute('SELECT sha FROM chunks WHERE number=?',(packet['number'],)).fetchone()
            if prior:
                if prior[0]!=packet['sha256']:raise ValueError('Different raw chunk replay')
                continue
            last=conn.execute('SELECT MAX(number) FROM chunks').fetchone()[0] or 0
            if packet['number']!=last+1:raise ValueError('Import raw batches in order')
            index=packet['index']
            if not isinstance(index,int) or not 0<=index<len(value['files']):raise ValueError('Invalid raw file index')
            item=value['files'][index];prior=conn.execute('SELECT offset FROM files WHERE idx=?',(index,)).fetchone();offset=prior[0] if prior else 0
            if packet['offset']!=offset or offset+packet['length']>item['size']:raise ValueError('Raw file offset mismatch')
            path=target_path(home/'parts',item['target']);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            for plain in decrypt(saved,key,packet,home):
                mode='r+b' if path.exists() else 'x+b'
                with path.open(mode) as out:
                    if mode=='x+b':os.chmod(path,0o600)
                    out.seek(offset);shutil.copyfileobj(plain,out,BLOCK);out.flush();os.fsync(out.fileno())
                # Verify actual reconstructed disk bytes before issuing a receipt.
                with path.open('rb') as verify:
                    verify.seek(offset);sha=hashlib.sha256();remaining=packet['length']
                    while remaining:
                        block=verify.read(min(BLOCK,remaining))
                        if not block:raise ValueError('Reconstructed file was truncated')
                        sha.update(block);remaining-=len(block)
                    if sha.hexdigest()!=packet['plain_sha256']:raise ValueError('Reconstructed file checksum failed')
            new_offset=offset+packet['length']
            conn.execute('INSERT OR REPLACE INTO files VALUES (?,?)',(index,new_offset));conn.execute('INSERT INTO chunks VALUES (?,?,?,?,?,?)',(packet['number'],packet['sha256'],index,offset,packet['length'],packet['plain_sha256']));conn.commit()
            if new_offset==item['size']:
                exposed=target_path(home/'stage',item['target']);exposed.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                if not exposed.exists():os.link(path,exposed)
            if progress:progress({'batch':value['batch'],'packet':packet['number']})
        # Repair a crash after ledger commit but before exposing a completed file.
        for index,offset in conn.execute('SELECT idx,offset FROM files'):
            item=value['files'][index]
            if offset==item['size']:
                path=target_path(home/'parts',item['target']);exposed=target_path(home/'stage',item['target']);exposed.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                if not exposed.exists():os.link(path,exposed)
    receipt={'session':identity,'batch':value['batch'],'packets':value['packets'],'archived_and_imported':True,'activation_allowed':False}
    session.save(archive/'manifest.json',envelope);session.save(archive/'receipt.json',{'receipt':receipt,'mac':usb.sign(key,receipt)})
    session.save(batch/'receipt.json',{'receipt':receipt,'mac':usb.sign(key,receipt)})
    return {'status':'RAW_STAGED_ONLY','batch':value['batch'],'baseline_complete':value['baseline_complete'],'activation_allowed':False}
