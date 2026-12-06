"""Read-only, bounded-cost portability inventory. No market calculations or transfers."""
import argparse
from contextlib import closing
import json
from pathlib import Path, PureWindowsPath
import platform
import sqlite3
import sys

RECONFIGURE={'mobile_push.json','android_push.json','public_access.json','remembered_sessions.sqlite3'}


def absolute_fields(value, prefix=''):
    """Report field names, never values that could include credentials or tokens."""
    if isinstance(value,dict):
        for key,item in value.items():yield from absolute_fields(item,prefix+'/'+str(key))
    elif isinstance(value,list):
        for i,item in enumerate(value):yield from absolute_fields(item,prefix+'/'+str(i))
    elif isinstance(value,str) and (Path(value).is_absolute() or PureWindowsPath(value).is_absolute()):
        yield prefix


def inspect_profile(folder, *, deep=False):
    root=Path(folder).expanduser().resolve()
    report={'format':1,'host':{'system':platform.system(),'machine':platform.machine(),'python':platform.python_version()},
            'status':'checks_passed','deep_check':deep,'issues':[],'databases':[],'machine_configuration':[],
            'scope':'Profile inventory only; native builds, browser preferences, external files and remote delivery are not certified'}
    def issue(code,file=None,**details):
        report['issues'].append({'code':code,**({'file':file} if file else {}),**details})
        report['status']='needs_attention'
    if not root.is_dir():
        issue('profile_missing');return report
    try:
        marker=json.loads((root/'profile.json').read_text())
        if not isinstance(marker,dict) or marker.get('format')!=1:issue('unsupported_profile_format','profile.json')
    except (OSError,ValueError):issue('portable_profile_marker_missing_or_invalid','profile.json')
    for name in ('config','storage','accounts'):
        if not (root/name).is_dir():issue('profile_directory_missing',name)
    # JSON configuration is small; never scan potentially huge stored reports.
    for name in ('config','accounts'):
        directory=root/name
        if directory.is_symlink():issue('external_symlink',name);continue
        if not directory.is_dir():continue
        for path in sorted(directory.glob('*.json')):
            relative=path.relative_to(root).as_posix()
            if path.is_symlink():issue('external_symlink',relative);continue
            if path.name in RECONFIGURE:report['machine_configuration'].append(relative)
            if path.stat().st_size>1024*1024:issue('configuration_too_large_to_inspect',relative);continue
            try:
                fields=list(absolute_fields(json.loads(path.read_text())))
                if fields:issue('absolute_path_references',relative,fields=fields)
            except (OSError,ValueError):issue('invalid_configuration',relative)
    for name in ('storage','accounts'):
        directory=root/name
        if directory.is_symlink():issue('external_symlink',name);continue
        if not directory.is_dir():continue
        candidates=list(directory.glob('*'))
        liquidity=directory/'liquidity'
        if name=='storage' and liquidity.is_dir() and not liquidity.is_symlink():candidates.extend(liquidity.glob('*'))
        for path in sorted(candidates):
            if path.is_symlink():issue('external_symlink',path.relative_to(root).as_posix());continue
            if path.suffix not in ('.db','.sqlite','.sqlite3') or not path.is_file():continue
            relative=path.relative_to(root).as_posix()
            entry={'file':relative,'bytes':path.stat().st_size,'status':'readable'}
            if path.name in RECONFIGURE:report['machine_configuration'].append(relative)
            wal=path.with_name(path.name+'-wal')
            if wal.exists() and wal.stat().st_size:
                issue('wal_present_use_sqlite_backup_or_stopped_checkpoint',relative)
            try:
                with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)) as conn:
                    conn.execute('PRAGMA query_only=ON')
                    entry['table_count']=conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
                    if deep:
                        rows=conn.execute('PRAGMA quick_check').fetchall()
                        entry['integrity']='ok' if rows==[('ok',)] else 'failed'
                        if entry['integrity']!='ok':issue('database_integrity_failed',relative)
            except sqlite3.Error:
                entry['status']='unreadable';issue('database_unreadable',relative)
            report['databases'].append(entry)
    report['database_bytes']=sum(item['bytes'] for item in report['databases'])
    if report['machine_configuration']:issue('machine_services_require_target_review')
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',required=True,type=Path)
    parser.add_argument('--deep',action='store_true',help='Opt-in SQLite quick_check; may scan large databases')
    args=parser.parse_args(argv)
    result=inspect_profile(args.profile,deep=args.deep)
    print(json.dumps(result,indent=2))
    return 0 if result['status']=='checks_passed' else 1


if __name__=='__main__':sys.exit(main())
