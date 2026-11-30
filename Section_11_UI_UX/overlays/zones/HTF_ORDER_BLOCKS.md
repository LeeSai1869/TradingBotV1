# Strict higher-frame order blocks and breakers

Settings → Features → Order Blocks → Display includes eight independent controls:
1H and 4H × bullish/bearish × strict order blocks/breakers. They default off;
existing current-frame normal/strict controls and saved visibility are preserved.
Color, fill opacity, border style, and score-label options use the existing zone
settings. Labels identify 1H or 4H; scores retain the existing ATR strength units.

Each source appears only on its own or a lower chart timeframe. Geometry comes
from stored ob_zone_events and, when compatible with the source window, the
committed lifecycle snapshot. Only strict identities are projected. Formation,
invalidation, and breaker promotion take effect at the source candle's close,
not its open. No source candle whose close is later than the requested chart
knowledge boundary is loaded. Active zones extend only to the next source close;
missing/masked source evidence truncates continuation rather than inventing it.

Reads are bounded to 1000 closed candles per source request. Historical date jumps
reload an appropriate source window; source history beyond that window is not
invented. Optional source failures do not block the main chart. Source status is
shown in the existing chart status line, including missing history/features and
coverage lag. Source records are loaded only for enabled controls and share the
normal chart feed; they use the existing projection worker and cache.

Display-only: no formula changes, historical replay, policy activation, market
network download, or runner scheduling changes. Stored 1h/4h candles and lifecycle
features must already exist to show their zones. Restart the chart server after
installation to load the new optional-frame API, then refresh the browser.
