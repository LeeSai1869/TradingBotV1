#!/bin/bash
# One Git-based update for the installed Intel app; no data migration.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
if [ "${1:-}" != --check ] && [ -f "$here/code-update-manifest.json" ]; then
    exec /usr/bin/python3 "$here/apply_code_update.py"
fi
read -r expected_version expected_source < "$here/intel-release.txt"
app='/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator'
service="gui/$(id -u)/com.tradingindicator.portable"
profile="$HOME/TradingIndicatorData"
cache="$HOME/Library/Caches/TradingIndicator-Distribution"
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != x86_64 ]; then
    echo 'This updater requires Intel macOS.'; exit 1
fi
if [ "${1:-}" != --check ] && [ ! -x "$app" ]; then echo 'Installed TradingIndicator.app not found.'; exit 1; fi
mkdir -p "$(dirname "$cache")"
if [ ! -e "$cache" ]; then
    git -c http.version=HTTP/1.1 clone --depth 1 --single-branch \
        --filter=blob:none --no-checkout --branch dist/intel-macos-preview \
        https://github.com/LeeSai1869/TradingBotV1.git "$cache"
else
    git -C "$cache" -c http.version=HTTP/1.1 fetch --depth 1 origin \
        +refs/heads/dist/intel-macos-preview:refs/remotes/origin/dist/intel-macos-preview
fi
release=$(git -C "$cache" rev-parse refs/remotes/origin/dist/intel-macos-preview)
staging=$(mktemp -d /tmp/tradingindicator-update.XXXXXX)
trap 'rm -rf "$staging"' EXIT
name=TradingIndicator-Intel-macOS.pkg
git -C "$cache" show "$release:$name.json" > "$staging/metadata.json"
field() { plutil -extract "$1" raw -o - "$staging/metadata.json"; }
if [ "$(field version)" != "$expected_version" ] || \
   [ "$(field frozen_smoke.source_revision)" != "$expected_source" ]; then
    echo "Update $expected_version has not been published yet. Current app and workers left running."
    echo 'Run this same update command again after the build is published.'
    exit 2
fi
if [ "$(field architecture)" != x86_64 ] || [ "$(field frozen_smoke.status)" != PASS ] || \
   [ "$(field data_included)" != false ] || \
   [ "$(field frozen_smoke.build_python)" != 3.14.4 ] || \
   [ "$(field frozen_smoke.formula_signature)" != 87bb82e9b2a7c3e6b8ddcba6fd532165d164ccced7e61df6d8d75b0699eadbab ]; then
    echo 'Installer validation failed. Current app left running.'; exit 1
fi
git -C "$cache" show "$release:$name" > "$staging/$name"
actual=$(shasum -a 256 "$staging/$name"); actual=${actual%% *}
if [ "$actual" != "$(field sha256)" ]; then
    echo 'Installer checksum failed. Current app left running.'; exit 1
fi
echo "Verified Intel update $expected_version. Your databases and research are retained."
if [ "${1:-}" = --check ]; then exit 0; fi
# Authenticate before stopping any service. No passwords are stored.
sudo -v
was_loaded=false
if launchctl print "$service" >/dev/null 2>&1; then
    was_loaded=true
    launchctl bootout "$service"
fi
# launchd stops the supervisor; its shutdown handler stops the three workers.
# Refuse replacement if a producer remains rather than installing over it.
for attempt in {1..50}; do
    writers=$(ps -axo command= | awk -v app="$app" \
        'index($0,app " ")==1 && ($0 ~ / --worker / || $0 ~ / --no-browser/) {print}')
    if [ -z "$writers" ]; then break; fi
    sleep 1
done
if [ -n "$writers" ]; then
    echo 'A background process is still active. App replacement cancelled; no data removed.'
    if $was_loaded; then launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.tradingindicator.portable.plist" || true; fi
    exit 1
fi
# Close native chart clients only after the producers have stopped.
ps -axo pid=,command= | awk -v app="$app" '$2==app && NF==2 {print $1}' | \
    while read -r pid; do kill -TERM "$pid" 2>/dev/null || true; done
if ! sudo /usr/sbin/installer -pkg "$staging/$name" -target /; then
    echo 'Installer failed. Retained data is untouched; see the installer output.'
    if $was_loaded; then launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.tradingindicator.portable.plist" || true; fi
    exit 1
fi
installed=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' /Applications/TradingIndicator.app/Contents/Info.plist)
if [ "$installed" != "$expected_version" ]; then
    echo 'Installed version does not match the requested update; automatic start withheld.'; exit 1
fi
"$app" --data-dir "$profile" --enable-login --no-browser
open /Applications/TradingIndicator.app
echo "Installed $installed and registered background startup. Data and checkpoints retained."
