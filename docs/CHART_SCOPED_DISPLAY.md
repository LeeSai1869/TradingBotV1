# Chart display preferences and session separators

Display settings are browser-local, keyed by signed-in account, symbol and timeframe.
Switching charts restores that scope before the new bars render. Feature visibility,
output colors/styles, candle styling, RSI levels, HUD and session lines use the same
scope. Backend account, alert and download policies retain their existing ownership.
An open settings draft closes on a chart identity change to avoid applying it to
the wrong chart.

The previous global v1 settings remain a read-only migration baseline for charts
without saved overrides. Saving BTC 15m does not change SUI 15m or BTC 1h defaults.
Preferences are not yet exported with the database or synchronized between devices.

Settings → Features → Sessions & Daily Separator groups Daily separator, Sydney,
Tokyo, London and New York in one table, like EMA outputs. Each row has a Display
checkbox, separator color, width and solid/dotted/dashed style. Daily separator retains the
previous timezone control and migrates existing enabled/color preferences.
Sessions are optional and appear on intraday charts across all panes. Reference
hours are Sydney 08:00–17:00, Tokyo 09:00–18:00, London 08:00–17:00 and New York
08:00–17:00 in each city's IANA timezone, including daylight saving. Crypto has
no closing auction or weekend shutdown; these are reference session boundaries.
Open/close separators use the first chart bar crossing the local boundary; a
large gap is not treated as a known session open. No market data is fetched and
no stored features are recalculated for session separators.

New drawings explicitly use the background layer; legacy drawings and copied
layers keep their existing appearance. Rectangle zone fill and fixed-range volume
profile row fill have independent opacity controls in Drawing Style. Existing
profiles retain their 65% value-area / 35% outside-area opacity until edited;
changing profile opacity scales both together. Line-only tools have no fill.
All timeframes checks all individual boxes; changing one box leaves all mode.

Validation includes the portable foundation subset and real Chromium flows for
chart switching/reload, session styles, native drawing layers and profile opacity.
These checks do not certify native Mac or Windows release builds.
