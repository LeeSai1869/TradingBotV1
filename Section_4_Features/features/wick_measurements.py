"""Stored lower-wick/range ratio; the existing wick_ratio is the upper ratio."""
import math

EXPORTS={'lower_wick_ratio':'float'}
RETIRED_FIELDS={'upper_wick_ratio','upper_wick_body_ratio','lower_wick_body_ratio'}


def lower_wick_ratio(client):
    values=[client.get(k) for k in ('open','high','low','close')]
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in values):return None
    opened,high,low,close=values
    if not low<=min(opened,close)<=max(opened,close)<=high:return None
    span=high-low
    if span<=0:return None
    return (min(opened,close)-low)/span


def update(e):
    e['lower_wick_ratio']=lower_wick_ratio(e.current_client)
