# Daily session breaks

Open Settings → General → Chart, enable **Daily session breaks**, and Apply.
UTC is the default timezone; New York, London and Pakistan time are also available.
The separator color is configurable. Preferences follow the existing browser-local
chart settings persistence; no runner configuration or market data is changed.

These are calendar-day separators on intraday charts, not exchange opening-hour
signals. Crypto trades continuously. Daily/weekly/monthly charts omit the lines.
Timezone calendar formatting handles DST; gaps produce a separator at the first
available candle of the next observed day, not invented missing candles.

Rendering uses a pointer-transparent chart overlay spanning the price and lower
indicator panes. Dotted straight lines remain visible above the chart background;
there is no polling, market request or feature calculation. Unchanged dataset/settings keys do not
request another redraw. Stored refresh updates boundary geometry; lower indicator
panes and their scales are unaffected.
