# Live-first spare-time feature replay

Intel installer 0.6.4 keeps normal download, recent-feature, classification and
decision turns first. After a normal cycle, the same runner refills otherwise
spare time with chronological feature replay rather than immediately polling
again. It uses the existing persisted pair rotation and checkpoint transactions.

Each refill lasts up to ten seconds before returning to the full pipeline.
Before each historical batch it services recent feature work. Recent recovery
continues in batches of up to half a second until no recent work advances, then
history uses the remaining refill. Both counters are logged; neither path can
extend the ten-second cooperative refill deadline. Batches use the configured feature row limit and
at most one second of the configured feature time budget. The final batch is
shortened before the earliest active candle close, with a one-second margin.
The first two seconds after a close are reserved for normal ingestion.
Deadlines are cooperative: a single calculation or database commit can overrun.

Successful refill skips the ordinary idle sleep. Empty refill retains normal
polling to avoid a busy loop. Shutdown is checked between batches and the pair
cursor is saved after refill. No new writer process, formula changes, checkpoint
reset, database copy or deletion is introduced. The backend's existing live price
and provisional indicator paths are unchanged; this does not promise current
stateful indicators for pairs whose historical feature replay is incomplete.

Tests cover refill, live-work preemption, no-progress exit, shutdown and candle
boundaries, alongside existing pipeline ordering and feature runtime tests.
Real throughput and UI responsiveness still need observation on the Intel Mac.
Pulling the source checkout alone does not update the installed application;
install the matching native Intel package.

## Git-based installed-app update

After pulling `feat/usb-migration`, run
`bash Section_14_Operations/updates/update-intel.command` on Intel macOS.
The updater fetches the installer distribution into a separate cache, requires
the version and native build source pinned in `updates/intel-release.txt`, and
checks the smoke result, architecture, absence of data payload and SHA-256.
Unpublished or invalid releases leave the current service running. `--check`
performs only download/verification without stopping workers or installing.

Installation requests the Mac administrator password through `sudo`, unloads the
existing supervisor, waits for its workers to stop, installs the verified package,
then registers login startup and opens the app. A worker that does not stop blocks
replacement. The updater never removes profile databases, research or checkpoints.
Download and release-gate tests use fake macOS commands; actual installation and
post-update responsiveness must still be checked on the Intel machine.

The Intel update gate also requires Python 3.14.4 and the deployed formula
fingerprint. A build with a different fingerprint must not replace an active
profile without a separate compatibility review.
