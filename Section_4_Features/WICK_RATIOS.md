# Stored wick/range ratios

Only one new REAL column is added: lower_wick_ratio.

- Existing wick_ratio: (high - max(open, close)) / (high - low).
- New lower_wick_ratio: (min(open, close) - low) / (high - low).

Both are fractions, not percentages. A value of 0.25 means 25% of the candle
range. No wick/body ratios or duplicate upper-wick ratio are calculated. The
existing upper ratio's calculation is unchanged. The new lower ratio is NULL
for invalid OHLC or zero candle range, and 0 for a valid candle with no lower
wick. A non-flat doji still has a defined lower-wick/range ratio.

The new value is physically stored in the permanent feature database. The
independent component's targeted plan writes only lower_wick_ratio. After the
runner restarts, the normal repair queue populates historical values. Existing
pending jobs remain subject to normal version handling; no database deletion or
symbol scheduling override is needed. Paused pairs retain existing policy.

Withdrawn draft body-ratio/duplicate upper columns, if already created by an
older installation, are not dropped or recalculated. They are excluded from the
feature picker; saved report files remain historical records.

The two absolute DI spread choices share abs(DI+ - DI-): feature.di_spread is the
stored field, di.abs_spread is analyzer-derived from DI+/DI-. Labels distinguish
the sources without changing saved IDs. Historical availability can differ.
