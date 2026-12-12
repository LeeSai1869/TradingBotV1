"""Locate push setup files on external volumes; print paths/types, never contents."""
import argparse
import json
import os
from pathlib import Path

SKIP={'.Trashes','.Spotlight-V100','.fseventsd','.git','node_modules'}


def scan(root):
    count=0
    for folder,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d not in SKIP]
        for name in files:
            if not name.lower().endswith('.json'):continue
            path=Path(folder)/name
            try:
                if path.is_symlink() or path.stat().st_size>2_000_000:continue
                data=json.loads(path.read_text())
                if not isinstance(data,dict):continue
                kind=('Firebase service account' if data.get('type')=='service_account' else
                      'Android Firebase app' if 'project_info' in data and 'client' in data else
                      'Push configuration' if 'service_account_file' in data or 'private_key_file' in data else None)
                if kind:print(kind+': '+str(path),flush=True);count+=bool(kind)
            except (OSError,ValueError):continue
    return count


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path);args=parser.parse_args()
    volumes=Path('/Volumes')
    roots=[args.root] if args.root else [p for p in volumes.iterdir() if p.is_dir() and not p.is_symlink() and p.name!='Recovery'] if volumes.is_dir() else []
    count=0
    for root in roots:
        print('Checking: '+str(root),flush=True);count+=scan(root)
    print('Matching files: '+str(count)+'. No files changed or uploaded.')

if __name__=='__main__':main()
