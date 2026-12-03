# ENAUSDT 5m: DI ratio versus price

Open `comparison.html` in a desktop browser. It contains all chart code and all
8,640 data rows; no server, internet connection, package installation or running
trading app is needed. Drag/scroll or choose 1 day, 2 days, 7 days or Full month.
Price, DI+/DI− and the selected ratio use synchronized ranges and crosshairs.
The initial view shows the last two days for legibility.

The selector now switches between four versions, plus a side-by-side comparison:

- Raw ratio: DI+ / DI−, neutral = 1, with no upper limit.
- Log ratio: log2(DI+ / DI−), neutral = 0. +1 means DI+ is twice DI−;
  −1 means DI− is twice DI+. Zero/invalid inputs would be unavailable.
- Normalized directional balance: `(DI+ − DI−)/(DI+ + DI−)`, bounded −1 to +1.
- Spread-weighted log ratio: `log2(DI+/DI−) * abs(DI+ − DI−)`, neutral 0 and unbounded.
- Compare mode: log ratio, balance and weighted ratio in separate synchronized
  panes below price and DI+/DI−/spread. Their different units use separate scales.

The initial view remains the original log ratio. The **30 Nov example** button
opens 04:30–07:30 UTC in compare mode. The **Full month** control now permits
all 8,640 candles to fit instead of being restricted by minimum candle spacing.
No division-by-spread variant is included: it is singular at equal DI values.

Expand the descriptive test table in the page header, or read
`VARIANT_RESULTS.md` / `variant_results.json` for the defined next-open reference
and forward windows. Balance had the same 955 bearish-trough confirmations as
log ratio; weighted log had 1,254. The samples overlap and are not a strategy
backtest. Median 30-minute raw returns were negative for both signal sets; no
claim of improved trading performance is supported by this check.
`spread_variants_example.png` shows the five-pane 30 November comparison.

`study.js` and `study_template.html` are build sources; the output HTML still
contains all code and data inline. Rebuild with `python3 build_study.py` from this
folder using only the Python standard library. It reuses the embedded stored DI
sample; it does not connect to a market database or exchange.

`overview.png` shows the full month (price as five-minute closes).
`detail_48h.png` shows actual OHLC candles and both ratio versions for the final
48 hours. `summary.json` records the sample range and ratio statistics.

## Source and interpretation

User-provided stored ENAUSDT 5m export, ending 3 December 2026. The first candle
opens 2026-11-03 01:25 UTC; the final candle opens 2026-12-03 01:20 UTC and closes
at 01:25 UTC. All 8,640 DI input rows were marked ready in the export; all candles
are five minutes apart. Times identify candle opens, not when a closed-candle
indicator becomes known. The ratio is calculated directly from stored DI+/DI−;
no DI recomputation, smoothing, clipping or strategy signals are added.

The latest sample ratio is approximately 1.3092. Over the full sample the raw
ratio ranges from 0.0254 to 15.9060. Its uneven scale compresses values below 1;
the logarithmic option provides a symmetric visual comparison around 0.
Neither view adds independent information beyond the underlying DI inputs.

This is a standalone research snapshot, not a live app feature. It makes no
changes to calculations, databases, scheduling, alerts or chart settings.

## Open from the project root on macOS

```sh
open "Section_12_Research/reports/di_ratio/ENAUSDT_5m_30days_20261203/comparison.html"
```

Rendering uses TradingView Lightweight Charts 5.2.1. Its license is included in
`LICENSE-lightweight-charts`; the embedded library copyright notice and chart
attribution remain intact. The comparison was checked in Chromium for full row
count, zoom/range controls, raw/log switching and synchronized hover.
