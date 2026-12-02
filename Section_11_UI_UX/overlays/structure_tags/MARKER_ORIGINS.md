# Structure marker origins

SH/SL label a confirmed pivot's original candle, not its later confirmation
candle. The renderer uses stored `structure_events` origin/confirmation identity.
Repeated events do not create duplicate labels. Future origins are rejected;
origins outside the loaded window are not pinned to another candle.

Older rows without events can supply `nearest_swing_high/low_time`. The renderer
uses it only if the matching nearest-swing price equals the confirmed price.
A changed confirmed price alone is insufficient: the label is omitted when no
recorded matching origin exists. No OHLC price search or inferred pivot is used.

PH/PL retain their separate meaning as protected levels; their publication tags
and latest horizontal references are not SH/SL. CH/CL remain unconfirmed active
candidate markers. Plotting a confirmed marker back on the original pivot does
not mean it was known there during replay; confirmation remains in stored events.

This is a frontend placement fix only. It does not modify feature calculations,
market databases, writer state, repair signatures, checkpoints or scheduling.
No historical replay/re-download is required to apply it. Existing unrelated
repairs (such as the EMA correction) remain separate.
