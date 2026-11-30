"""Independent stored candle wick ratios; no trend state or indicator replay."""
import math

EXPORTS={name:'float' for name in ('upper_wick_ratio','lower_wick_ratio','upper_wick_body_ratio','lower_wick_body_ratio')}


def ratio(client,side,denominator):
    values=[client.get(k) for k in ('open','high','low','close')]
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in values):return None
    opened,high,low,close=values
    if not low<=min(opened,close)<=max(opened,close)<=high:return None
    divisor=abs(close-opened) if denominator=='body' else high-low
    if divisor<=0:return None
    wick=high-max(opened,close) if side=='upper' else min(opened,close)-low
    result=wick/divisor
    return result if math.isfinite(result) else None


def update(e):
    e['upper_wick_ratio']=ratio(e.current_client,'upper','range')
    e['lower_wick_ratio']=ratio(e.current_client,'lower','range')
    e['upper_wick_body_ratio']=ratio(e.current_client,'upper','body')
    e['lower_wick_body_ratio']=ratio(e.current_client,'lower','body')
