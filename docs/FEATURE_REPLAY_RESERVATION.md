# Historical feature replay cannot depend on a quiet live cycle

The scheduler formerly ran chronological feature maintenance only when the
first recent-feature turn returned zero rows. With continuous recent work, that
condition could remain false indefinitely. Downloaded candles stayed current
while some full feature checkpoints remained years behind. Independent EMA
reads could still work, making the broader backlog less obvious on the chart.

Live work remains first. On a busy cycle its second recovery turn now receives
0.25 seconds rather than 0.5, and chronological feature maintenance receives the
other 0.25 seconds unconditionally. The first live turn remains 0.5 seconds.
The combined feature budget remains one second in both busy and quiet cases.
Existing persisted pair rotation, raw-history safety checks, epochs, formulas,
atomic commits, current-data decisions and policy exclusions remain in force.
Historical analytical work still waits during active recent recovery.

This restores opportunity to advance existing full/targeted feature checkpoints;
it does not skip history, manufacture current FVGs, change formulas, clear caches
or reset a checkpoint. The runner must restart to load the scheduler update.
Historical feature completion is not instantaneous and depends on backlog,
eligible pair count and measured throughput. The FVG and RSI/DI readouts for a
pair whose full replay is behind remain unavailable until those calculations
reach the displayed bars. A visual three-candle gap alone is not proof that the
configured ATR qualification and lifecycle rules accept an active FVG.

Verification: continuous nonzero recent turns still invoke a replay slice on
every cycle, total feature budgets remain bounded, persisted rotation is passed
through, and existing fairness/real-replay tests remain passing. Check runner
logs for `rotating feature repair turn` and compare ALGO replay timestamps using
`check_coin.py ALGOUSDT --logs`; allow the fair queue to revisit that pair.
