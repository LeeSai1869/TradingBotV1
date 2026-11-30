import {srSegments} from './sr.js';
import {intervalMs} from './fvg.js';
export const OB_FRAMES=['1h','4h'];
export function enabledOBFrames(styles,target){return OB_FRAMES.filter(tf=>intervalMs(tf)>=intervalMs(target)&&['bull','bear'].some(side=>['ob','breaker'].some(kind=>styles[`strict_${tf}_${side}_${kind}_zones`]?.visible)));}
export function higherOBSegments(bars,config,frames,target){
    const end=bars.at(-1)?.time;if(!Number.isFinite(end))return [];
    const result=[];
    for(const tf of enabledOBFrames(config,target)){
        const frame=frames?.[tf];if(!frame)continue;
        // Events become usable only when the stored source candle closes.
        const source=(frame.bars||[]).map(b=>({...b,time:(b.client.close_time+1)/1000}));
        const snapshot=frame.snapshot?{through:frame.snapshot.valid_until,zones:frame.snapshot.ob_zones}:null;
        const items=srSegments(source,config,snapshot,{field:'ob_zone_events',keys:z=>z.strict?[`strict_${tf}_${z.side}_${z.kind}_zones`]:[],score:z=>z.strength});
        const last=source.at(-1),knownUntil=last?last.time+intervalMs(tf)/1000:0;
        for(const item of items){
            if(item.start>end)continue;
            item.source=tf;
            if(!item.invalidated&&!item.truncated){item.until=knownUntil;item.end=Math.min(end,knownUntil);}
            else item.end=Math.min(item.end,end);
            if(item.end>=item.start)result.push(item);
        }
    }
    return result;
}
