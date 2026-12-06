import {getSeries} from '../candles/index.js';
import {normalizeSessionBreaks,sessionStarts} from './preferences.js';
export const name='session_breaks';
let primitive;
export class SessionBreaks {
    attached({chart,requestUpdate}){this.chart=chart;this.requestUpdate=requestUpdate;}
    detached(){this.chart=null;this.requestUpdate=null;}
    paneViews(){return [this];}
    renderer(){return this;}
    zOrder(){return 'bottom';}
    set(data,options){
        const config=normalizeSessionBreaks(options),bars=data.bars||[];
        const key=JSON.stringify([data.symbol,data.timeframe,data._barsVersion,bars.length,bars[0]?.time,bars.at(-1)?.time,config]);
        if(key===this.key)return;this.key=key;this.config=config;
        this.times=config.enabled&&/^\d+[mh]$/.test(data.timeframe)?sessionStarts(bars,config.timezone):[];
        this.requestUpdate?.();
    }
    draw(target){
        if(!this.times?.length||!this.chart)return;
        target.useMediaCoordinateSpace(({context:c,mediaSize})=>{
            c.save();c.strokeStyle=this.config.color;c.lineWidth=1;c.setLineDash([3,5]);c.beginPath();
            for(const time of this.times){const x=this.chart.timeScale().timeToCoordinate(time);if(x!=null&&x>=0&&x<=mediaSize.width){c.moveTo(x,0);c.lineTo(x,mediaSize.height);}}
            c.stroke();c.restore();
        });
    }
}
export function mount(){primitive=new SessionBreaks();getSeries()?.attachPrimitive(primitive);}
export function update(chart,data){primitive?.set(data,window.Composer?.config.sessionBreaks);}
