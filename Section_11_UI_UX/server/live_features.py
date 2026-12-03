"""Provisional full feature packet from a clone of committed closed-bar state."""

def calculate(symbol,interval,client,*,is_new=True):
    from Section_4_Features.processor import preview
    values=preview(symbol,interval,client,is_new=is_new)
    from Section_1_Global_Core.memory_storage.Storage import ema_reads
    emas=ema_reads.preview(symbol,interval,client)
    return {**(values or {}),**emas} if emas else values
