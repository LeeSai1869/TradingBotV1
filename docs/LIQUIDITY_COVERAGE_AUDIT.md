# Liquidity coverage audit — 14 December 2026

This audit examines the current source and its chart wiring. It does not certify the Intel machine's current feed freshness. Existing data, feature formulas, runner budgets and chart preferences are unchanged.

| Dimension | Present | Missing / limitation |
|---|---|---|
| Candle-inferred liquidity | Section 4 rolling prior/current extrema, equal-high/low flags, internal/external levels, clusters and sweep/reclaim outputs | No dedicated structural-liquidity chart layer; adjacent-candle equality is not a persistent multi-swing pool map. Rolling extrema that include the current bar are not pre-existing resting orders. |
| Structural interpretation | Section 5 LIQUIDITY engine: prior-window/day references, confirmed pivot references, causal sweep sequences and as-of observation admission | Not a complete cross-timeframe chart map of persistent pools. Runtime per-pair feature/engine coverage must be checked. |
| Observed book | Binance USD-M USDT perpetual REST snapshot + sequenced WebSocket depth, trades, sampled liquidations, mark/funding/OI, recent heatmap/profile and archives | Single venue/market; snapshot depth coverage is bounded; sampled liquidations are incomplete. Current spot candles and perpetual observations are different instruments. |
| Spot books | Spot candles used by the chart | No spot depth/trades recorder adapter in the present liquidity pipeline. |
| Other futures | Binance USDT perpetual subset | No other venue, dated futures, CME or coin-margined book adapter in this pipeline. |
| ETFs | No ETF adapter found | Need ETF tickers and an authorized quote/trade/depth feed. Fund flows/AUM/holdings are separate, often delayed context, not a live BTC order book. |

## Implementation sequence

1. Add a separately selectable **Chart-inferred liquidity** overlay using existing stored outputs first, with source timeframe, level origin and known time. Keep observed book controls and user preferences intact. A subsequent version can add persistent equal-high/low pools, prior-session/week highs/lows and multi-timeframe lifecycle tracking. New pool logic requires versioned analytical outputs and research validation; do not silently alter existing formulas or replay the whole feature database.
2. Add a separately identified Binance spot adapter. Its local-book sequence protocol must be implemented/tested separately from perpetual `pu` bridging. Namespace persistence and inputs by venue, instrument, market and quote currency before collecting more markets. Do not pour spot and perpetual packets into the current symbol-only database keys.
3. Display and research spot/perpetual spread, depth, slippage, trade flow and basis separately, with explicit coverage, receipt time and gaps. Expand venues only after one additional feed is verified. Start collection for selected instruments to respect the Intel machine's existing workload.
4. Add ETFs as a distinct context source after tickers/provider entitlements are supplied. ETF-share depth is in shares/currency at ETF prices, not resting BTC orders at BTC prices. Futures contract multipliers, quote currencies, expiry and venue coverage must also remain explicit. A combined screen may compare them; an unlabeled summed “total liquidity” would be misleading.
5. Expose distinct research inputs for inferred levels, observed spot, observed perpetuals and ETF context. Evaluate only information available as of each historical candle; never backfill old book history with today's live observations. Keep the execution bot's existing rules unchanged until a separately tested strategy explicitly consumes these inputs.

Inferred buy-side locations above highs and sell-side locations below lows are hypotheses about possible stop concentrations. Displayed limit orders do not expose hidden stops or guarantee execution. No implementation can observe all global/hidden liquidity.

## Read-only Intel check

From the source checkout run `python3 Section_13_Development/diagnostics/liquidity_audit.py --symbol BTCUSDT`. The diagnostic selects ~/TradingIndicatorData, reads one observed snapshot and the latest stored rows for 5m/4h/1d, and prints only a small summary. It makes no network requests and starts no workers. This establishes whether source functionality is actually populated and fresh on the Intel Mac.

Protocol/storage, liquidity analytics and analytical-engine tests: 36 passed against local fixtures during this audit. They do not establish production connectivity or market-data subscriptions.
