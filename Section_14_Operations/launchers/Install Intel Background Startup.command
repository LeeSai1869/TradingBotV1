#!/bin/bash
# Install the bundled application's verified-profile login supervisor.
set -eu
app_executable='/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator'
profile="$HOME/TradingIndicatorData"
service="gui/$(id -u)/com.tradingindicator.portable"
agent="$HOME/Library/LaunchAgents/com.tradingindicator.portable.plist"

if [ ! -x "$app_executable" ]; then
    echo 'TradingIndicator.app is not installed in /Applications.'
    exit 1
fi
mkdir -p "$profile/logs"
report="$profile/logs/startup-install.log"
exec > >(tee -a "$report") 2>&1
date
echo 'Installing startup for the Intel data profile. No databases are removed.'

# The installed CLI takes the application lock. Do not invoke it against a
# supervisor already holding that lock, or stop healthy workers to reinstall.
if launchctl print "$service" >/dev/null 2>&1; then
    launchctl enable "$service"
    echo 'Service is already registered; preserving the running workers.'
else
    if ! "$app_executable" --data-dir "$profile" --enable-login --no-browser; then
        echo "Startup installation failed. See $report"
        echo 'Existing data is retained. Do not start a second runner from the source checkout.'
        exit 1
    fi
fi
/usr/bin/plutil -lint "$agent"
launchctl print "$service"
echo
echo 'Startup service registered. Login after a restart still needs verification.'
echo 'In System Settings > General > Login Items & Extensions, check Allow in Background.'
echo 'Allow TradingIndicator (or the entry matching its executable/developer).'
echo "Installation report: $report"
open 'x-apple.systempreferences:com.apple.LoginItems-Settings.extension' || true
