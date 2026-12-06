# Volume display controls

Settings → Features → Volume distinguishes three outputs:
- Volume: coin/base quantity per candle, drawn as bars or a line.
- Volume average (SMA): the same base-volume unit and right-hand scale as Volume.
- USDT turnover line (separate scale): quote-currency quantity on the left scale.

The turnover line is now opt-in for preferences that do not explicitly specify
its visibility. Existing explicit choices are preserved. Disabling Volume average
only hides the yellow average, not the separately enabled blue turnover line.
Disable both line outputs to display bars alone. Base quantity and USDT turnover
have different units; their scales cannot be treated as interchangeable. Both
series share the chart time axis, but only base volume and its SMA share the
vertical scale. Price-candle and indicator panes also have independent vertical
scales.

Volume average source offers Stored feature (default SMA 20) or Custom chart SMA.
The stored default VOLUME_LOOKBACK is 20 candles, not a percentage. Custom chart
SMA accepts 1–500 candles and is computed from loaded canonical candle volumes.
Its warmup is empty until N valid contiguous bars exist. The forming candle can
update the displayed SMA; completed strategy features are unchanged. A custom
period changes display only and does not write features or enqueue a replay.
Apply previews settings; Save these settings persists them using the selected
chart/coin/default scope. Header tooltips identify the selected average source.
Quote turnover uses retained quote volume, or an explicitly approximate OHLC-price
conversion when historical quote volume is absent.

Browser verification independently hides both line outputs, checks that volume
and its average map an identical quantity to the same pixel coordinate, verifies
a three-bar custom SMA, and reloads the explicitly saved chart preferences.
