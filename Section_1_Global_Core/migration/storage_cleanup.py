"""Inventory disk usage; remove only authenticated, redundant transport packets.

Never removes active databases, reconstructed baselines, drawings, credentials,
receipts, recovery envelopes, snapshots, or the original laptop's data.
"""
import os
import re
from pathlib import Path
import shutil
from . import handover, raw_recovery, raw_transfer, usb, usb_session as session


def inventory(profile):
    profile=Path(profile).resolve();seen=set();categories={}
    for root,dirs,files in os.walk(profile,followlinks=False):
        dirs[:]=[name for name in dirs if not (Path(root)/name).is_symlink()]
        for name in files:
            path=Path(root)/name
            if path.is_symlink():continue
            stat=path.stat();inode=(stat.st_dev,stat.st_ino)
            if inode in seen:continue
            seen.add(inode);relative=path.relative_to(profile);parts=relative.parts
            if parts[0]=='raw-migrations':
                category='encrypted_transfer_archives' if path.suffix=='.tiu' else 'retained_baseline_and_proofs'
            elif parts[0]=='migrations':category='older_row_transfer_staging'
            elif parts[0]=='storage' and name.startswith('features.pre-pine-v3'):category='legacy_feature_backups'
            elif parts[0]=='final-migrations':category='final_handover_staging_and_proofs'
            elif parts[0] in ('storage','accounts'):category='active_storage_and_accounts'
            else:category='configuration_logs_and_other_files'
            value=categories.setdefault(category,{'files':0,'logical_bytes':0,'allocated_bytes_estimate':0})
            value['files']+=1;value['logical_bytes']+=stat.st_size;value['allocated_bytes_estimate']+=getattr(stat,'st_blocks',0)*512
    disk=shutil.disk_usage(profile)
    return {'profile':str(profile),'filesystem_used_bytes':disk.used,'filesystem_free_bytes':disk.free,
            'categories':categories,'note':'Hard links counted once. APFS clones can share disk blocks, so category allocated estimates must not be summed as physical disk usage. Encrypted archives are separate retained copies, not additional market rows.'}


def plan(profile,password):
    profile=Path(profile).resolve()
    if (profile/'migration-pending.json').exists():raise ValueError('Complete activation before cleaning transport archives')
    activation_envelope=session.load(profile/'handover-complete.json');activation=activation_envelope['activation']
    final_home=profile/'final-migrations'/handover.identity(activation['session'])
    final_envelope=session.load(final_home/'manifest.json');final=final_envelope['manifest']
    baseline=handover.identity(final['baseline_session']);home=profile/'raw-migrations'/baseline
    if not final_home.resolve().is_relative_to(profile) or not home.resolve().is_relative_to(profile):
        raise ValueError('Migration metadata escaped the selected profile')
    manifests=sorted((home/'archive').glob('batch-*/manifest.json'))
    if not manifests:raise ValueError('Authenticated baseline manifests are missing; nothing will be deleted')
    key=raw_recovery.authenticate(manifests[0].parent,session.load(manifests[0]),password,recovery_files=(home/'archive').glob('*/unlock-*.json'))
    usb.verify(key,activation,activation_envelope['mac']);usb.verify(key,final,final_envelope['mac'])
    if activation.get('kind')!='INTEL_ACTIVATED' or activation.get('manifest_sha256')!=handover.digest_value(final):raise ValueError('Final activation proof does not match')
    report=handover.authenticated(home/'baseline-verified.json',key,'report')
    if report.get('session')!=baseline or report.get('complete') is not True or report.get('integrity_ok') is not True:raise ValueError('A complete baseline verification is required')
    for item in report['files']:
        path=raw_transfer.target_path(home/'parts',item['target'])
        if not path.is_file() or path.stat().st_size!=item['size'] or path.stat().st_mtime_ns!=item['mtime_ns']:
            raise ValueError('Retained baseline changed; keep transport archives until reviewed')
    files=[];total=0
    for index,path in enumerate(manifests,1):
        if not path.parent.resolve().is_relative_to(home.resolve()):raise ValueError('Archive folder escaped its baseline')
        value=handover.authenticated(path,key,'manifest')
        receipt=handover.authenticated(path.parent/'receipt.json',key,'receipt')
        if value.get('format')!=2 or value.get('session')!=baseline or value.get('batch')!=index:
            raise ValueError('Baseline manifest sequence differs; nothing will be deleted')
        if receipt!={'session':baseline,'batch':index,'packets':value['packets'],'archived_and_imported':True,'activation_allowed':False}:
            raise ValueError('Receipt does not acknowledge these exact packets')
        for packet in value['packets']:
            target=path.parent/packet['file']
            if target.is_symlink():raise ValueError('A packet path is a symlink; cleanup refused')
            target=session.safe_file(path.parent,packet['file'])
            if not target.exists():continue
            stat=target.stat()
            if stat.st_nlink!=1 or stat.st_size!=packet['bytes']:
                raise ValueError('Archive is linked or changed; retain it for inspection')
            files.append(target);total+=stat.st_size
    if not value.get('baseline_complete'):raise ValueError('Final baseline manifest is missing')
    return {'files':files,'bytes':total,'baseline_session':baseline}


def clean(profile,password):
    value=plan(profile,password);removed=0
    # The plan is authenticated and fully validated before deleting any packet.
    for path in value['files']:
        path.unlink();removed+=1
    result={'status':'VERIFIED_TRANSPORT_ARCHIVES_REMOVED','files_removed':removed,'bytes_removed':value['bytes'],
            'baseline_session':value['baseline_session'],'active_databases_retained':True,'baseline_retained':True,
            'original_laptop_untouched':True,'receipts_and_recovery_retained':True}
    session.save(Path(profile)/'logs/transport-archive-cleanup.json',result)
    return result


def clean_old_feature_backup(profile,password):
    """Remove only the previous backup quarantined by the new clone preparer."""
    profile=Path(profile).resolve();plan(profile,password) # Authenticate activation and require intact retained baseline.
    backup=profile/'storage/features.pre-pine-v3.db';record=backup.with_suffix('.db.clone.json')
    value=session.load(record)
    from . import feature_backup
    if value.get('kind')!='APFS_LEGACY_FEATURE_BACKUP' or value.get('fingerprint')!=feature_backup.fingerprint(backup):
        raise ValueError('A complete independent feature snapshot must be retained before old-backup cleanup')
    previous=value.get('preserved_previous');files=[]
    if previous:
        old=Path(previous)
        if old.parent.resolve()!=(profile/'storage').resolve() or not re.fullmatch(r'features\.pre-pine-v3\.preserved-[0-9a-f]{32}\.db',old.name):
            raise ValueError('Old-backup path does not match the recorded quarantine')
        for suffix in ('','-journal','-wal','-shm'):
            target=Path(str(old)+suffix)
            if target.is_symlink():raise ValueError('Old backup is a symlink; cleanup refused')
            if target.exists():
                if target.stat().st_nlink!=1:raise ValueError('Old backup is multiply linked; retain for inspection')
                files.append(target)
    total=sum(p.stat().st_size for p in files)
    for path in files:path.unlink()
    value['preserved_previous']=None;session.save(record,value)
    result={'status':'RECORDED_OLD_FEATURE_BACKUP_REMOVED','files_removed':len(files),'bytes_removed':total,
            'active_features_retained':True,'complete_clone_retained':True,'baseline_retained':True,'original_laptop_untouched':True}
    session.save(profile/'logs/old-feature-backup-cleanup.json',result)
    return result
