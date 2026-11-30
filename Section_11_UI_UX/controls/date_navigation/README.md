# Chart date navigation

The toolbar's Go to date control navigates the current symbol and timeframe.
Specific date accepts a UTC timestamp anywhere within a stored candle and centers
that candle with context. Date range displays candles whose opening timestamps
are in [From, Until), with UTC boundaries and an exclusive Until. The initial date
comes from the visible chart center. Use the existing Latest arrow to return to
the current chart; historical navigation does not toggle the live-data setting.

Uses DataCache's stored-bar loader and bounded older pages. It does not download
market history, calculate features, edit settings, or modify runner scheduling.
Missing candles produce an explicit message. Range jumps are limited to roughly
10,000 candles; select a larger timeframe for longer periods. History may contain
gaps; the status states actual first/last displayed timestamps. Navigation stops
if the symbol, timeframe, or cache generation changes during a request.

The same module shortens existing Trading Bot to Bot, and Trading Analysis or
Strategy Analyzer to Analysis. It observes late-mounted toolbar buttons and keeps
the original label as a tooltip without replacing button event handlers. This
allows the Mac's local workspace/server integration to remain untouched.

Historical windows support forward pages as well as older pages. Scrolling near
the cached right edge requests /api/bars with an exclusive after timestamp and
appends the next chronological stored page. Viewport coordinates are restored
after appending so the chart library cannot auto-follow the new last bar. A
date-jumped cache remains in historicalMode, preventing the live tail poll from
replacing it with current candles. Latest explicitly clears this mode. A forward
response must echo its cursor, so an older server cannot silently return the
latest window when it does not recognize after. Storage-epoch changes produce a
reload-date message instead of redirecting a historical view to the present.
