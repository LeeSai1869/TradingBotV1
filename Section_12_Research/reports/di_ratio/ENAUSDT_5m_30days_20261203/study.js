const byTime=new Map(bars.map(b=>[b.time,b]));
const charts=[],series=[],containers=['price','di','ratio','balance','weighted'].map(id=>document.getElementById(id));
const definitions={
 ratio:{title:'DI+ ÷ DI−',formula:'DI+ / DI−',neutral:1,color:'#70b9ff',description:'Original unbounded ratio. Values above 1 favour DI+; below 1 favour DI−.'},
 log:{title:'Log₂ ratio',formula:'log₂(DI+ / DI−)',neutral:0,color:'#c397ef',description:'Symmetric directional dominance. +1 means DI+ is twice DI−; −1 means DI− is twice DI+.'},
 balance:{title:'Normalized balance',formula:'(DI+ − DI−) / (DI+ + DI−)',neutral:0,color:'#41c9b0',description:'Bounded −1 to +1. This changes the scale, not the directional information or turning-point order of the log ratio.'},
 weighted:{title:'Spread-weighted log ratio',formula:'log₂(DI+ / DI−) × |DI+ − DI−|',neutral:0,color:'#f1b45f',description:'Weights dominance by absolute DI separation. Larger readings can reflect a strong continuing move; they do not by themselves prove exhaustion.'}
};
for(const box of containers)charts.push(LightweightCharts.createChart(box,{autoSize:true,layout:{background:{color:'#10151f'},textColor:'#afbed1'},grid:{vertLines:{color:'#243040'},horzLines:{color:'#243040'}},rightPriceScale:{minimumWidth:85},timeScale:{timeVisible:true,secondsVisible:false,rightOffset:3,minBarSpacing:.05},crosshair:{mode:0}}));
const candle=charts[0].addSeries(LightweightCharts.CandlestickSeries,{upColor:'#41c9b0',downColor:'#f2787c',wickUpColor:'#41c9b0',wickDownColor:'#f2787c',borderVisible:false,priceFormat:{type:'price',precision:4,minMove:.0001}});
candle.setData(bars.map(({time,open,high,low,close})=>({time,open,high,low,close})));series.push(candle);
for(const [key,color,title] of [['plus','#41c9b0','DI+'],['minus','#f2787c','DI−'],['spread','#8db7d8','|DI+−DI−|']]){
 const s=charts[1].addSeries(LightweightCharts.LineSeries,{color,lineWidth:key==='spread'?1:2,lineStyle:key==='spread'?2:0,title});s.setData(bars.map(b=>b[key]==null?{time:b.time}:{time:b.time,value:b[key]}));if(key==='plus')series.push(s);
}
let mode='log',view='log',baseline,lastHover=null,syncing=false;
const main=charts[2].addSeries(LightweightCharts.LineSeries,{color:definitions.log.color,lineWidth:2});series.push(main);
for(const [index,key] of [[3,'balance'],[4,'weighted']]){
 const d=definitions[key],s=charts[index].addSeries(LightweightCharts.LineSeries,{color:d.color,lineWidth:2});s.setData(bars.map(b=>b[key]==null?{time:b.time}:{time:b.time,value:b[key]}));s.createPriceLine({price:0,color:'#e6c85b',lineStyle:2,title:'Neutral'});series.push(s);
 if(key==='balance')s.applyOptions({autoscaleInfoProvider:()=>({priceRange:{minValue:-1,maxValue:1}})});
}
const fmt=n=>n==null?'—':n.toFixed(3);
function label(id,key,b){document.getElementById(id).textContent=`${definitions[key].title}  ${fmt(b[key])} · neutral ${definitions[key].neutral}`;document.getElementById(id).style.color=definitions[key].color;}
function updateLabel(b){document.getElementById('price-label').textContent=`ENA/USDT  O ${b.open.toFixed(4)}  H ${b.high.toFixed(4)}  L ${b.low.toFixed(4)}  C ${b.close.toFixed(4)}`;document.getElementById('di-label').textContent=`DI+ ${fmt(b.plus)}   DI− ${fmt(b.minus)}   |spread| ${fmt(b.spread)}`;label('ratio-label',mode,b);label('balance-label','balance',b);label('weighted-label','weighted',b);document.getElementById('readout').textContent=new Date(b.time*1000).toISOString().slice(0,16).replace('T',' ')+' UTC';}
function setMode({preserve=true}={}){
 const range=preserve?charts[0].timeScale().getVisibleLogicalRange():null;view=document.getElementById('mode').value;mode=view==='compare'?'log':view;
 document.body.classList.toggle('compare',view==='compare');for(const id of ['balance-pane','weighted-pane'])document.getElementById(id).hidden=view!=='compare';
 const d=definitions[mode];main.applyOptions({color:d.color,autoscaleInfoProvider:mode==='balance'?()=>({priceRange:{minValue:-1,maxValue:1}}):original=>original()});
 main.setData(bars.map(b=>b[mode]==null?{time:b.time}:{time:b.time,value:b[mode]}));if(baseline)main.removePriceLine(baseline);baseline=main.createPriceLine({price:d.neutral,color:'#e6c85b',lineStyle:2,title:'Neutral'});
 document.getElementById('formula').textContent=view==='compare'?'Log₂ ratio → normalized balance → spread-weighted log ratio; separate scales, same candles.':d.formula;
 document.getElementById('explanation').textContent=view==='compare'?'Balance and log ratio have the same directional turning points. Weighting by spread changes the shape; compare those changes against price.':d.description;
 updateLabel(byTime.get(lastHover)||bars.at(-1));requestAnimationFrame(()=>{if(range){syncing=true;charts.forEach(c=>c.timeScale().setVisibleLogicalRange(range));syncing=false;}});
}
charts.forEach((chart,i)=>{
 chart.timeScale().subscribeVisibleLogicalRangeChange(range=>{if(syncing||!range||containers[i].offsetParent===null)return;syncing=true;charts.forEach((other,j)=>{if(j!==i)other.timeScale().setVisibleLogicalRange(range)});syncing=false});
 chart.subscribeCrosshairMove(event=>{if(syncing)return;syncing=true;const b=byTime.get(event.time);lastHover=b?.time??null;if(b){updateLabel(b);charts.forEach((other,j)=>{if(j===i||containers[j].offsetParent===null)return;const key=j===0?'close':j===1?'plus':j===2?mode:j===3?'balance':'weighted';if(b[key]!=null)other.setCrosshairPosition(b[key],b.time,series[j]);else other.clearCrosshairPosition();});}else{charts.forEach((other,j)=>{if(j!==i)other.clearCrosshairPosition()});updateLabel(bars.at(-1));}syncing=false;});
});
function days(n){charts[0].timeScale().setVisibleLogicalRange({from:Math.max(0,bars.length-n*288),to:bars.length+3});}
document.querySelectorAll('[data-days]').forEach(b=>b.onclick=()=>days(Number(b.dataset.days)));
document.getElementById('mode').onchange=()=>setMode();
document.getElementById('example').onclick=()=>{document.getElementById('mode').value='compare';setMode({preserve:false});const from=Date.parse('2026-11-30T04:30:00Z')/1000,to=Date.parse('2026-11-30T07:30:00Z')/1000;const range={from:bars.findIndex(b=>b.time===from),to:bars.findIndex(b=>b.time===to)};syncing=true;charts.forEach(c=>c.timeScale().setVisibleLogicalRange(range));syncing=false;};
setMode({preserve:false});days(2);window.ratioStudy={bars,charts,series,definitions,get mode(){return mode},get view(){return view}};
