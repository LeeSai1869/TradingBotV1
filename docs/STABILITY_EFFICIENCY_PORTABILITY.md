# Stability, efficiency and portability implementation

Targets: Intel macOS and Windows x64. A platform-neutral data profile is shared
across separately built native applications. A macOS executable cannot run on
Windows. Native release validation is required on both targets before claiming
migration readiness. Current Linux checks are development evidence only.

## Delivery rules

Use small cherry-pickable changes, preserving local UI edits in a local commit
before installation. Never reset/stash away user edits, delete stored history,
start a full replay merely to fix presentation, or change expected numerical
results without explaining the intended difference. Record the Mac's commit and
local patch inventory before adopting it as the production baseline. Separate
application source, portable memory, host services/credentials, and generated
reports. Existing source-path installations keep working while profile use is
opt-in. Migrations must retain a verified source copy and never overwrite an
existing target profile.

No formula, renderer or chart layout changes are part of the foundation patch.
Foundation verification is a named subset; it does not certify the full suite.

## 1. Reproducible foundation — implemented

- `packaging/requirements/development.txt` declares runtime and verification
  dependencies; standalone dependencies remain separate.
- `python packaging/verify_foundation.py --report /tmp/foundation.json` uses a
  fresh initialized profile/home, records platform/timings and nonzero failures,
  checks boundaries, OS lock exclusion, relocatable launchers, profile smoke,
  paper ledger/shared wallet, profile inventory and drawing interactions.
- Shared ledger fixtures live in a neutral module, so both top-level discovery
  and package invocation work without importing another TestCase collection.
- An explicitly selected `TRADINGBOT_DATA_DIR` places the paper ledger at
  `accounts/paper-bot.sqlite3`. Legacy default and explicit `--db` remain valid.
  This does NOT copy an existing legacy ledger: import it with SQLite backup
  while its workers are stopped before switching profiles.
- `python packaging/profile_audit.py --profile PATH` inspects known profile
  configuration and database metadata read-only. Reports absolute path fields,
  invalid metadata/databases, WAL sidecars and host-specific configuration, without
  exposing configuration values. No candle scans, hashing of huge databases,
  downloads or calculations. `--deep` explicitly opts into SQLite quick_check.
- A native CI foundation matrix targets Windows x64 and Intel macOS, plus Linux.
  Workflow availability and actual results must be checked; it is not a substitute
  for native frozen application tests.

Reviewed boundary exception: the paper CLI may use Core's `paths.data_path` only
for profile location. This grants no private market-storage access.

## 2. Baseline and correctness — next

Pin production revision and local edits; record Python/Node/dependency versions,
profile and effective configuration. Reproduce each reported failure using that
baseline and fresh profiles. Repair fixtures separately from production behavior.
The existing event-pipeline policy-lock integration, export-column and profile
snapshot failures remain outside the foundation subset and must be resolved in
this phase, not silently marked passing.

Define one continuity contract: independent latest quote stays visible; only
contiguous identity-validated candles enter rendered history. Server classifies
storage readiness; browser independently rejects stale/wrong/gapped candidates.
Use actual candle close/open timestamps, including monthly boundaries. Keep
same-open-time tick replacements and monotonic forward progression. Validate
server, cache, delayed stored refresh and chart switching together.

Define field-level feature validity: unavailable warm-up is distinct from invalid
numbers; dependent repairs cannot invalidate unaffected DI/RSI/EMA inputs or be
marked complete prematurely. Check fresh-vs-replayed parity for unchanged fields,
explicit approved differences for corrected formulas, and no future-data leakage.

Centralize origin ownership without adding a public-access/provider import cycle.
Keep conflicting configuration fail-closed, expose an actionable migration status,
and isolate every origin source in tests.

Acceptance: pinned full numerical/storage/decision/alert suites pass, exported
contracts agree, repaired fields contain no invalid public values, and browser
crosshair, live close, gap recovery, date navigation, drawings, analyzer controls,
alerts and saved workspace behavior all pass regression checks.

## 3. Resource budgets — measurement tool implemented, optimizations pending

`python packaging/measure_processes.py --pid PID --children --seconds 30 --report
/path/to/idle.json` records process CPU time and sampled RSS on both targets.
Replace PID with the app/backend/runner PID and keep the same scenario for before
and after. No command lines, credentials, account data or market records are read.
It runs only when invoked. A missing/reused root PID produces an explicit partial
status, not a successful benchmark. Its output contains limitations and must not
be presented as a battery-life measurement.


Benchmark fixed scenarios on the same machine/profile: idle foreground, idle
background, one live chart, several windows, repeated symbol/timeframe switches,
one newly closed candle, and historical repair concurrent with live operation.
Measure per-process CPU time, RSS/peak RSS, requests/second, bytes/response,
repaint count, database lock wait, checkpoint throughput and closed-candle
availability p50/p95. Record cold and warm results separately. On macOS use energy
measurement tools; CPU percentages alone are not watt-hours or battery-life proof.

Then deduplicate in-flight pair/timeframe reads, bound caches by bytes as well as
entries, reuse historical calculation checkpoints, avoid rendering unchanged
packets, and adapt background UI polling. Do not throttle runner/alert delivery
because the chart is hidden. Avoid a per-browser-window full-history calculation
or multiple account workers. Protect current-candle work with bounded historical
turns instead of pausing all repairs.

Acceptance: agreed scenario budgets from measured baseline, no sustained RSS growth
under repeated switches, reduced idle CPU/request/repaint counts, no regression in
fresh-close p95, and unchanged formula, signal and notification results. Do not
promise fixed percentage savings before these measurements exist.

## 4. Portable data and user settings

Inventory BOTH profile data and legacy external files: market databases,
checkpoints/replay cursors, account drawings/alerts, strategy configurations/runs,
paper ledger, browser/Tauri workspace preferences and drawings still in browser
storage. Browser localStorage is not automatically part of a copied profile.
Inventory public origins, push credential file references and operating-system
services separately. Reports must never include tokens/passwords/private keys.

Design explicit export/import: stop all source writers (source services may use
legacy locks), use SQLite backup to include committed WAL data, capture a manifest
with sizes/schema/formula/generation versions, verify destination integrity and
replay cursors, refuse overwrite, validate configuration paths, then test a copy
before switching. No cross-database live file copy or huge automatic hash/scan.
Restore UI preferences through a versioned import/export contract; do not reset
layouts. Require login again and explicit push/origin setup on the destination.
Keep the source installation available for rollback; only one host should act as
the active live runner for a shared deployment identity.

Acceptance: relocate to a path containing spaces on Intel Mac and Windows x64;
compare candle/feature counts and timestamps, versions/cursors, strategy runs,
drawings/alerts/settings and ledger balances. Restart twice without replay resets,
duplicate signals or duplicate workers. Prove source remains untouched. Native
packaging must include all advertised services; current three-worker portable
launcher does not yet certify integrated paper-bot deployment.

## 5. Release gates and operations

Fast: dependency/configuration preflight, boundaries, syntax and selected units.
Core: full numerical, storage, replay, decisions and alert tests.
UI: JavaScript plus real-browser flows and approved layout captures.
Release: separately built Intel macOS/Windows binaries, frozen self-test, local
bundled chart assets/offline shell, relocation and profile-migration tests.

Retain launchd ownership on source macOS services. Portable supervisor ownership
must be exclusive and explicit, with readiness/status and restart policy by
failure class. Do not auto-restart invalid formulas or corrupt profiles. Any
execution restart requires durable cursor/order idempotency. Add structured,
rate-limited operational diagnostics rather than concealing essential failures.

Only after correctness gates are stable, extract shared report rendering from
CLI/workspace entry points, narrow HTTP routing, and normalize connection cleanup.
`with sqlite3.connect(...)` controls transactions but does not close connections;
retain correct try/finally or use contextlib.closing. Do not globally change WAL,
reader timeouts or lock policy during this cleanup.

## Current limitations

The Mac's local custom UI and machine configuration have not been imported into
this cloud checkout. Full-core/UI/release gates and target-native execution are
not claimed complete. The audit is an inventory, not an export or migration tool.
Existing generated/curated research evidence is preserved. No production database
is modified by running the foundation command.
