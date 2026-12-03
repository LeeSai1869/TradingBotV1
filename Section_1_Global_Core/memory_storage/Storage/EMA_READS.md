# EMA availability during feature repairs

Chart API reads, live previews, EMA alerts, and strategy-memory EMA inputs use
`ema_reads` to calculate base EMAs independently of broad historical repairs.
This is a read-only projection of stored closed candles, not another writer.
It never advances a replay checkpoint or changes stored feature rows.

Each EMA starts with the SMA of its first N stored finite closes, then uses
`2 / (N + 1)` smoothing. The full stored prefix is used, even when the chart
requests only a recent page. EMA200 and EMA300 remain unavailable with only
112 monthly candles. Live ticks fork the closed state without advancing it.

Only the six EMA values and their previous values are certified independently.
Structure, EMA-dependent classifications, and other unfinished repair columns
keep their existing validity rules. Analyzer inputs receive narrow per-field
certification; this does not mark the whole feature packet as current.

The first read scans a pair's candle prefix. Subsequent reads reuse bounded
in-process checkpoints and extend them as candles arrive. A disposable million
candle benchmark took approximately 1.6 seconds cold and 0.04 seconds warm on
the development environment; this is not a timing guarantee for other machines.
Caches are process-local and expire on restart. Older backfills, prefix count
changes, and recent corrections invalidate the cached prefix. Older corrections
and deletions must follow the existing data-policy epoch contract.

Restart the chart service after installation. No historical job reset, database
deletion, runner restart, or native application rebuild is required.
