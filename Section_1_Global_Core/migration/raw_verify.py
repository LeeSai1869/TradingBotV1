"""Authenticate a complete imported baseline and verify its bytes and SQLite files."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import sqlite3
import time
from . import raw_recovery,raw_transfer,usb,usb_session as session


def verify(profile,identity,password,progress=None):
    profile=Path(profile).resolve()
    if not (profile/'migration-pending.json').is_file():raise ValueError('Baseline verification requires migration holding mode')
    if len(identity)!=32 or any(c not in '0123456789abcdef' for c in identity):raise ValueError('Invalid raw session')
    home=profile/'raw-migrations'/identity
    manifests=sorted((home/'archive').glob('batch-*/manifest.json'))
    if not manifests:raise ValueError('No archived raw batches found')
    first=session.load(manifests[0]);key=raw_recovery.authenticate(manifests[0].parent,first,password,recovery_files=(home/'archive').glob('*/unlock-*.json'))
    files=first['manifest']['files'];catalog=session.load(home/'catalog.json')
    if catalog!=files:raise ValueError('Imported catalog differs from authenticated source')
    packets=[];last=0
    for batch_no,path in enumerate(manifests,1):
        envelope=session.load(path);value=envelope['manifest'];usb.verify(key,value,envelope['mac'])
        if value.get('format')!=2 or value.get('mode')!='DIRECT_FILE_BYTES' or value['session']!=identity or value['batch']!=batch_no or value['files']!=files:raise ValueError('Missing, changed or mismatched baseline batch')
        for packet in value['packets']:
            if packet['number']!=last+1:raise ValueError('Baseline chunk sequence has a gap')
            packets.append(packet);last=packet['number']
    if not value.get('baseline_complete'):raise ValueError('The final baseline batch has not been imported yet')
    offsets=[0]*len(files);by_file={i:[] for i in range(len(files))}
    for packet in packets:
        i=packet['index']
        if not isinstance(i,int) or not 0<=i<len(files) or packet['offset']!=offsets[i] or not 0<=packet['length']<=raw_transfer.CHUNK:raise ValueError('Baseline offsets are inconsistent')
        offsets[i]+=packet['length'];by_file[i].append(packet)
    if any(offsets[i]!=f['size'] or not by_file[i] for i,f in enumerate(files)):raise ValueError('Baseline file coverage is incomplete')
    result=[];total=sum(f['size'] for f in files);done=0;started=time.monotonic()
    for i,item in enumerate(files):
        path=raw_transfer.target_path(home/'parts',item['target']);stage=raw_transfer.target_path(home/'stage',item['target'])
        if not path.is_file() or path.stat().st_size!=item['size'] or not stage.is_file() or not path.samefile(stage):raise ValueError('A completed baseline file is missing or changed: '+item['target'])
        before=path.stat();full=hashlib.sha256()
        with path.open('rb') as stream:
            for packet in by_file[i]:
                digest=hashlib.sha256();remaining=packet['length']
                while remaining:
                    block=stream.read(min(raw_transfer.BLOCK,remaining))
                    if not block:raise ValueError('Baseline file ended early')
                    digest.update(block);full.update(block);remaining-=len(block);done+=len(block)
                if digest.hexdigest()!=packet['plain_sha256']:raise ValueError('Baseline bytes differ from source: '+item['target'])
                if progress:progress({'phase':'bytes','file':item['target'],'done':done,'total':total})
        after=path.stat()
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Baseline changed during verification')
        integrity='not a database'
        if item['database']:
            if progress:progress({'phase':'SQLite integrity','file':item['target'],'done':done,'total':total})
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as conn:
                conn.execute('PRAGMA query_only=ON')
                rows=conn.execute('PRAGMA quick_check').fetchall()
                if rows!=[('ok',)]:raise ValueError('SQLite integrity check failed: '+item['target'])
                integrity='ok'
        elif path.suffix=='.json':
            if path.stat().st_size>16*1024**2:raise ValueError('Configuration exceeds review limit')
            json.loads(path.read_text())
        result.append({'target':item['target'],'size':item['size'],'sha256':full.hexdigest(),'mtime_ns':after.st_mtime_ns,'database':item['database'],'integrity':integrity})
    report={'format':1,'kind':'BASELINE_VERIFIED','session':identity,'files':result,'bytes':total,'chunks':len(packets),'batches':len(manifests),'complete':True,'integrity_ok':True,'activation_allowed':False,'seconds':round(time.monotonic()-started,3),'scope':'Reconstructed bytes and SQLite quick_check; retained archives are not rescanned'}
    envelope={'report':report,'mac':usb.sign(key,report)};session.save(home/'baseline-verified.json',envelope)
    return envelope
