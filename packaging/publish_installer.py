"""Publish an already-verified installer to an isolated Git distribution branch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

BRANCH='dist/intel-macos-preview'
NAME='TradingIndicator-Intel-macOS.pkg'

def verify(folder,expected_source):
    folder=Path(folder);pkg=folder/NAME
    if not pkg.is_file() or pkg.stat().st_size>=100*1024**2:raise ValueError('Installer missing or exceeds Git distribution limit')
    metadata=json.loads((folder/(NAME+'.json')).read_text())
    with pkg.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    checksum=(folder/(NAME+'.sha256')).read_text().split()
    if checksum!=[digest,NAME] or metadata.get('sha256')!=digest:raise ValueError('Installer checksum mismatch')
    smoke=metadata.get('frozen_smoke',{})
    if metadata.get('architecture')!='x86_64' or metadata.get('data_included') is not False or metadata.get('automatic_service_start') is not False or smoke.get('status')!='PASS' or smoke.get('source_revision')!=expected_source:raise ValueError('Installer provenance or safety metadata mismatch')
    if metadata.get('usb_staging_enabled'):
        sender=folder/'TradingIndicator-USB-Sender.pyz'
        with sender.open('rb') as stream:sender_sha=hashlib.file_digest(stream,'sha256').hexdigest()
        if metadata.get('sender_sha256')!=sender_sha or (folder/'TradingIndicator-USB-Sender.pyz.sha256').read_text().split()!=[sender_sha,sender.name]:raise ValueError('Sender helper checksum mismatch')
    return metadata

def publish(folder,expected_source):
    folder=Path(folder).resolve();metadata=verify(folder,expected_source)
    def git(*args,env=None,input=None):
        result=subprocess.run(['git',*args],text=True,input=input,capture_output=True,check=True,env=env);return result.stdout.strip()
    remote=git('ls-remote','--heads','origin',f'refs/heads/{BRANCH}')
    parent=[]
    if remote:
        sha=remote.split()[0];git('fetch','origin',f'refs/heads/{BRANCH}');parent=['-p',sha]
    readme=f'''# Trading Indicator — Intel Mac test installer

Source: {expected_source}

Open {NAME} on the receiving Intel Mac (macOS 13 or newer).
Choose Prepare for migration on first launch. No developer tools are needed.

This is an unsigned, not-notarized test installer. USB staging is available when the sender helper is included. Final activation
is disabled until the complete transfer is verified. Keep the original app and data intact. Installing
this package does not transfer, remove or verify your stored memory. Destination
workers remain disabled in migration holding mode.

Only installer files are in this branch. No private databases or accounts are included.
'''
    with tempfile.TemporaryDirectory() as temp:
        env=dict(os.environ,GIT_INDEX_FILE=str(Path(temp)/'index'))
        git('read-tree','--empty',env=env)
        names=[NAME+suffix for suffix in ('','.sha256','.json')]
        if metadata.get('usb_staging_enabled'):names+=['TradingIndicator-USB-Sender.pyz','TradingIndicator-USB-Sender.pyz.sha256']
        for name in names:
            blob=git('hash-object','-w',str(folder/name))
            git('update-index','--add','--cacheinfo',f'100644,{blob},{name}',env=env)
        blob=git('hash-object','-w','--stdin',input=readme)
        git('update-index','--add','--cacheinfo',f'100644,{blob},README.md',env=env)
        tree=git('write-tree',env=env)
        commit=git('commit-tree',tree,*parent,'-m',f'Publish verified Intel installer from {expected_source[:12]}')
        git('push','origin',f'{commit}:refs/heads/{BRANCH}')
    print(json.dumps({'branch':BRANCH,'commit':commit,'installer_sha256':metadata['sha256'],'source_revision':expected_source}))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--folder',type=Path,required=True);parser.add_argument('--expected-source',required=True)
    args=parser.parse_args();publish(args.folder,args.expected_source)
