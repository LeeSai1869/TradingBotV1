# Intel handover and unattended operation (0.6.0)

The baseline must already have passed `raw_verify.verify`: every reconstructed
chunk matches its authenticated source hash and SQLite `quick_check` passed.
Updating the app never deletes that baseline, archives, snapshots or originals.

## Final transfer

1. Install the 0.6.0 Intel package on the destination; close the old holding
   window first. It remains on hold after the update. No baseline reimport or
   repeated overnight baseline `quick_check` is required.
2. Update the small `dist/usb-finalisation-tools` Git branch on the original.
   The USB must contain `TradingIndicator-Finalisation/baseline-verified.json`.
3. On the original, run the updated helper:

   ```sh
   cd "$HOME/Scalp Indicator V1" &&
   .venv-build/bin/python "$HOME/Desktop/TradingIndicator-Finalisation-Tools/TradingIndicator-USB-Sender.pyz" raw final-export --source "$PWD" --usb /Volumes/ESD-USB --pause-services
   ```

   This authenticates the baseline report, disables login restart of known
   original backend agents (including unloaded legacy entries), stops the three
   loaded current agents, recovers/checkpoints SQLite,
   takes fresh APFS clones and leaves the original agents OFF. A fresh scan
   compares those frozen files with the verified baseline. Only changed binary
   blocks are AES-GCM encrypted onto USB, with authenticated full-file hashes.
   Source size/mtime and open database handles are checked before authorization.
   The old preliminary plan is never used as a final snapshot.

   Export progress is bytes scanned and bytes changed. Packet plaintext is
   bounded to 64 MiB in memory; existing USB files are retained. An interrupted
   export can repeat the same command to reuse its frozen session and packets.
   Insufficient space fails without deleting anything or starting Intel workers.

4. Safely eject USB, connect it to Intel and select **Import final changes
   (workers OFF)**. Use the original transfer password or archived TI recovery
   code. Baseline files are independently APFS-cloned before applying changes.
   Final files are fully hashed against the authenticated stopped-source
   snapshot. Completed file checks are checkpointed for retry. SQLite schemas
   are read-only checked; the earlier baseline `quick_check` is retained as its
   own evidence. This is not a claim that an additional full SQLite integrity
   scan was performed on the updated databases.
5. Return USB to original and run:

   ```sh
   .venv-build/bin/python "$HOME/Desktop/TradingIndicator-Finalisation-Tools/TradingIndicator-USB-Sender.pyz" raw final-authorize --usb /Volumes/ESD-USB
   ```

   This authenticates the Intel receipt and checks the original remains
   stopped and unchanged. It permanently records the producer decision before
   writing an authorization tied to that exact Intel profile and manifest.
6. Return USB to Intel, select **Activate Intel with source authorization**.
   Independently verified candidate files are deployed, any initial defaults
   retained, and the matching-build feature-checkpoint guard runs. Only then
   is the migration hold completed. Original databases, baseline and archives
   are retained. A login agent and single background supervisor are enabled.

Before authorization, `raw final-restore` restores the original agents and
aborts that handover. A subsequent final export makes a fresh snapshot.
After authorization, automatic source restoration is refused to avoid two
producers. Do not manually restart original services.

## Everyday operation

The per-user `com.tradingindicator.portable` LaunchAgent starts one supervisor
at login. It uses the exact data profile and bundled executable, with no Python
installation or terminal required. Closing the chart does not stop the runner.
Opening the app again opens its existing chart. Failed workers restart with
bounded exponential backoff; their healthy peers remain running. The supervisor
itself has launchd restart throttling. Individual worker locks reject duplicates.
Obsolete migration row tracking is disabled only on the active Intel copy;
every journal row and all original/baseline files remain retained.

The running supervisor prevents idle system sleep while allowing the display to
sleep. Closing the lid normally suspends macOS; work resumes after wake. A full
shutdown stops work and login starts it again. This is user-login startup, not a
system daemon running before login/FileVault unlock. Keep mains power connected
for continuous unattended calculation. All existing symbol/timeframe enable and
pause choices are preserved. More available CPU does not make feature backlogs
vanish immediately or remove SQLite single-writer limits.

Read-only diagnostics on Intel:

```sh
/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator --status
```

This reports supervisor processes, HTTP availability, each active pair's latest
stored candle and full feature checkpoint, and outstanding targeted repairs.
It performs indexed reads, not huge row counts. Compare successive outputs
and exchange times before claiming that downloads/replays have caught up.
Logs are in `~/TradingIndicatorData/logs/{supervisor,runner,backend,liquidity}.log`.
Login setup errors are in `logs/login-setup.log`; recovery command:

```sh
/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator --enable-login --no-browser
```

## Intel startup and storage update (0.6.1)

Audit databases resolve to the profile's `storage` folder, audit logs to
`logs/audit`, and known-gap configuration to `config/known_gaps.json`.
The app bundle is never the writable audit location. Before starting the macOS
runner, an independent APFS clone prepares the existing legacy replay backup.
Any unrecognized previous backup, including an interrupted full SQLite copy,
is renamed and retained, not deleted. A small fingerprint record lets subsequent
starts reuse the clone without another full copy or full table scan.

Normal macOS app opening now uses a screen-sized native WebKit chart window
without a browser URL bar or filesystem path in its title. Its background
supervisor still owns workers; closing this chart window leaves them running.
Version 0.6.2 keeps every toolbar control on one line. Compact buttons, labels,
and gaps shrink responsively to fit the window. Chart text, menus and settings
dialogs retain their normal size.

To inspect storage without changing any database:

```sh
/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator --storage-status
```

The inventory distinguishes encrypted archives, retained baseline, live data,
and legacy backups. It deduplicates hard links and warns that APFS clones share
blocks, so summed file sizes are not physical disk usage.

After activation, the following narrowly scoped cleanup requires the original
transfer password or recovery code. It authenticates the activation, manifests,
receipts and baseline health report, requires the retained baseline files to be
unchanged, and deletes only the redundant encrypted `.tiu` archive packets.
It retains active databases, reconstructed baseline files, manifests, receipts,
recovery envelopes, old backups, configuration and all original-laptop files.

```sh
/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator --clean-transfer-archives
```

Cleanup is resumable if interrupted. It does not erase an entire directory or
follow symlinks, and it refuses altered or multiply linked transport files.
Any later removal of retained baseline or old backups needs a separate review
of active operation and the storage inventory; it is never part of this command.

If the inventory shows a large previous legacy backup, this separate command
removes only the previous backup recorded and quarantined by 0.6.1. It requires
the same authentication and an intact current feature snapshot and baseline:

```sh
/Applications/TradingIndicator.app/Contents/MacOS/TradingIndicator --clean-old-feature-backup
```

It never removes the new APFS snapshot or the baseline. Other unrecognized
backup files are retained for explicit inventory review.

Before original cleanup, verify live prices, feature checkpoint progression,
account/drawing visibility, normal relaunch, logout/login, and sleep/wake on the
real Intel machine. Browser-local settings and machine-bound notification
permissions require separate checks; they are not proved by SQLite transfer.
Do not delete retained data based only on an installer or fixture test passing.
