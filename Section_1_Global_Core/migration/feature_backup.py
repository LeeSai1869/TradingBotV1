"""Prepare the legacy replay backup with an independent APFS clone on macOS.

Called before the portable runner starts writing. Preserve any existing partial
or old backup under another name; never delete it or copy the entire database.
"""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
import uuid
from . import raw_snapshot, usb_session


def fingerprint(path):
    stat=Path(path).stat()
    return [stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns]


def prepare(profile, *, clone=None):
    if clone is None:
        if sys.platform!='darwin':return {'status':'PLATFORM_UNCHANGED'}
        clone=raw_snapshot.clone_file
    path=Path(profile).resolve()/'storage/features.db'
    if not path.is_file():return {'status':'NO_FEATURE_DATABASE'}
    backup=path.with_name('features.pre-pine-v3.db')
    record=backup.with_suffix('.db.clone.json')
    if backup.with_suffix('.db.retired').exists():return {'status':'EXPLICITLY_RETIRED'}
    if record.is_file() and backup.is_file():
        saved=usb_session.load(record)
        if saved.get('kind')=='APFS_LEGACY_FEATURE_BACKUP' and saved.get('fingerprint')==fingerprint(backup):
            if backup.samefile(path):raise ValueError('Legacy backup must be independent of active memory')
            return {'status':'CLONE_ALREADY_RETAINED'}
    temporary=backup.with_name('features.clone-'+uuid.uuid4().hex+'.db')
    # Normal SQLite recovery/checkpoint first. The portable runner's exclusive
    # process lock is already held; SQL locks reject any other database writer.
    with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=5)) as conn:
        conn.execute('SELECT name FROM sqlite_master LIMIT 1').fetchone()
        if conn.execute('PRAGMA journal_mode').fetchone()[0]=='wal':
            if conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
                raise ValueError('Features WAL is busy; retry startup after readers finish')
        conn.execute('BEGIN EXCLUSIVE')
        wal=Path(str(path)+'-wal')
        if wal.is_file() and wal.stat().st_size:raise ValueError('Feature writer advanced during clone preparation')
        clone(path,temporary)
        if temporary.samefile(path) or temporary.stat().st_size!=path.stat().st_size:
            raise ValueError('Independent feature snapshot validation failed')
        os.chmod(temporary,0o600)
    preserved=None
    if backup.exists():
        preserved=backup.with_name('features.pre-pine-v3.preserved-'+uuid.uuid4().hex+'.db')
        backup.replace(preserved)
        for suffix in ('-journal','-wal','-shm'):
            old=Path(str(backup)+suffix)
            if old.exists():old.replace(Path(str(preserved)+suffix))
    temporary.replace(backup)
    usb_session.save(record,{'kind':'APFS_LEGACY_FEATURE_BACKUP','fingerprint':fingerprint(backup),
                            'preserved_previous':str(preserved) if preserved else None})
    print('[runner] legacy feature backup ready via independent APFS clone; no full database copy; previous files retained',flush=True)
    return {'status':'CLONE_READY','preserved_previous':str(preserved) if preserved else None}
