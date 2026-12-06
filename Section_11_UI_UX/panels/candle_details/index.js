import {getSeries} from '../../overlays/candles/index.js';
import {formatValue} from '../../web_root/value_format.js';
import {formatTurnover, isUSDT, turnover} from '../../web_root/quote_volume.js';
export const name='candle_details';
let box, cache, hoverTime=null, positions=new Map(), lastBar, lastPrevious, lastEmaStyle,lastValues;
const EMA_PERIODS=[7,25,50,100,200,300];
function render(){
    if(!box || !cache)return;
    const bars=cache.renderBars||cache.bars||[];
    const index=hoverTime===null?bars.length-1:(positions.get(hoverTime)??bars.length-1);
    const bar=bars[index];
    if(!bar){box.textContent='Waiting for candle data…';lastBar=lastPrevious=null;return;}
    const previous = bars[index-1];
    const config=window.Composer?.config||{};
    const emaStyle=JSON.stringify([config.display?.ema50,config.ema,EMA_PERIODS.map(p=>config.featureStyles?.[`ema${p}`])]);
    const values=JSON.stringify([bar.open_time,bar.client,previous?.client.close,EMA_PERIODS.map(p=>bar.features?.[`ema${p}`])]);
    if (values===lastValues && bar === lastBar && previous === lastPrevious && emaStyle===lastEmaStyle) return;
    lastEmaStyle=emaStyle;lastValues=values;
    lastBar=bar;lastPrevious=previous;
    const candle=bar.client;
    const change=previous?.client.close?((candle.close-previous.client.close)/previous.client.close)*100:null;
    box.replaceChildren();
    box.title=`${bar.provisional?'Live':'Closed'} · ${new Date(bar.open_time).toLocaleString()}`;
    const list=document.createElement('dl');
    for(const [label,n] of [['Open',candle.open],['High',candle.high],['Low',candle.low],['Close',candle.close],['Volume',candle.volume],...(isUSDT(bar)?[['Volume in USDT',formatTurnover(turnover(bar))]]:[]),['Change %',change]]){
        const term=document.createElement('dt'),value=document.createElement('dd');term.textContent=({Open:'O',High:'H',Low:'L',Close:'C',Volume:'Vol','Volume in USDT':'','Change %':'Δ%'})[label];term.title=label;value.textContent=formatValue(n,`client.${label.toLowerCase()}`)+(label==='Change %' && n!==null?'%':'');list.append(term,value);
    }box.append(list);
    const emas=document.createElement('div');emas.id='candle-ema-values';emas.setAttribute('aria-label','EMA values');
    Object.assign(emas.style,{display:'flex',flexWrap:'wrap',gap:'4px 14px',marginTop:'4px',fontVariantNumeric:'tabular-nums'});
    if(config.display?.ema50!==false){
        for(const period of EMA_PERIODS){
            const style=config.featureStyles?.[`ema${period}`];
            if(!(style?style.visible:(config.ema?.periods||[50]).includes(period)))continue;
            const value=bar.features?.[`ema${period}`];
            const label=document.createElement('span');label.dataset.emaPeriod=period;
            label.style.color=style?.color||config.ema?.color||'#f5c542';
            const formatted=Number.isFinite(value)?(getSeries()?.priceFormatter?.().format(value)??String(value)):'—';
            label.textContent=`EMA ${period} ${formatted}`;
            label.title=Number.isFinite(value)?`EMA ${period} · selected candle`:`EMA ${period} unavailable for this candle`;
            emas.append(label);
        }
    }
    if(emas.childElementCount)box.append(emas);
}
export function mount(chart){
    box=document.createElement('section');box.id='candle-details';box.setAttribute('aria-label','Candle details');document.getElementById('chart').append(box);
    chart.subscribeCrosshairMove(event=>{hoverTime=typeof event.time==='number'?event.time:null;render();});
}
export function update(chart,data){cache=data;positions=new Map((data.renderBars||data.bars||[]).map((bar,index)=>[bar.time,index]));render();}
export function updateLive(chart,bar){if(cache){cache={...cache,bars:window.DataCache.renderBars,renderBars:window.DataCache.renderBars};positions.set(bar.time,cache.bars.length-1);render();}}
