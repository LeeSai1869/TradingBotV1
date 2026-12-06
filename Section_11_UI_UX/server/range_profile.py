"""Read-only fixed-range volume profile from stored, closed chart candles."""
import math
import sqlite3
import time
from Section_1_Global_Core.memory_storage.Storage import klines_store
from Section_1_Global_Core import data_policy


def calculate(rows, bins=48, value_area=.7):
    valid=[r for r in rows if all(isinstance(v,(int,float)) and math.isfinite(v) for v in r[1:]) and r[2]>=r[1] and r[3]>=0]
    if len(valid)!=len(rows):raise ValueError('Range contains invalid price or volume data')
    if not rows:return {'status':'empty','bins':[],'reason':'No stored closed candles in this range'}
    floor=min(r[1] for r in rows);ceiling=max(r[2] for r in rows)
    if ceiling==floor:
        size=max(abs(floor)*1e-6,1e-8);floor-=size/2;ceiling+=size/2
    size=(ceiling-floor)/bins;volumes=[0.0]*bins
    for _,low,high,volume in rows:
        if high==low:
            volumes[min(bins-1,max(0,int((low-floor)/size)))]+=volume
        else:
            first=max(0,min(bins-1,int((low-floor)/size)));last=max(0,min(bins-1,int((high-floor)/size)))
            for i in range(first,last+1):
                overlap=max(0,min(high,floor+(i+1)*size)-max(low,floor+i*size))
                volumes[i]+=volume*overlap/(high-low)
    total=sum(volumes)
    if total<=0:return {'status':'empty','bins':[],'reason':'No traded volume in this range'}
    poc=max(range(bins),key=volumes.__getitem__);left=right=poc;covered=volumes[poc]
    while covered<total*value_area and (left>0 or right<bins-1):
        if left>0 and (right==bins-1 or volumes[left-1]>=volumes[right+1]):left-=1;covered+=volumes[left]
        else:right+=1;covered+=volumes[right]
    return {'status':'ready','method':'Candle-range approximation','candles':len(rows),'total_volume':total,
            'first_open_time':rows[0][0],'last_open_time':rows[-1][0],'value_area_pct':value_area*100,
            'levels':{'poc':floor+(poc+.5)*size,'va_low':floor+left*size,'va_high':floor+(right+1)*size},
            'bins':[{'low':floor+i*size,'high':floor+(i+1)*size,'volume':v,'value_area':left<=i<=right} for i,v in enumerate(volumes)]}


def snapshot(symbol,interval,start,end,bins=48,value_area=70):
    if interval not in data_policy.INTERVALS:raise ValueError('Invalid interval')
    if not 0<=start<=end<2**53:raise ValueError('Invalid range')
    if not 8<=bins<=200 or not 1<=value_area<=100:raise ValueError('Invalid profile settings')
    if not klines_store.DB_PATH.is_file():return {'status':'empty','bins':[],'reason':'Stored candles unavailable'}
    with data_policy.snapshot_guard(timeout=1):
        conn=sqlite3.connect(klines_store.DB_PATH.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
        try:
            rows=conn.execute('SELECT open_time,low,high,volume FROM klines WHERE symbol=? AND interval=? AND open_time>=? AND open_time<=? AND close_time<? ORDER BY open_time LIMIT 100001',
                              (symbol,interval,start,end,int(time.time()*1000))).fetchall()
        finally:conn.close()
    if len(rows)>100000:raise ValueError('Range exceeds 100,000 candles; choose a shorter range or higher timeframe')
    result=calculate(rows,bins,value_area/100)
    # Expose gaps rather than claiming the profile covers missing stored history.
    if rows:
        from datetime import datetime,timezone
        def next_time(stamp):
            if interval=='1M':
                dt=datetime.fromtimestamp(stamp/1000,timezone.utc)
                return int(dt.replace(year=dt.year+(dt.month==12),month=dt.month%12+1).timestamp()*1000)
            unit={'m':60000,'h':3600000,'d':86400000,'w':604800000}
            return stamp+int(interval[:-1])*unit[interval[-1]]
        result['has_gaps']=any(b[0]!=next_time(a[0]) for a,b in zip(rows,rows[1:]))
    return result
