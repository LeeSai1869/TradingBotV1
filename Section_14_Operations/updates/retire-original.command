#!/bin/bash
# Retire this verified migration's ORIGINAL Mac only. Never run on Intel.
set -euo pipefail
if [ "$HOME" != /Users/jhanzeebakbar ] || [ "$(id -un)" != jhanzeebakbar ]; then
    echo 'STOP: this cleanup is restricted to the original jhanzeebakbar Mac account.'; exit 1
fi
project="$HOME/Scalp Indicator V1"
tools="$HOME/Desktop/TradingIndicator-Finalisation-Tools/TradingIndicator-USB-Sender.pyz"
if [ -e "$HOME/TradingIndicatorData/handover-complete.json" ]; then
    echo 'STOP: an activated destination profile exists here; no cleanup performed.'; exit 1
fi
if [ -L "$project" ] || [ -L "$HOME/.tradingbot" ]; then
    echo 'STOP: source folders are symbolic links; explicit path review required.'; exit 1
fi
if [ ! -x "$project/.venv-build/bin/python" ] || [ ! -f "$tools" ]; then
    echo 'STOP: original migration verification tools are missing.'; exit 1
fi
# Use the already-deployed sender's guards, including lsof and frozen source
# fingerprints. Changed data or a returned original producer blocks retirement.
cd "$HOME"
"$project/.venv-build/bin/python" - "$tools" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from ti_usb import handover
state=json.loads((Path.home()/'.tradingbot/migrations/handover.json').read_text())
if state.get('phase')!='authorized':raise SystemExit('STOP: Intel handover is not authorized.')
handover.assert_stopped(state)
print('Authorized migration checked. Original services and database handles are closed.')
PY
paths=("$project" "$HOME/.tradingbot"
       "$HOME/Desktop/TradingIndicator-Intel-Installer"
       "$HOME/Desktop/TradingIndicator-Finalisation-Tools")
echo 'Only these original-Mac folders will be permanently removed:'
printf '  %s\n' "${paths[@]}"
echo 'Intel data, USB contents, Desktop research backup and other applications are not targets.'
if [ "${1:-}" != --apply ]; then
    echo 'Read-only plan complete. Use --apply only after Intel operation and research are verified.'; exit 0
fi
record="$HOME/Desktop/TradingIndicator-Retirement-Record"
mkdir -p "$record"
chmod 700 "$record"
# Reuse the verified backup from a prior stopped attempt; never overwrite it.
if [ ! -e "$record/original-source.bundle" ]; then
    git -C "$project" bundle create "$record/original-source.bundle" --all
fi
git -C "$project" bundle verify "$record/original-source.bundle" > "$record/bundle-verification.log" 2>&1
saved_head=$(git -C "$project" bundle list-heads "$record/original-source.bundle" HEAD | awk '{print $1}')
if [ "$saved_head" != "$(git -C "$project" rev-parse HEAD)" ]; then
    echo 'STOP: original HEAD changed since the backup. Retain both copies for review.'; exit 1
fi
git -C "$project" diff --binary HEAD > "$record/original-local-changes.patch"
"$project/.venv-build/bin/python" - "$project" "$record" <<'BACKUPPY'
import hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
project,record=map(Path,sys.argv[1:])
root=project.resolve()
prefix='.migration-file-snapshots/88858e464eeb46e29351305efa735870/'
allowed={prefix+name for name in ('accounts/users.json','config/feature_runtime.json',
    'config/runtime_policy.json','config/symbols.json','config/ui_config.json',
    'state/daily_refresh.json','state/runner.json')}
allowed.add('Section_1_Global_Core/memory_storage/Storage/features.db.compaction.json')
names=[os.fsdecode(n) for n in subprocess.check_output(
    ['git','-C',str(project),'ls-files','--others','--exclude-standard','-z']).split(b'\0') if n]
(record/'untracked-files.txt').write_text(''.join(n+'\n' for n in names))
unknown=set(names)-allowed
if unknown:raise SystemExit('STOP: new unreviewed files need preservation: '+repr(sorted(unknown)))
# Validate all sources before copying any file. Only the eight reviewed small
# metadata files are admitted; database payloads never enter the recovery record.
for name in names:
    source=project/name
    if source.is_symlink() or not source.resolve().is_relative_to(root) or not source.is_file():
        raise SystemExit('STOP: unsafe source path: '+name)
if sum((project/n).stat().st_size for n in names)>64*1024**2:
    raise SystemExit('STOP: metadata exceeds 64 MiB; review before copying.')
backup=record/'preserved-untracked'
if backup.is_symlink():raise SystemExit('STOP: metadata backup folder is a symbolic link.')
manifest=[]
for name in names:
    source=project/name;target=backup/name
    ancestor=target.parent
    while not ancestor.exists() and not ancestor.is_symlink():ancestor=ancestor.parent
    if target.is_symlink() or not ancestor.resolve().is_relative_to(record.resolve()):
        raise SystemExit('STOP: unsafe backup path.')
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(source,target)
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:
        raise SystemExit('STOP: metadata copy verification failed: '+name)
    manifest.append({'path':name,'sha256':digest,'bytes':target.stat().st_size})
(record/'preserved-untracked-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(f'Preserved and SHA-256 verified {len(manifest)} reviewed metadata files. Source Git backup verified.')
BACKUPPY
for label in com.tradingindicator.liverunner com.tradingindicator.liquidity com.tradingindicator.chart com.scalp.liverunner; do
    launchctl disable "gui/$(id -u)/$label"
    agent="$HOME/Library/LaunchAgents/$label.plist"
    if [ -f "$agent" ]; then cp -p "$agent" "$record/"; rm "$agent"; fi
done
date > "$record/retirement.txt"
printf 'Retired original folders:\n%s\n' "${paths[@]}" >> "$record/retirement.txt"
for path in "${paths[@]}"; do
    echo "Removing $path"
    /bin/rm -rf -- "$path"
done
echo "Original app data and migration snapshots removed. Source recovery record: $record"
df -h "$HOME"
