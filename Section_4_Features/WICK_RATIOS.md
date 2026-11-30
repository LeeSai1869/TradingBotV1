# Stored candle wick ratios

Four independent REAL columns are written into the permanent feature store:

| Column | Numerator | Denominator |
| --- | --- | --- |
| upper_wick_ratio | high - max(open, close) | high - low |
| lower_wick_ratio | min(open, close) - low | high - low |
| upper_wick_body_ratio | high - max(open, close) | abs(close - open) |
| lower_wick_body_ratio | min(open, close) - low | abs(close - open) |

These are ratios, not percentages: 1 means one times the denominator, and a
wick/body value of 2 means the wick is twice the body. Zero body makes wick/body
NULL; zero range makes wick/range NULL. Invalid/nonfinite OHLC produces NULL.
Doji wick/range values remain defined when the candle has a nonzero range.
No infinity, fabricated zero, or denominator epsilon is stored.

The existing wick_ratio is preserved for compatibility. It is upper wick/range
and retains its old degenerate-candle semantics; its analyzer label now explicitly
says upper wick/range (legacy). New ratios are in a separate stateless execution
component so a targeted backfill plan for their addition contains only these four
columns. No existing RSI, DI, price, pivot, or wick calculation is changed.

After installation, restart the runner and chart/analyzer server. The writer
creates the new columns and the normal repair scheduler fills historical values.
They may be missing until the symbol/timeframe's repair turn completes; inactive
pairs remain governed by existing policy. Existing pending repairs remain subject
to the normal component-version handling. No manual database deletion, symbol
priority override, or full-formula replay command is required.

Analyzer/feature catalogs expose the new stored fields after the schema is
available. The historical read path does not calculate these ratios on demand.

## Two absolute DI spread choices

feature.di_spread is a stored candle field computed as abs(DI+ - DI-).
di.abs_spread is analyzer-derived from that candle's DI+/DI- values. They share
the same formula, not separate signal definitions. Historical missing inputs or
validity masks can affect their availability separately. Labels now distinguish
stored and from DI+/DI-. Existing field IDs and saved rules are preserved.

Validation covers bull/bear candles, doji/flat/invalid OHLC, REAL persistence,
selective backfill against untouched other fields, feature-catalog availability,
and the existing 700-candle checksum after excluding only the four new fields.
