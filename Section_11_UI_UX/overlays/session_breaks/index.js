import {normalizeSessionBreaks,sessionLines} from './preferences.js';
export const name='session_breaks';
let primitive,chart,overlay,frame=0;
const NS='http://www.w3.org/2000/svg';
function schedule(){if(!frame)frame=requestAnimationFrame(()=>{frame=0;paint();});}
function paint(){
    if(!overlay||!chart)return;
    const width=chart.timeScale().width(),height=chart.panes().reduce((sum,pane)=>sum+pane.getHeight(),0);
    Object.assign(overlay.style,{left:(chart.priceScale('left').width()||0)+'px',width:width+'px',height:height+'px'});
    overlay.setAttribute('viewBox',`0 0 ${width} ${height}`);overlay.replaceChildren();
    for(const entry of primitive.lines||[]){
        const x=chart.timeScale().timeToCoordinate(entry.time);if(x==null||x<0||x>width)continue;
        const line=document.createElementNS(NS,'line');
        for(const [key,value] of Object.entries({x1:x,y1:0,x2:x,y2:height,stroke:entry.color,'stroke-width':entry.width,'stroke-dasharray':{solid:'none',dotted:'1 4',dashed:'6 4'}[entry.style],'data-session':entry.id,'data-session-label':entry.label,'pointer-events':'none'}))line.setAttribute(key,value);
        overlay.append(line);
    }
}
export class SessionBreaks {
    attached({chart:instance,requestUpdate}){this.chart=instance;this.requestUpdate=requestUpdate;}
    set(data,options){
        const config=normalizeSessionBreaks(options),bars=data.bars||[];
        const key=JSON.stringify([data.symbol,data.timeframe,data._barsVersion,bars.length,bars[0]?.time,bars.at(-1)?.time,config]);
        if(key===this.key)return;this.key=key;this.config=config;
        this.lines=/^\d+[mh]$/.test(data.timeframe)?sessionLines(bars,config):[];
        this.times=this.lines.map(entry=>entry.time);
        this.requestUpdate?.();
    }
}
export function mount(instance){
    chart=instance;primitive=new SessionBreaks();primitive.attached({chart,requestUpdate:schedule});
    overlay=document.createElementNS(NS,'svg');overlay.id='session-break-lines';overlay.setAttribute('aria-hidden','true');
    Object.assign(overlay.style,{position:'absolute',top:'0',pointerEvents:'none',zIndex:'22',overflow:'hidden'});
    document.getElementById('chart').append(overlay);
    chart.timeScale().subscribeVisibleLogicalRangeChange(schedule);
    new ResizeObserver(schedule).observe(document.getElementById('chart'));
}
export function update(instance,data){primitive?.set(data,window.Composer?.config.sessionBreaks);}
