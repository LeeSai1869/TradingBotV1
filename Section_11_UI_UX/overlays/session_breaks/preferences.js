export const SESSION_FEATURE='Sessions & Daily Separator';
export const ZONES=['UTC','America/New_York','Europe/London','Asia/Karachi'];
export function normalizeSessionBreaks(value={}){
    const color=/^#[a-f0-9]{6}$/i.test(value?.color)?value.color:'#64748b';
    const sessions=Object.fromEntries(Object.entries(SESSIONS).map(([id,definition])=>{
        const source=value?.sessions?.[id]||{};
        return [id,{visible:typeof source.visible==='boolean'?source.visible:(id==='daily'&&value?.enabled===true),
            color:/^#[a-f0-9]{6}$/i.test(source.color)?source.color:(id==='daily'?color:definition.color),
            width:[1,2,3,4].includes(source.width)?source.width:1,
            style:['solid','dotted','dashed'].includes(source.style)?source.style:'dotted'}];
    }));
    return {enabled:sessions.daily.visible,color:sessions.daily.color,
        timezone:ZONES.includes(value?.timezone)?value.timezone:'UTC',sessions};
}
export function sessionStarts(bars,timezone='UTC'){
    const format=new Intl.DateTimeFormat('en-CA',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit'});
    let previous;const result=[];
    for(const bar of bars){const date=format.format(new Date(bar.time*1000));if(previous&&date!==previous)result.push(bar.time);previous=date;}
    return result;
}
// Conventional local market hours; IANA zones adjust automatically for daylight saving.
export const SESSIONS={
    daily:{label:'Daily separator',timezone:'UTC',start:0,color:'#64748b'},
    sydney:{label:'Sydney session',timezone:'Australia/Sydney',start:8*60,end:17*60,color:'#a78bfa'},
    tokyo:{label:'Tokyo session',timezone:'Asia/Tokyo',start:9*60,end:18*60,color:'#f59e0b'},
    london:{label:'London session',timezone:'Europe/London',start:8*60,end:17*60,color:'#38bdf8'},
    new_york:{label:'New York session',timezone:'America/New_York',start:8*60,end:17*60,color:'#fb7185'},
};
export function sessionLines(bars,options){
    const config=normalizeSessionBreaks(options),lines=[];
    for(const [id,definition] of Object.entries(SESSIONS)){
        const style=config.sessions[id];if(!style.visible)continue;
        if(id==='daily'){for(const time of sessionStarts(bars,config.timezone))lines.push({time,id,...style,label:'Day'});continue;}
        const format=new Intl.DateTimeFormat('en-CA',{timeZone:definition.timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
        let previous;
        for(const bar of bars){
            const parts=Object.fromEntries(format.formatToParts(new Date(bar.time*1000)).map(p=>[p.type,p.value]));
            const current={date:`${parts.year}-${parts.month}-${parts.day}`,minute:Number(parts.hour)*60+Number(parts.minute),time:bar.time};
            if(previous&&current.date===previous.date&&bar.time-previous.time<=3600*4){
                for(const [edge,minute] of [['open',definition.start],['close',definition.end]])if(previous.minute<minute&&current.minute>=minute)lines.push({time:bar.time,id,...style,label:`${definition.label} ${edge}`});
            }
            previous=current;
        }
    }
    return lines.sort((a,b)=>a.time-b.time);
}
