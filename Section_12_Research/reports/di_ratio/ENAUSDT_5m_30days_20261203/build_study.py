"""Rebuild the offline study from its embedded stored DI sample; no market writes."""
import json
import math
from pathlib import Path
from statistics import median

ROOT=Path(__file__).resolve().parent


def variants(plus,minus):
    valid=all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and x>=0 for x in (plus,minus))
    if not valid:return dict(ratio=None,log=None,balance=None,weighted=None,spread=None)
    spread=abs(plus-minus)
    ratio=plus/minus if minus>0 else None
    log=math.log2(ratio) if ratio is not None and ratio>0 else None
    return dict(ratio=ratio,log=log,balance=(plus-minus)/(plus+minus) if plus+minus>0 else None,
                weighted=log*spread if log is not None else None,spread=spread)


def confirmed_troughs(bars,key):
    """A decline then a rise, ignoring floating-point noise and flat candles.

    Detection uses only values available through the confirmation candle. Entries
    used for descriptive returns are at the following candle's open.
    """
    last_sign=0;bottom=None;result=[]
    for i in range(1,len(bars)):
        a,b=bars[i-1][key],bars[i][key]
        if a is None or b is None:last_sign=0;bottom=None;continue
        diff=b-a;epsilon=1e-10*max(1,abs(a),abs(b))
        sign=1 if diff>epsilon else -1 if diff < -epsilon else 0
        if sign==0:continue
        if last_sign==-1 and sign==1 and bottom is not None and bars[bottom][key]<0:
            result.append(dict(origin_index=bottom,confirmation_index=i,entry_index=i+1))
        if sign==-1:bottom=i
        last_sign=sign
    return result


def outcomes(bars,key):
    signals=confirmed_troughs(bars,key);windows={}
    for horizon in (3,6,12):
        rows=[]
        for signal in signals:
            entry=signal['entry_index'];end=entry+horizon-1
            if end>=len(bars):continue
            price=bars[entry]['open']
            future=bars[entry:end+1]
            rows.append(dict(return_pct=100*(future[-1]['close']/price-1),
                worst_low_pct=100*(min(b['low'] for b in future)/price-1),
                best_high_pct=100*(max(b['high'] for b in future)/price-1)))
        windows[str(horizon*5)+'min']={'samples':len(rows),
            'positive_fraction':sum(r['return_pct']>0 for r in rows)/len(rows) if rows else None,
            'median_return_pct':median(r['return_pct'] for r in rows) if rows else None,
            'median_worst_low_pct':median(r['worst_low_pct'] for r in rows) if rows else None,
            'median_best_high_pct':median(r['best_high_pct'] for r in rows) if rows else None}
    return dict(confirmed_bearish_troughs=len(signals),forward_windows=windows)


def build():
    original=(ROOT/'comparison.html').read_text()
    start=original.index('const bars=')+len('const bars=')
    bars,_=json.JSONDecoder().raw_decode(original[start:])
    library=original.split('<script>',1)[1].split('</script>',1)[0]
    for bar in bars:bar.update(variants(bar['plus'],bar['minus']))
    stats={key:outcomes(bars,key) for key in ('log','balance','weighted')}
    stats['log_and_balance_same_trough_confirmations']=([s['confirmation_index'] for s in confirmed_troughs(bars,'log')]==[s['confirmation_index'] for s in confirmed_troughs(bars,'balance')])
    stats['method']='Descriptive overlapping samples: negative local trough, confirmed on first rising close after decline (flats ignored); next-candle-open reference; raw future OHLC returns, no fees/slippage/exits/portfolio simulation. No thresholds optimized.'
    (ROOT/'variant_results.json').write_text(json.dumps(stats,indent=2)+'\n')
    report=['# DI spread variants: descriptive test','',stats['method'],'',
            '| Variant | Confirmed troughs | 30m samples | Positive 30m close | Median 30m return | Median worst low over 30m |',
            '|---|---:|---:|---:|---:|---:|']
    names={'log':'Log₂ ratio','balance':'Normalized balance','weighted':'Spread-weighted log₂'}
    for key in names:
        r=stats[key];w=r['forward_windows']['30min']
        report.append(f"| {names[key]} | {r['confirmed_bearish_troughs']} | {w['samples']} | {100*w['positive_fraction']:.1f}% | {w['median_return_pct']:+.3f}% | {w['median_worst_low_pct']:+.3f}% |")
    report+=['','Normalized balance is a strictly increasing transform of the raw/log ratio. Its troughs and zero-crossing direction do not add confirmation. The weighted version changes turning points by incorporating absolute DI separation; it can emphasize a strong continuing trend as well as a reversal.','',
             'These results do not establish an entry strategy or improvement: samples overlap, the same month supplied the example, and no out-of-sample validation or trading costs are included. Inspect forward outcomes on the chart without treating the trough candle itself as a known signal.','',
             '## 30 November example (UTC)','', '| Candle open | Close | DI+ | DI− | Log₂ | Balance | Weighted |','|---|---:|---:|---:|---:|---:|---:|']
    from datetime import datetime,timezone
    for b in bars:
        stamp=datetime.fromtimestamp(b['time'],timezone.utc)
        if stamp.strftime('%Y-%m-%d %H:%M') in ('2026-11-30 05:30','2026-11-30 05:35','2026-11-30 05:45','2026-11-30 06:15'):
            report.append(f"| {stamp:%H:%M} | {b['close']:.4f} | {b['plus']:.2f} | {b['minus']:.2f} | {b['log']:+.3f} | {b['balance']:+.3f} | {b['weighted']:+.3f} |")
    (ROOT/'VARIANT_RESULTS.md').write_text('\n'.join(report)+'\n')
    table='<details id="results"><summary>Descriptive 30-minute forward-return comparison — not a trading backtest</summary><table><tr><th>Variant</th><th>Troughs</th><th>Positive 30m close</th><th>Median raw return</th></tr>'
    for key in names:
        r=stats[key];w=r['forward_windows']['30min']
        table+=f"<tr><td>{names[key]}</td><td>{r['confirmed_bearish_troughs']}</td><td>{100*w['positive_fraction']:.1f}%</td><td>{w['median_return_pct']:+.3f}%</td></tr>"
    table+='</table><p>First rise after a negative trough; next candle open used as reference. Outcomes measured 6 candles later. Overlapping samples; no fees, slippage, exits or out-of-sample test. Balance adds no timing confirmation; weighting creates a different sample of troughs, so these percentages do not establish an improvement.</p></details>'
    template=(ROOT/'study_template.html').read_text()
    template=template.replace('<!--__RESULTS__-->',table).replace('/*__LIBRARY__*/',library).replace('/*__DATA__*/',json.dumps(bars,separators=(',',':'))).replace('/*__STUDY__*/',(ROOT/'study.js').read_text())
    (ROOT/'comparison.html').write_text(template)
    print(json.dumps(stats,indent=2))

if __name__=='__main__':build()
