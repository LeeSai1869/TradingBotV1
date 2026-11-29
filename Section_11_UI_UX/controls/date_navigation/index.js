import {intervalMs} from '../../overlays/zones/fvg.js';
export const name='date_navigation';
const frame=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
export async function navigateDates(chart,cache,from,until=null){
    if(!Number.isFinite(from)||from<0||from>Date.now())throw Error('Choose a valid date in the past (UTC).');
    if(until!==null&&(!Number.isFinite(until)||until<=from||until>Date.now()))throw Error('Until must be after From and no later than now (UTC).');
    if(cache.loading)throw Error('Wait for the current chart to finish loading.');
    const symbol=cache.symbol,tf=cache.timeframe;
    if(!symbol||!tf)throw Error('Select a symbol and timeframe first.');
    if(until!==null&&(until-from)/intervalMs(tf)>10000)throw Error('Choose a shorter range or a higher timeframe (maximum 10,000 candles per jump).');
    const before=until??Math.min(Date.now(),from+100*intervalMs(tf));
    if(!await cache.loadInitial(symbol,tf,before))throw Error(cache.error||'Could not load stored chart history.');
    cache.alertReference=from;cache.atLiveEdge=false;
    const generation=cache._reloadGeneration;
    const check=()=>{if(cache.symbol!==symbol||cache.timeframe!==tf||cache._reloadGeneration!==generation)throw Error('Chart selection changed. Choose Go again.');};
    let pages=0;
    while(until!==null&&cache.bars.length&&cache.bars[0].open_time>from&&cache.nextBefore!==null){
        if(++pages>20)throw Error('Range exceeded the history limit. Choose a shorter range.');
        if(!await cache.prefetchOlder({limit:1000}))break;check();
    }
    check();await frame();check();
    const bars=cache.renderBars;
    let first,last;
    if(until===null){
        first=bars.findIndex(b=>b.open_time<=from&&(b.client?.close_time??b.open_time+intervalMs(tf)-1)>=from);
        if(first<0)throw Error('No stored candle covers that date. Choose another date; missing history is not downloaded by this control.');
        last=first;first=Math.max(0,first-45);last=Math.min(bars.length-1,last+45);
    }else{
        first=bars.findIndex(b=>b.open_time>=from&&b.open_time<until);
        last=bars.findLastIndex(b=>b.open_time>=from&&b.open_time<until);
        if(first<0)throw Error('No stored candles in that range.');
    }
    cache.alertReference=from;cache.atLiveEdge=false;
    chart.timeScale().setVisibleLogicalRange({from:first-.5,to:last+.5});
    chart.priceScale('right').applyOptions({autoScale:true});
    return {symbol,timeframe:tf,first:bars[first].open_time,last:bars[last].open_time,count:last-first+1};
}
export function shortenToolbarLabels(toolbar){
    for(const button of toolbar.querySelectorAll('button,a')){
        const original=button.textContent.trim();
        const title=/^trading\s+bot$/i.test(original)?'Bot':/^(trading\s+analysis|strategy\s+analy[sz]er)$/i.test(original)?'Analysis':null;
        if(title){if(!button.title)button.title=original;button.textContent=title;}
    }
}
export function mount(chart){
    const toolbar=document.getElementById('toolbar');if(!toolbar||document.getElementById('chart-date-navigation'))return;
    shortenToolbarLabels(toolbar);
    const observer=new MutationObserver(()=>shortenToolbarLabels(toolbar));observer.observe(toolbar,{childList:true,subtree:true,characterData:true});
    const details=document.createElement('div');details.id='chart-date-navigation';
    const summary=document.createElement('button');summary.type='button';summary.textContent='Go to date';details.append(summary);
    const dialog=document.createElement('dialog');dialog.id='chart-date-dialog';dialog.style.cssText='background:#152132;color:#eee;border:1px solid #52677f;border-radius:8px;padding:16px;max-width:95vw';document.body.append(dialog);
    const form=document.createElement('form');form.style.cssText='width:min(340px,80vw);display:grid;gap:10px';dialog.append(form);
    function field(title,type){const label=document.createElement('label');label.textContent=title;const input=document.createElement(type);input.setAttribute('aria-label',title);label.append(input);form.append(label);return input;}
    const mode=field('Navigate to','select');for(const [value,text]of [['date','Specific date'],['range','Date range']])mode.add(new Option(text,value));
    const start=field('Date / From (UTC)','input');start.type='datetime-local';start.required=true;
    const end=field('Until (UTC, exclusive)','input');end.type='datetime-local';end.parentElement.hidden=true;
    mode.onchange=()=>{end.parentElement.hidden=mode.value!=='range';end.required=mode.value==='range';};
    const note=document.createElement('p');note.textContent='Uses the selected chart symbol and timeframe. UTC dates; stored candles only. Latest returns to the live chart.';form.append(note);
    const go=document.createElement('button');go.textContent='Go';go.type='submit';form.append(go);
    const status=document.createElement('p');status.setAttribute('role','status');status.id='chart-date-status';form.append(status);
    form.onsubmit=async event=>{event.preventDefault();go.disabled=true;status.textContent='Loading stored candles…';try{
        const result=await navigateDates(chart,window.DataCache,Date.parse(start.value+'Z'),mode.value==='range'?Date.parse(end.value+'Z'):null);
        status.textContent=`${result.symbol} ${result.timeframe} · ${result.count} candles displayed · ${new Date(result.first).toISOString()} to ${new Date(result.last).toISOString()}`;
    }catch(error){status.textContent=error.message;}finally{go.disabled=false;}};
    const close=document.createElement('button');close.type='button';close.textContent='Close';close.onclick=()=>dialog.close();form.append(close);
    summary.onclick=()=>{if(!start.value){const cache=window.DataCache,range=chart.timeScale().getVisibleLogicalRange(),bars=cache?.renderBars||[];const bar=bars[Math.max(0,Math.min(bars.length-1,Math.floor(range?(range.from+range.to)/2:bars.length-1)))];if(bar)start.value=new Date(bar.open_time).toISOString().slice(0,16);}dialog.showModal();};
    toolbar.append(details);window.addEventListener('pagehide',()=>observer.disconnect(),{once:true});
}
