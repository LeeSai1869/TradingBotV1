# Encrypted USB staging — version 0.4

This release stages the large databases while the original app keeps running.
It does NOT activate a receiver, stop source services, delete original rows,
restore non-database configuration, or declare a final cross-database snapshot.
The receiving profile remains in migration holding mode even after baseline
completion. Final configuration/account-file transfer, sequence high-water marks,
integrity/compatibility validation and coordinated ownership handover remain a
separate, mandatory phase. Never remove the holding marker manually.

## Protection and limits

- Source setup is explicit (`start --enable-change-tracking`). It adds bounded
  `__ti_usb_` metadata tables and triggers to each selected source database; it
  does not change existing business rows or the database journal mode.
- Bounded source reads finish before USB writes. There is no hours-long source
  backup/read transaction and no full 210–217 GB temporary local copy.
- BEFORE triggers capture unique-conflict identities as well as normal
  insert/update/delete events. This covers SQLite REPLACE's implicit deletions
  even with recursive_triggers disabled. The actual source tables were checked:
  rowid tables, two WITHOUT ROWID BLOB/text dictionary keys and generated columns.
- Generated columns are omitted from writable records and reconstructed by the
  original SQLite table definition. Raw dictionary/compressed BLOBs retain bytes.
- Manual VACUUM, compaction, schema changes, source code/input upgrades and
  database restores must wait until migration finishes. Schema cookies and
  capture checks invalidate staging rather than silently overlooking such work.
- Per-database capture is capped at 10 million pending identities. Overflow marks
  migration invalid without deliberately failing the original app's writes.
  Return/import batches promptly; do not leave capture unattended indefinitely.
- A batch is capped at 50 decimal GB, free USB space less an 8 GB reserve, or one
  hour by default. Capture pressure can seal a smaller batch. Compression and
  database representation make the final number of trips unknown.
- Packets are compressed and AES-256-GCM authenticated/encrypted. The transfer
  password is derived with scrypt and is never placed on the USB or in Git.
  Do not send that password in chat. A strong memorable transfer password is
  separate from the application account. Sender state is private mode 0600.
- Source read records have an 8 MiB SQLite length limit, four rows per page;
  oversize records pause migration instead of attempting an unbounded allocation.
  Encrypted packets have a 128 MiB hard maximum. Normal payload is 32 MiB plain.
- The receiver verifies a password-authenticated manifest and file checksums,
  preserves encrypted packets in a local archive, authenticates before parsing
  records and stages rows in a separate session directory. Received packet
  receipts commit atomically with their rows using local rollback-journal DBs.
  Retries skip identical committed packets; changed/missing/out-of-order packets
  are rejected. Neither a receipt nor baseline completion permits activation.
- USB reuse requires an exact authenticated archived-and-imported receipt plus
  explicit REUSE confirmation. Only the listed new USB transport copies are
  cleared; originals, receiver archives, unrelated USB files and installer files
  remain. Interrupted transport cleanup can resume. Nothing deletes source data.

## Operator sequence

1. Update the Intel receiver to 0.4 and verify Import USB batch appears in its
   holding window. Close that holding window before installing an update; the
   marker/profile is retained. The original laptop keeps running throughout.
2. On the ORIGINAL Mac only, use its existing `.venv-build` Python to run the
   checksum-verified `TradingIndicator-USB-Sender.pyz`. Choose the mounted USB
   itself. The new Intel Mac needs no Python, Node, Rust or Tauri installation.
3. Start once, creating and remembering a private 12+ character transfer password:
   `python TradingIndicator-USB-Sender.pyz start --source PROJECT --enable-change-tracking`
4. Wait for Batch ready, then safely eject. On the Intel Mac select Import USB
   batch, choose the USB drive and enter that same transfer password. Wait for
   the verified archive/import confirmation, then safely eject again.
5. Back on the original Mac run `python TradingIndicator-USB-Sender.pyz next`.
   Choose the USB and type REUSE only after its receipt has been verified by the
   tool. It creates the next batch. Original source data is never cleared.
6. `python TradingIndicator-USB-Sender.pyz status` shows capture queue/limits and
   free source space without starting another export. Only one sender may run.
7. If any error appears, keep the original app/data and the current USB files.
   Do not start a new session, delete capture tables, compact/reset databases,
   or activate the destination. Resume uses the private saved source state.

The first batch contains schema metadata and baseline data. Later batches drain
captured changes before continuing the baseline. Staging intentionally mixes
observation times while the source is live; complete current consistency requires
final reconciliation after a coordinated source quiesce. No final activation
button is provided in this release.

## Verification

Fixture tests cover generated columns, raw BLOB dictionary keys, normal and
WITHOUT ROWID layouts, inserts/updates/deletes/REPLACE/rowid moves, capture overflow,
old receipt versus later updates, schema/VACUUM invalidation, short read-lock
lifetimes, wrong passwords, damaged encrypted packets, multi-batch convergence,
repeat-safe archive/receipts and preservation of originals/unrelated USB files.
Native Intel frozen smoke additionally runs an encrypted staging round-trip.
A synthetic 5,000-row local write fixture observed about 0.025 ms additional work
per insert with capture; this is not a production throughput or energy guarantee.

## Two-USB rotation (0.4)

`queue --usb /Volumes/ESD-USB --batch-gb 28` retains the previous sealed batch
without requiring its receipt and starts/resumes batch 2 on the other drive.
At most two batches may be outstanding. The receiver must import them in order.
`ack --usb ORIGINAL_DRIVE` verifies the oldest receipt and, after explicit REUSE,
clears only that acknowledged batch's transport packets. It does not disturb an
in-progress or sealed second batch. Once the oldest has been acknowledged,
`queue` can retain the second and prepare the next batch on the returned drive.
Use `queue` to resume an unfinished second batch; never start a new session.
The sender defaults to a 24-hour time ceiling and a 2 GB USB reserve; source
space protection remains 8 GB. Capture pressure may still seal a smaller batch.
28 GB is a target cap, not a guarantee when time/capture/space limits intervene.

The Intel holding window offers Inspect imported chart (workers OFF). It launches
the existing chart in a separate local process, forces SQLite connections to
read-only, refuses all POST actions and all non-allowlisted APIs, and never starts
alert/push/live/download/calculation workers. Only received data is visible;
missing features are not recomputed. Configuration/account migration and final
cross-database reconciliation are still mandatory before production activation.
Source processing continues normally. Closing the holding window ends inspection.
