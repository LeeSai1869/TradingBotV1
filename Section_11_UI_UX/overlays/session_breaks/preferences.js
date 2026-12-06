export const ZONES=['UTC','America/New_York','Europe/London','Asia/Karachi'];
export function normalizeSessionBreaks(value={}){
    return {enabled:value?.enabled===true,color:/^#[a-f0-9]{6}$/i.test(value?.color)?value.color:'#64748b',
        timezone:ZONES.includes(value?.timezone)?value.timezone:'UTC'};
}
export function sessionStarts(bars,timezone='UTC'){
    const format=new Intl.DateTimeFormat('en-CA',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit'});
    let previous;const result=[];
    for(const bar of bars){const date=format.format(new Date(bar.time*1000));if(previous&&date!==previous)result.push(bar.time);previous=date;}
    return result;
}
