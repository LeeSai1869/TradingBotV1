# DI spread variants: descriptive test

Descriptive overlapping samples: negative local trough, confirmed on first rising close after decline (flats ignored); next-candle-open reference; raw future OHLC returns, no fees/slippage/exits/portfolio simulation. No thresholds optimized.

| Variant | Confirmed troughs | 30m samples | Positive 30m close | Median 30m return | Median worst low over 30m |
|---|---:|---:|---:|---:|---:|
| Log₂ ratio | 955 | 955 | 43.9% | -0.063% | -0.467% |
| Normalized balance | 955 | 955 | 43.9% | -0.063% | -0.467% |
| Spread-weighted log₂ | 1254 | 1254 | 44.7% | -0.061% | -0.467% |

Normalized balance is a strictly increasing transform of the raw/log ratio. Its troughs and zero-crossing direction do not add confirmation. The weighted version changes turning points by incorporating absolute DI separation; it can emphasize a strong continuing trend as well as a reversal.

These results do not establish an entry strategy or improvement: samples overlap, the same month supplied the example, and no out-of-sample validation or trading costs are included. Inspect forward outcomes on the chart without treating the trough candle itself as a known signal.

## 30 November example (UTC)

| Candle open | Close | DI+ | DI− | Log₂ | Balance | Weighted |
|---|---:|---:|---:|---:|---:|---:|
| 05:30 | 0.1001 | 23.87 | 34.43 | -0.528 | -0.181 | -5.576 |
| 05:35 | 0.1003 | 24.71 | 31.39 | -0.346 | -0.119 | -2.311 |
| 05:45 | 0.1006 | 31.05 | 25.33 | +0.294 | +0.102 | +1.683 |
| 06:15 | 0.1000 | 21.48 | 36.96 | -0.783 | -0.265 | -12.128 |
