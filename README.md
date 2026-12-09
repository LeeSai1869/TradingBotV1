# USB finalisation helper — small Git distribution

This branch contains only the pure-Python sender helper, its checksum and public
provenance. No installer, databases, credentials or snapshots are included.

Use the existing original Mac project .venv-build Python. The Intel Mac does not
need Git or Python; download its verified installer directly from the separate
dist/intel-macos-preview branch.

Commands read the existing ~/.tradingbot/migrations/raw-sender.json session.
Do not run snapshot/start again. Workers remain held on the Intel destination.
Final-plan briefly pauses the original backend services to take fresh APFS clones,
restores them, then scans binary changes. It does not apply changes or activate
workers. Retain all original data until verified final handover.
