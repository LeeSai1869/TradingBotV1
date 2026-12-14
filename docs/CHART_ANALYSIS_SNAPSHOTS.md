# Deferred chart analysis snapshots

The first progressive chart response reads the aligned candles, features and decisions once. A short-lived process-local token lets the following analysis request reuse the exact same snapshot, including the two predecessor rows required by the DI turning-point rule. Annotation still calls the existing presentation and confidence/opportunity engines. Historical reference and inventory reads retain their original behavior.

Tokens are random, expire after 20 seconds, can be consumed once, and are bound to symbol, interval, cursors, limit, costs, analysis reference and policy epochs. At most three snapshots of up to 302 rows are retained. Invalid, expired, evicted or mismatched tokens fall back to the normal authoritative read. Only public market rows are staged; account preferences, alerts and credentials are excluded.

The compact browser packet omits the stored decision's analysis_snapshot, which the UI does not consume directly. The private staged copy retains that evidence in full. Other APIs and persistent databases retain their existing contents. Feature, decision, confidence and opportunity formulas are unchanged.

Regression coverage checks snapshot bounds, expiry, identity isolation, immutability, zero repeated bulk feature reads, private evidence retention, client token propagation and exact parity of a three-candle BUY with normal annotation. Slow-request logs now carry UTC timestamps so old samples can be distinguished from new chart loads. Actual Intel end-to-end latency remains a measurement on that machine; this change does not guarantee instantaneous rendering or change background replay policy.
