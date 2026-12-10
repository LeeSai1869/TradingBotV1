"""Original-Mac commands for direct file transfer, separate from old row sessions."""
import argparse
import getpass
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from . import raw_snapshot,raw_transfer,usb_session,usb_sender


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['probe','snapshot','export','queue','ack','status','restore-services','unlock','final-plan','final-plan-status','final-export','final-status','final-authorize','final-restore'])
    parser.add_argument('--source',type=Path,default=Path.cwd())
    parser.add_argument('--state',type=Path,default=Path.home()/'.tradingbot/migrations/raw-sender.json')
    parser.add_argument('--usb',type=Path)
    parser.add_argument('--batch-gb',type=float,default=28)
    parser.add_argument('--pause-services',action='store_true',help='Allow consistent APFS capture; snapshot/plan restore services, final-export leaves original services stopped')
    args=parser.parse_args(argv)
    if args.command.startswith('final-') and args.command not in ('final-plan','final-plan-status'):
        from . import handover
        final_file=args.state.with_name('handover.json')
        if args.command=='final-status':
            value=usb_session.load(final_file)
            print(json.dumps({k:value.get(k) for k in ('phase','session','baseline_session','captured_utc')},indent=2));return 0
        args.state.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        import fcntl
        with args.state.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if args.command=='final-restore':
                print(json.dumps(handover.restore(final_file),indent=2));return 0
            drive=usb_sender.validate_usb(args.usb or usb_sender.choose_usb(),args.source)
            if args.command=='final-authorize':
                print(json.dumps(handover.authorize(final_file,drive),indent=2));return 0
            if not args.pause_services:raise ValueError('Final export requires --pause-services. The original stays stopped until handover or explicit final-restore')
            print('FINAL HANDOVER: stopping original backend services and disabling their login restart. All original data is retained.',flush=True)
            def progress(info):print(f"{info['file']}: {info['scanned']/1e9:.2f} GB scanned; {info['changed']/1e9:.2f} GB final changes",flush=True)
            with raw_snapshot.stay_awake():
                handover.freeze(args.source.resolve(),args.state,final_file,drive,usb_sender.sources(args.source.resolve()),raw_snapshot.config_sources(args.source.resolve()))
                print(json.dumps(handover.export(final_file,drive,progress=progress),indent=2))
            print('Original services remain OFF. Import final changes on Intel, then return this USB for final-authorize. Retain every original database.',flush=True)
            return 0
    if args.command=='probe':print(json.dumps(raw_snapshot.probe(args.source.resolve())));return 0
    if args.command=='status':
        state=usb_session.load(args.state)
        print(json.dumps({'phase':state['phase'],'session':state['session'],'copied_bytes':sum(state['offsets'].values()),'total_bytes':sum(f['size'] for f in state['files']),'outstanding_batches':[p['batch'] for p in state['outstanding']],'current_batch':state['pending']['batch'] if state['pending'] else None,'snapshot_free_bytes':shutil.disk_usage(state['snapshot']).free,'activation_allowed':False},indent=2));return 0
    if args.command=='final-plan-status':
        value=usb_session.load(args.state.with_name('final-plan.json'))
        report=value.get('plan')
        print(json.dumps(report or {'status':'Snapshot captured; change scan not complete','source_services_resumed':value.get('restore_attempted',False)},indent=2));return 0
    if args.command=='unlock':
        from . import raw_recovery
        drive=usb_sender.validate_usb(args.usb or usb_sender.choose_usb(),args.source)
        code=raw_recovery.create(args.state,drive)
        print('USB session verified. Encrypted recovery file written; database packets unchanged.')
        print('PRIVATE RECOVERY CODE — enter it on the Intel Mac. DO NOT paste it into chat:')
        print(code)
        print('The code is not a plaintext session key. Keep it private; it unlocks this session.')
        return 0
    args.state.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    import fcntl
    with args.state.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.command=='final-plan':
            if not args.pause_services:raise ValueError('The change plan requires --pause-services for a fresh clone; services resume before scanning')
            from . import final_plan
            def progress(info):print(f"Scanning {info['file']}: {info['scanned']/1e9:.2f} GB scanned; {info['changed']/1e9:.2f} GB changed",flush=True)
            report=final_plan.plan(args.source,args.state,args.state.with_name('final-plan.json'),usb_sender.sources(args.source.resolve()),raw_snapshot.config_sources(args.source.resolve()),progress=progress)
            print(json.dumps(report,indent=2));return 0
        if args.command=='restore-services':
            final_file=args.state.with_name('handover.json')
            if final_file.exists() and usb_session.load(final_file)['phase']!='aborted':raise ValueError('A final handover is in progress; use final-restore before authorization, never restore-services')
            state=usb_session.load(args.state);raw_snapshot.resume_services(state['services']);print('Previously loaded services restored. Original data retained.');return 0
        if args.command=='snapshot':
            if not args.pause_services:raise ValueError('Snapshot preparation requires --pause-services; no services have been stopped')
            if args.state.exists():raise ValueError('A snapshot session already exists; use status/restore-services, not snapshot again')
            password=getpass.getpass('Create a private raw-transfer password (12+ characters): ')
            if password!=getpass.getpass('Repeat password: '):raise ValueError('Passwords do not match')
            print('Testing APFS cloning, then briefly stopping known backend services. Originals are retained.',flush=True)
            result=raw_snapshot.prepare(args.source,args.state,password,usb_sender.sources(args.source.resolve()),raw_snapshot.config_sources(args.source.resolve()))
            print(json.dumps(result,indent=2));print('Original services restored. Export will read frozen file bytes only.',flush=True);return 0
        if not 0<args.batch_gb<=60:raise ValueError('Batch target must be positive and no more than 60 GB; free-space guard also applies')
        drive=usb_sender.validate_usb(args.usb or usb_sender.choose_usb(),args.source)
        if args.command=='ack':
            if input('Clear ONLY receipt-verified raw USB copies? Type REUSE: ')!='REUSE':raise ValueError('No USB files cleared')
            print(json.dumps(raw_transfer.acknowledge(args.state,drive),indent=2));return 0
        if args.command=='queue':
            state=usb_session.load(args.state)
            if state['pending'] and state['pending']['sealed']:
                previous=drive/'TradingIndicator-RawTransfer'/state['session']/f"batch-{state['pending']['batch']:05d}"
                if previous.exists():raise ValueError('Use the other USB for the queued batch')
                raw_transfer.queue(args.state)
        print('DIRECT FILE BYTES: no row conversion or feature calculation. Keep USB connected until Batch ready.',flush=True)
        def progress(info):print(f"Batch {info['batch']} · chunk {info['chunk']} · batch {info['batch_bytes']/1e9:.2f} GB · total {info['total_bytes']/1e9:.2f} GB · {info['mbps']:.1f} MB/s",flush=True)
        print(json.dumps(raw_transfer.export(args.state,drive,max_bytes=int(args.batch_gb*1e9),progress=progress),indent=2))
        print('Batch ready. Safely eject, then import with the updated Intel app. Originals and snapshots retained.',flush=True)
        return 0
