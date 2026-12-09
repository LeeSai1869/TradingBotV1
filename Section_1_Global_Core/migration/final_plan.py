"""Estimate binary changes using a fresh APFS clone; source services resume afterward."""
import hashlib
import os
import secrets
from pathlib import Path
import time
from . import raw_snapshot,raw_transfer,usb,usb_session as session

BLOCK=65536


def plan(project,baseline_file,plan_file,databases,extra=(),*,clone=raw_snapshot.clone_file,manage_services=True,minimum_free=raw_snapshot.RESERVE,progress=None):
    baseline=session.load(baseline_file);raw_transfer.check_source(baseline)
    if len(baseline.get('done',{}))!=len(baseline['files']):raise ValueError('Finish exporting the full baseline first')
    plan_file=Path(plan_file)
    if plan_file.exists():
        current=session.load(plan_file)
        if current.get('baseline_session')!=baseline['session']:raise ValueError('Existing plan belongs to a different baseline')
        if current.get('plan'):return current['plan']
        if current['phase']!='ready':raise ValueError('Planning snapshot was not completed; review service restoration first')
    else:
        # Reuse the protected session key, without asking for or printing it.
        raw_snapshot.prepare(project,plan_file,None,databases,extra,clone=clone,manage_services=manage_services,minimum_free=minimum_free,key_material=(bytes.fromhex(baseline['salt']),bytes.fromhex(baseline['key'])),snapshot_root=plan_file.parent/'file-snapshots')
        current=session.load(plan_file);current['baseline_session']=baseline['session'];session.save(plan_file,current)
    old={item['target']:item for item in baseline['files']}
    now={item['target']:item for item in current['files']}
    if any(item['database'] and name not in now for name,item in old.items()):raise ValueError('A baseline database has disappeared on the source; review before finalisation')
    changes=Path(current['snapshot'])/('changed-blocks-'+secrets.token_hex(4)+'.jsonl');total=changed=count=0;files=[];started=time.monotonic()
    with changes.open('xb') as output:
        for item in current['files']:
            prior=old.get(item['target']);prior_path=Path(prior['path']) if prior else None
            base=prior_path.open('rb') if prior else None;before_hash=hashlib.sha256();after_hash=hashlib.sha256();offset=0;file_changed=0
            try:
                with Path(item['path']).open('rb') as fresh:
                    while True:
                        a=base.read(BLOCK) if base else b'';b=fresh.read(BLOCK)
                        if not a and not b:break
                        before_hash.update(a);after_hash.update(b)
                        if a!=b and b:
                            row={'target':item['target'],'offset':offset,'length':len(b),'before_length':min(len(a),len(b)),'before_sha256':hashlib.sha256(a[:len(b)]).hexdigest(),'after_sha256':hashlib.sha256(b).hexdigest()}
                            output.write(usb.canonical(row)+b'\n');changed+=len(b);file_changed+=len(b);count+=1
                        offset+=BLOCK;total+=len(b)
                        if progress and offset%(256*1024**2)==0:progress({'file':item['target'],'scanned':total,'changed':changed})
            finally:
                if base:base.close()
            files.append({'target':item['target'],'base_size':prior['size'] if prior else 0,'final_size':item['size'],'base_sha256':before_hash.hexdigest(),'final_sha256':after_hash.hexdigest(),'changed_bytes':file_changed,'database':item['database']})
        output.flush();os.fsync(output.fileno())
    current['plan']={'kind':'PRELIMINARY_BINARY_CHANGE_PLAN','baseline_session':baseline['session'],'snapshot_session':current['session'],'files':files,'changed_bytes':changed,'blocks':count,'plan_file':str(changes),'plan_sha256':session.digest(changes),'scan_seconds':round(time.monotonic()-started,3),'captured_utc':current.get('captured_utc'),'removed_targets':sorted(set(old)-set(now)),'source_services_resumed':True,'final_freeze_required':True,'activation_allowed':False}
    session.save(plan_file,current)
    return current['plan']
