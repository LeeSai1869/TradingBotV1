# Direct database-file USB transport (0.5)

The row exporter is superseded for this migration. `raw` commands do not iterate
or serialize database rows, decompress feature dictionaries, convert schemas or
calculate indicators. They stream frozen file bytes through AES-GCM and SHA-256.
Encryption changes the transport representation only; the receiver reconstructs
and rereads the exact original snapshot bytes before acknowledging each chunk.

## Preparation on the original Mac

`TradingIndicator-USB-Sender.pyz raw probe --source PROJECT` first tests native
APFS `clonefile` on small temporary files. Those temporary test files alone are
removed. Source databases and previous converted transfer files are untouched.

`raw snapshot --source PROJECT --pause-services` creates a separate private
`~/.tradingbot/migrations/raw-sender.json` session and a private snapshot below
`PROJECT/.migration-file-snapshots/UUID`. A private 12+ character password is
required before pausing anything. Three known agents are considered:
com.tradingindicator.liverunner, com.tradingindicator.liquidity and
com.tradingindicator.chart. Only agents that were loaded are restored. The
inactive legacy com.scalp.liverunner agent is not started.

Preparation validates the saved LaunchAgent plist labels, records recovery
information before stopping services, waits for other database handles to close,
opens the original databases with SQLite in existing-file read/write mode so
normal hot-journal recovery can occur, checkpoints WAL, and holds EXCLUSIVE
transactions across all databases. It then clones the database files and mapped
account/configuration files. No full-file-copy fallback is permitted. A remaining
reader/writer, busy WAL, clone error or inadequate free space aborts preparation.
The original services are restored in `finally`, including on ordinary errors or
Ctrl+C. A process kill/power loss needs `raw restore-services` after reboot/review;
it uses the saved list and does not start agents that were originally inactive.
Actual pause duration is reported; it is not promised to be a fixed number of
seconds. Source SQLite recovery/checkpointing may write journal metadata but does
not perform a row export or new feature computation.

## Space and consistency

APFS clones initially share extents with their source. They are not zero-cost
forever: later source overwrites retain older blocks for the snapshot. 20 GB of
free source space is required before preparation and every export chunk. Check
`raw status` during USB shuttling; the export process is not a permanent free-space
monitor while stopped. Do not VACUUM, compact, restore, upgrade formulas or rebuild
large source files during migration. No original data or snapshot is deleted by
these commands. A future final handover must reconcile changes made after capture.

The original laptop resumes after preparation and stays the sole producer. The
Intel installation remains held. A baseline at one common quiescent point is not
proof it includes subsequent source activity. Final data integrity, formula,
configuration, browser preferences and ownership handover checks remain mandatory.
Machine-bound push registrations/public origin need separate destination setup.

## USB rotation and receiving

`raw export --usb /Volumes/ESD-USB --batch-gb 28` streams 256 MiB encrypted chunks
with 1 MiB working buffers directly from the frozen files. There is no source-side
full temporary export or row conversion. A 2 GB USB reserve also applies. Progress
shows batch bytes, cumulative session bytes and measured average MB/s. Capacity
or baseline completion seals the batch; there is no diagnostic time limit.
`raw queue --usb OTHER_DRIVE --batch-gb 55` can create a second outstanding batch.
At most two batches may remain unacknowledged. One sender operates at a time.
Resume unfinished work with `raw export` on its original USB, not `snapshot`.

The updated Intel app recognizes TradingIndicator-RawTransfer/current.json.
It verifies the signed manifest, archives/authenticates encrypted chunks, writes
original file bytes into a separate raw-migrations/UUID/parts directory, rereads
and verifies the written bytes, then commits a resumable chunk ledger. It exposes
only whole completed files under that session's stage directory. Converted
migration directories are neither reused nor overwritten. Import batches in order.
Wrong passwords, changed catalogs, corrupted chunks or offset gaps fail closed.
The target needs roughly twice the full file size plus 20 GB, because both the
reconstructed files and encrypted archive are retained. The source clone is never
used as a full physical scratch copy or uploaded to Git.

`raw ack --usb DRIVE` requires REUSE and a signed exact archived-and-imported
receipt before clearing only the named raw transport chunks. Receiver archives,
source databases, frozen snapshots, converted batches and unrelated USB files
remain. It does not acknowledge or remove old row-export packets.

Inspection uses the existing chart and read-only SQLite handles. Only completed
raw files are visible; no background collector, alert delivery or calculation
worker starts. Partial feature/decision files are not opened or reconstructed.
Nothing in this release activates the destination automatically.

## Verification

Tests cover exact BLOB/generated-column database bytes, live-source changes after
snapshot capture, WAL checkpoint consistency, the actual SQLITE_READONLY_ROLLBACK
failure and normal SQLite recovery, two-drive ordered import, wrong passwords,
corruption and retry, changed snapshots, and service restoration on failure.
The native Intel frozen smoke tests APFS clone independence and a full encrypted
raw roundtrip without launching production agents. General public installer
signing/notarization and final migration activation remain separate release gates.

## Receiver authentication recovery (0.5.1)

After the source has verified the USB manifest with its saved session key,
`raw unlock --usb DRIVE` can issue a private `TI-` recovery code for that existing
session. This command reads the sender state atomically and may run while the
other USB exports. It writes only a small session-local unlock.json file, after
checking the USB session identity and manifest MAC. It does not copy database
bytes again, reset the session, change the original password, or expose a plaintext
session key on the USB. AES-GCM wraps the key under a scrypt-derived key from a
cryptographically random 20-character unambiguous ASCII code (about 99 bits).
The code is printed in the original Mac's terminal only. Do not paste it into chat.
A person with both the code and the recovery file can unlock this session; keep
both access and screenshots private. Regenerating the USB wrapper is not revocation
of an older wrapper/code pair that somebody retained.

Install 0.5.1 on the Intel receiver before using this code. The import dialog accepts
the original raw password or TI recovery code. Recovery code case, spaces and
hyphens are normalized; original passwords are not silently normalized or changed.
The recovered key must still authenticate the original manifest and each encrypted
chunk. Wrong codes, changed session identities and damaged recovery files fail
before import. The receipts remain signed with the original session key, so the
source's existing raw acknowledgement command continues to work.

## Finalisation preflight (0.5.2)

This build adds baseline verification and change-size planning. It does not yet
apply binary deltas, authorize a producer handover, activate the Intel workers or
remove the source. Do not remove migration-pending.json manually.

On the Intel Mac, finish importing the signed baseline-complete batch first.
Verify imported baseline authenticates every archived manifest with the existing
password/recovery code, checks contiguous source chunk/file coverage, rereads the
reconstructed bytes against the authenticated source SHA-256 values, and runs
read-only SQLite quick_check on each completed database. JSON configuration files
are checked without reporting credentials. It produces a signed baseline report
with file hashes, sizes and integrity status. This is a full data read and may
take time; the GUI stays responsive and workers remain off. It does not rescan
the retained encrypted archive or certify strategy profitability/logic.
Copy verification report to USB writes only that signed report under
TradingIndicator-Finalisation/baseline-verified.json for source-side review.
No password, recovery code or plaintext session key is in the report.

On the original Mac, `raw final-plan --source PROJECT --pause-services` captures a
fresh APFS clone using the same controlled short service pause/restoration as the
baseline snapshot. Services resume before scanning. The new clone lives in the
private migrations directory outside the source repository. It then compares
64 KiB file blocks against the original immutable baseline, recording changed
byte ranges and full before/after file hashes. It does not serialize rows,
recalculate features, overwrite live databases, or leave the source paused during
the scan. It scans both file versions, which can involve close to 1 TB of local
reads for this dataset. Progress reports scanned and changed GB. A completed plan
is reused rather than recaptured silently; its capture timestamp is reported.
An interrupted scan can be rerun using the same frozen planning clone; previous
partial plan files are retained. `raw final-plan-status` reports its status.
The original baseline snapshot, live data, previous batches and Intel archives
are preserved. Source free-space checks remain in force.

This estimate is preliminary because the original runner keeps operating.
A later coordinated final freeze, changed-byte transfer, final source/receiver
hash and compatibility checks, machine-specific notification/network setup and
one-producer activation are still required. The report explicitly keeps
activation_allowed false and final_freeze_required true. Do not infer activation
permission merely from full baseline byte counts or a successful plan.
