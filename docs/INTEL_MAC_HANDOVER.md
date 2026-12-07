# Intel Mac installer and handover status

## Available in this change

- An Intel-only macOS 13+ `.pkg` builder using native pkgbuild/productbuild.
- Bundled Python, chart assets, NumPy/Pandas, Analysis and paper-bot dashboard code.
- An Intel-native CI build, frozen formula/checkpoint self-test and expanded
  installer-payload validation. Linux tests alone do not certify this artifact.
- Private data is excluded from the app installer; installing updates does not
  touch profiles or start login agents, collectors or notification workers.
- First launch distinguishes a new installation from migration preparation.
  Migration preparation holds the destination inactive and blocks all worker
  entry points. Version 0.3 adds encrypted USB staging; see [USB_STAGING.md](USB_STAGING.md).
- Authenticated loopback-only Analysis/paper dashboard launch endpoints; opening
  the paper dashboard does not start its trading worker.

The current standalone frontend serves the existing chart locally in the user's
browser, with a bundled Tk control window. It does not require installing Tauri,
Python, Rust or Node on the receiving Mac. Native Tauri notification behavior is
not certified by a browser-based standalone package.

## Not yet ready

No encrypted pairing service, continuous database replication or automatic
ownership handover is shipped by this change. Keep the source running. Do not
activate this holding destination against a partially copied profile. There is
no verified transfer token or safe activation command yet.

A 2 TB drive's capacity is not its available space. Inventory current database,
WAL, account, raw-liquidity and research sizes on the source plus destination free
space before deciding the snapshot/chunk strategy. Include browser-local chart
preferences explicitly: they are not in SQLite or the app binary. Do not migrate
machine-bound device keys, remembered sessions or public-origin registration
without separate destination enrollment.

The planned protocol must stage consistent online SQLite backups while source
workers run, authenticate and encrypt paired hosts, resume hashed chunks, and
keep destination writers disabled. Final activation needs a coordinated source
quiesce, a cross-database/configuration-consistent final image, remaining-delta
verification, formula identity/checkpoint validation and a one-owner handover.
Different SQLite snapshots taken at different times are acceptable for staging,
not for declaring final cross-database consistency. Duration of final downtime
must be measured; ordinary SQLite backups can reread entire large databases.
No promise of a seconds-long final sync is made.

## Public release gate

A general-public one-click release still needs Developer ID app signing,
Developer ID Installer signing, Apple notarization/stapling, a clean Intel-Mac
install/upgrade/first-run test and source/destination handover validation. Do not
disable Gatekeeper or strip quarantine as a release substitute. Build metadata
states signing/notarization status; it must never claim notarized before actual
Apple verification. Preserve the old installation until the new one is verified.
