import {getSeries} from '../candles/index.js';
import {levelSnapshot,labelPositions} from './model.js';
export const name='chart_liquidity';
let primitive,badge;
export class InferredLevels {
 attached({chart,series,requestUpdate}){Object.assign(this,{chart,series,requestUpdate});}
 detached(){this.chart=this.series=null;}
 paneViews(){return this.snapshot?.status==='ready'?[this]:[];}renderer(){return this;}zOrder(){return 'normal';}
 draw(target){
  if(!this.chart||!this.snapshot)return;
  const points=this.snapshot.levels||[];
  target.useMediaCoordinateSpace(({context:c,mediaSize})=>{
   const shown=[];
   for(const level of points){
    const y=this.series.priceToCoordinate(level.price),source=this.chart.timeScale().timeToCoordinate(level.sourceTime);
    if(y==null||source==null||y<0||y>mediaSize.height)continue;
    // Measurements including the source candle are only known at its close.
    const start=source+this.chart.timeScale().options().barSpacing;
    if(start>=mediaSize.width)continue;
    const duplicate=shown.find(p=>p.price===level.price&&p.color===level.color&&p.width===level.width&&p.style===level.style);
    if(duplicate){duplicate.labels.push(level.label);continue;}
    shown.push({...level,y,start:Math.max(0,start),labels:[level.label]});
   }
   if(badge&&this.snapshot.status==='ready')badge.textContent=`Chart liquidity · ${this.timeframe} · inferred · ${shown.length}/${points.length} levels in view`;
   shown.sort((a,b)=>a.y-b.y);
   const positions=labelPositions(shown.map(p=>p.y),mediaSize.height);
   for(const [index,level] of shown.entries()){
    c.save();c.strokeStyle=level.color||'#a78bfa';c.lineWidth=level.width;
    c.setLineDash(level.style===0?[]:level.style===1?[2,3]:[6,4]);
    c.beginPath();c.moveTo(level.start,level.y);c.lineTo(mediaSize.width-4,level.y);c.stroke();
    const labelY=positions[index];
    c.setLineDash([]);c.lineWidth=1;c.globalAlpha=.7;
    c.beginPath();c.moveTo(mediaSize.width-8,level.y);c.lineTo(mediaSize.width-8,labelY);c.stroke();c.globalAlpha=1;
    const label=`${level.timeframe} ${level.labels.join(' + ')} ${this.series.priceFormatter().format(level.price)}`;
    c.font='11px sans-serif';c.textAlign='right';c.strokeStyle='#101010';c.lineWidth=3;c.strokeText(label,mediaSize.width-12,labelY);
    c.fillStyle=level.color||'#a78bfa';c.fillText(label,mediaSize.width-12,labelY);c.restore();
   }
  });
 }
}
export function mount(){
 primitive=new InferredLevels();getSeries().attachPrimitive(primitive);
 badge=document.createElement('div');badge.className='chart-inferred-liquidity-status';badge.setAttribute('aria-label','Chart-inferred liquidity status');badge.hidden=true;document.getElementById('chart').append(badge);
}
export function update(chart,data){
 if(!primitive)return;
 const snapshot=levelSnapshot(data,window.Composer?.config.featureStyles||{});
 const signature=JSON.stringify([data.symbol,data.timeframe,snapshot]);
 if(primitive.signature===signature)return;primitive.signature=signature;
 primitive.snapshot=snapshot;primitive.timeframe=data.timeframe;primitive.requestUpdate?.();
 badge.hidden=snapshot.status==='disabled';
 badge.textContent=`Chart liquidity · ${data.timeframe} · inferred${snapshot.status==='ready'?'':': '+snapshot.status}`;
 badge.title=snapshot.status==='ready'?snapshot.levels.map(p=>`${p.label}: ${p.price} (${p.relative})`).join('\n')+`\nKnown at ${new Date(snapshot.availableMs).toISOString()}. Candle-derived references, not observed resting orders or measured stops. Off-scale levels do not change chart autoscale.`:snapshot.status;
 badge.style.right=(chart.priceScale('right').width()+12)+'px';
}
export function clear(){if(primitive){primitive.snapshot=null;primitive.signature=null;primitive.requestUpdate?.();}if(badge)badge.hidden=true;}
