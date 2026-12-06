# Crosshair EMA prices

EMA readouts use the candle price formatter, including symbol precision, instead
of a universal two-decimal feature formatter. The hover readout is selected by
candle timestamp and refreshes if values change in place at that timestamp.
Plot labels use the same candle price-format configuration. Missing values stay
unavailable; this changes presentation, not EMA calculation or warm-up.
