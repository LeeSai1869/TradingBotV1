# Fixed range volume profile

Open **Drawings → Fixed range volume profile**, then click the first and last
candles. The endpoints snap to candles and include both selected closed candles.
The vertical positions of the clicks do not crop the calculation's price range.

The drawing shows a volume histogram, a yellow point of control (POC), and dashed
value-area high/low lines (VAH/VAL). Click the drawing to change the number of
price bins (8–200, default 48) and value-area percentage (1–100%, default 70).
Drag its anchors to change the time range. Normal drawing color, lock, delete,
copy, and account persistence apply. Escape deselects it.

The calculation uses stored closed candles in the chart's selected timeframe,
including candles outside the browser's loaded viewport. No network candle
fetch or historical feature replay is needed. Profiles are **candle-range
approximations**: each candle's base-asset volume is distributed uniformly over
its low–high range according to bin overlap. A flat candle contributes all volume
to its price bin. This is not trade-by-trade volume-at-price or buy/sell volume.
POC is the midpoint of the highest-volume bin; ties choose the lower bin. The
value area grows contiguously outward from POC toward the greater adjacent bin
(lower first on ties), until it includes at least the configured volume share.

Stored history gaps are labelled. Zero-volume/empty ranges display a reason.
Requests over 100,000 candles fail explicitly rather than silently truncating.
Reload drawings retries failed requests and refreshes cached profiles. Drawing
memory remains separate from market databases and is owned by the signed-in
account. A timeframe change respects the drawing's saved visibility settings.

Unselected drawing surfaces allow mouse hover through to the native chart, so
price/time crosshairs and indicator readouts continue working. Click selection
uses geometry hit testing; selected handles and drag surfaces remain editable.

Profile display refinement: each price row has green up-candle and red down-candle
volume segments. A doji splits equally. This is a candle-direction estimate, not
aggressor buy/sell volume; the stored OHLCV source has no taker-side breakdown.
The original total bin volume and POC/value-area calculation are unchanged.
The Style panel reports estimated base-volume totals. Profile labels and the
summary caption are off by default; **Show profile labels** enables them.
**Drawing width** controls the POC thickness, including a 1-pixel setting.
