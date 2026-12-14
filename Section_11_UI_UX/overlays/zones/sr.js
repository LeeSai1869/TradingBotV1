import {parseZoneEvents} from './events.js';
// Zone lifetimes come from committed engine events, after its merge/invalidation
// rules. Nearest selection is a price label, never evidence of zone destruction.
export function srSegments(bars,config,snapshot=null,options={}){
    const result=[],active=new Map(),state=new Map();
    const rows=bars.filter(b=>!b.provisional);
    const decoded=rows.map(bar=>parseZoneEvents(bar.features?.[options.field||'sr_zone_events']));
    if(!decoded.some(Boolean)){
        if(options.field)return [];
        const projected=institutionalProjection(rows,config,snapshot,'');
        const keys=new Set(projected.map(z=>z.key));
        return [...legacySegments(rows,config).filter(z=>!keys.has(z.key)),...projected];
    }
    // Undo events to recover zones born before the loaded window. Removals
    // retain their prior bounds, so retired zones can also be reconstructed.
    if(snapshot){
        for(const [id,z] of Object.entries(snapshot.zones||{}))state.set(id,z);
        for(let i=rows.length-1;i>=0;i--){
            if(rows[i].time>snapshot.through)continue;
            for(const event of [...(decoded[i]||[])].reverse()){
                if(event.before)state.set(event.id,event.before);else state.delete(event.id);
            }
        }
    }
    const keys=options.keys||(z=>[`${z.institutional?'inst_':''}${z.side}_zones`]);
    function sync(time){
        const seen=new Set();
        for(const [id,z] of state){
            if(!Number.isFinite(z.low)||!Number.isFinite(z.high)||z.high<=z.low)continue;
            for(const key of keys(z)){
                if(!config[key]?.visible)continue;
                const identity=key+':'+id;seen.add(identity);
                let item=active.get(identity);
                if(!item){item={key,identity,low:z.low,high:z.high,start:time,end:time,history:[{time,low:z.low,high:z.high}]};result.push(item);active.set(identity,item);}
                if(item.low!==z.low||item.high!==z.high){item.history.push({time,low:z.low,high:z.high});item.low=z.low;item.high=z.high;}
                item.end=time;
                if(options.score){item.score=options.score(z);item.scoreTime=time;}
            }
        }
        for(const [id,item] of active)if(!seen.has(id)){item.end=time;item.invalidated=true;active.delete(id);}
    }
    if(rows.length)sync(rows[0].time);
    let previous=null;
    for(let i=0;i<rows.length;i++){
        const bar=rows[i],events=decoded[i];
        if(events===null||previous?.client?.close_time!==undefined&&bar.client?.open_time!==previous.client.close_time+1){
            // Unknown history or a masked repair is not continued validity.
            for(const item of active.values())item.truncated=true;
            active.clear();state.clear();previous=bar;continue;
        }
        for(const event of events){
            if(event.removed){state.delete(event.id);continue;}
            if(!Number.isFinite(event.low)||!Number.isFinite(event.high)||event.high<=event.low){
                // Unknown bounds affect this identity, not unrelated valid zones.
                // If it was visible, stop at its last verified candle; this is
                // missing coverage, not a fabricated invalidation or zero price.
                for(const [identity,item] of active)if(identity===item.key+':'+event.id){item.truncated=true;active.delete(identity);}
                state.delete(event.id);continue;
            }
            state.set(event.id,event);
        }
        sync(bar.time);
        const f=bar.features||{};
        for(const side of (options.field?[]:['support','resistance','inst_support','inst_resistance'])){
            const key=side+'_zones',id=f['nearest_'+side+'_zone_id'],score=f['nearest_'+side+'_score'];
            const item=active.get(key+':'+id);
            if(item&&Number.isFinite(score)){item.score=score;item.scoreTime=bar.time;}
        }
        previous=bar;
    }
    for(const item of active.values())item.until=previous?.client?.close_time!==undefined?(previous.client.close_time+1)/1000:item.end;
    for(const item of result){
        const identity=item.identity.slice(item.key.length+1),zone=snapshot?.zones?.[identity];
        if(zone&&zone.institutional&&Number.isFinite(zone.origin_time)&&!item.invalidated&&!item.truncated){
            item.promotedTime=item.start;item.start=Math.min(item.start,zone.origin_time);
            item.history[0].time=item.start;item.retrospective=true;
        }
        if(zone&&Number.isFinite(zone.score)&&!item.invalidated&&!item.truncated&&(item.scoreTime??-Infinity)<=snapshot.through){item.score=zone.score;item.scoreTime=zone.score_time;item.touches=zone.touches;item.strongRejections=zone.strong_rejections;}
    }
    // Index promotions once. Comparing every historical segment with every
    // other segment freezes long BTC histories even when none is promoted.
    const promoted=new Map();
    for(const item of result)if(item.retrospective&&item.key.startsWith('inst_')){
        const id=item.identity.slice(item.key.length+1);
        if(!promoted.has(id))promoted.set(id,[]);
        promoted.get(id).push(item);
    }
    return result.filter(item=>item.key.startsWith('inst_')||!(promoted.get(item.identity.slice(item.key.length+1))||[])
        .some(other=>other!==item&&other.start<=item.start&&other.end>=item.end));
}

function legacySegments(bars,config){
    // Old rows lack lifecycle evidence: join repeated observations of one ID,
    // without extending past its last observation or inventing invalidation.
    const result=[];
    for(const side of ['support','resistance','inst_support','inst_resistance']){
        const key=side+'_zones';if(!config[key]?.visible)continue;
        const seen=new Map();
        for(const bar of bars){
            const f=bar.features||{},low=f[side+'_zone_low'],high=f[side+'_zone_high'],id=f['nearest_'+side+'_zone_id'];
            if(!Number.isFinite(low)||!Number.isFinite(high)||high<=low)continue;
            const identity=id??`${low}:${high}`;let item=seen.get(identity);
            if(!item){item={key,identity,low,high,start:bar.time,end:bar.time};result.push(item);seen.set(identity,item);}
            if(item.low!==low||item.high!==high){item.history??=[{time:item.start,low:item.low,high:item.high}];item.history.push({time:bar.time,low,high});item.low=low;item.high=high;}
            item.end=bar.time;
            if(Number.isFinite(f['nearest_'+side+'_score'])){item.score=f['nearest_'+side+'_score'];item.scoreTime=bar.time;}
        }
    }
    return result;
}

// Active institutional overlays are retrospective chart annotations. Their
// score is current at scoreTime, not a claim of institutional qualification at birth.
export function institutionalProjection(bars,config,snapshot,source){
    if(!snapshot||snapshot.status&&snapshot.status!=='ready')return [];
    const last=bars.filter(b=>!b.provisional).at(-1);if(!last)return [];
    const until=snapshot.current?last.time:snapshot.valid_until??snapshot.through;
    const end=Math.min(last.time,until);
    const result=[];
    for(const [id,z] of Object.entries(snapshot.zones||{})){
        const key=`inst_${z.side}_zones`,style=config[key];
        if(!z.institutional||!style?.visible||source&&style.higher===false||!Number.isFinite(z.origin_time)||z.origin_time>end)continue;
        if(!Number.isFinite(z.low)||!Number.isFinite(z.high)||z.high<=z.low)continue;
        result.push({key,identity:`${source}:${id}`,source,low:z.low,high:z.high,start:z.origin_time,end,
            until:snapshot.current?(last.client?.close_time+1)/1000:until,score:z.score,scoreTime:z.score_time,
            touches:z.touches,strongRejections:z.strong_rejections,retrospective:true,side:z.side,
            history:[{time:z.origin_time,low:z.low,high:z.high}]});
    }
    return result;
}

export function srRole(item,bars){
    // Presentation only: never resurrect removed engine zones or change scores.
    let support=item.side==='support'||item.key==='support_zones'||item.key==='inst_support_zones';
    let resistance=!support;
    const history=item.history||[];let cursor=0;
    // Stored chart rows are chronological. Jump directly to this segment's
    // lifetime instead of rescanning all cached BTC candles for every zone.
    let lo=0,hi=bars.length;
    while(lo<hi){const mid=(lo+hi)>>1;if(bars[mid].time<item.start)lo=mid+1;else hi=mid;}
    for(let index=lo;index<bars.length&&bars[index].time<=item.end;index++){
        const bar=bars[index];
        if(bar.provisional)continue;
        const close=bar.client?.close;if(!Number.isFinite(close))continue;
        while(cursor+1<history.length&&history[cursor+1].time<=bar.time)cursor++;
        const bounds=history[cursor]||item;
        if(close>bounds.high)support=true;
        if(close<bounds.low)resistance=true;
    }
    return support&&resistance?'both':support?'support':'resistance';
}
