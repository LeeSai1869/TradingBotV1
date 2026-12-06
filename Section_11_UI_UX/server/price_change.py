"""UI adapter for the public committed-price snapshot gateway."""
from Section_1_Global_Core.global_packet import read_price_changes, price_change_periods

PERIODS=price_change_periods()

def snapshot(symbols,period,*,now=None):
    return read_price_changes(symbols,period,now=now)
