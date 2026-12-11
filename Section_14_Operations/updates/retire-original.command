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
if [ -e "$record/original-source.bundle" ]; then
    echo 'STOP: a retirement source backup already exists. Review it before retrying.'; exit 1
fi
# Preserve source history and tracked local edits, without copying databases.
git -C "$project" bundle create "$record/original-source.bundle" --all
git -C "$project" bundle verify "$record/original-source.bundle"
git -C "$project" diff --binary HEAD > "$record/original-local-changes.patch"
git -C "$project" ls-files --others --exclude-standard > "$record/untracked-files.txt"
if [ -s "$record/untracked-files.txt" ]; then
    echo "STOP: additional untracked files need preservation. See $record/untracked-files.txt"
    exit 1
fi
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
