# EMA initialization

The stored EMA 7/25/50/100/200/300 uses the selected symbol/timeframe's closes.
The first value is the arithmetic mean of the first N non-missing closes,
on candle N. Earlier values are unavailable. Subsequent values use
`previous + (2 / (N + 1)) * (close - previous)` (equivalent weighted form).

A live preview forks the committed checkpoint, so repeated ticks never advance
its seed or recursive state. Only the closed-candle writer commits that state.

Reference: BTCUSDT 1M November EMA100 43350.438074198784 and December live
close 60030.26 give 43680.731577680 (Binance screenshot: 43680.73).
With 112 monthly closes EMA200/300 remain unavailable.

Changing the trend helper changes the existing calculation fingerprints. The
runner automatically schedules historical repair of EMA outputs and dependent
features. This applies to every timeframe, not only monthly. Unrelated stored
inputs such as RSI remain preserved; no candle redownload is required. Existing
pending work may be replanned to include the newly affected calculations.
Chart/analyzer cells can be unavailable while their repair is pending. Restart
the runner and chart service after installation; no manual checkpoint deletion,
database reset, or scheduling override is required.
