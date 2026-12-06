# Chart display preferences and session separators

Display settings are browser-local and account-scoped. The explicit Save these
settings button offers: this coin + timeframe, this coin (all timeframes), or
default (unsaved charts). Loading resolves an exact coin/timeframe save first,
then a coin save, then the account default, then the old v1 migration baseline.
Existing v2 chart saves remain valid. Remove saved settings deletes only the
selected scope and reveals the inherited settings. It does not delete drawings,
alerts, accounts or market data.

Apply changes the current view without writing saved preferences. Feature legend
hide/show/remove and HUD changes also affect the current view; open Settings and
save explicitly to keep those choices. Unsaved changes are discarded on changing
the chart identity or reloading. A settings draft closes on an identity change so
it cannot accidentally save to another coin/timeframe.

Feature visibility, output colors/styles, candle styling, RSI levels, HUD and
session lines use this hierarchy. Backend account, alert and download policies
retain their existing ownership. Preferences are not yet exported with the
database or synchronized between devices.

Sessions & Daily Separator appears in the on-chart feature legend whenever a
separator is enabled, and remains listed while hidden. Its settings button opens
the combined settings table. Hide/show preserves the exact enabled sessions and
styles; Remove disables the group and removes its legend entry, like other
features. Enable a separator in Settings to add it again.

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

Zone drawing selection uses only the edges (including hidden edges with No
border), the optional midpoint, or selected anchor handles. The filled interior
passes clicks and navigation through to the chart. Line selection keeps a small
pixel tolerance. Very narrow zones may therefore have overlapping edge hit areas.
Drawings remain account/coin-owned; visibility on several timeframes does not
create copies. Select an edge in any visible timeframe to style or delete the
same drawing. Deletion removes it from every timeframe where it was visible.
