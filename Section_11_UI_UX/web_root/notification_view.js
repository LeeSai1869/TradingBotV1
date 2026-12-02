// Shared by the desktop chart and the installable mobile companion.
export const TOAST_LIFETIME_MS=20000;
const price=value=>Number.isFinite(value)?value.toLocaleString(undefined,{maximumSignificantDigits:10}):'Unavailable';
export function chartLink(event){return '/?'+new URLSearchParams({symbol:event.symbol,interval:event.interval,at:String(event.bar_time)});}
export function isSignal(event){
    return ['BUY','SELL'].includes(event.details?.side)||['decision.buy','decision.sell'].includes(event.field)||
        (!event.field&&['BUY','SELL'].includes(event.name));
}
export function notificationView(event){
    const data=event.details||{};
    const lines=isSignal(event)?[`Price ${price(data.price)} · Confidence ${price(data.confidence)}/100`,
            `Sell OZ · upper ${price(data.upper?.high)}`,`Buy OZ · lower ${price(data.lower?.low)}`]:
        [event.message||`${event.symbol} ${event.interval}: ${event.name}.`];
    return {title:`${event.symbol} ${event.interval} ${data.side||event.name}`,
        time:new Date(data.signal_ms||event.created).toLocaleString(),url:chartLink(event),
        lines};
}
export function notificationCard(event,{open,ephemeral=false,navigate=true,dismissible=true}={}){
    const view=notificationView(event),card=document.createElement('article');card.className='alert-toast';card.setAttribute('role','status');
    const close=document.createElement('button');close.textContent='×';close.className='alert-dismiss';close.setAttribute('aria-label','Dismiss notification');if(dismissible)card.append(close);
    const link=document.createElement(navigate?'a':'div');if(navigate)link.href=view.url;link.className='alert-open';card.append(link);
    const time=document.createElement('time');time.textContent=view.time;link.append(time);
    const title=document.createElement('strong');title.textContent=view.title;link.append(title);
    for(const line of view.lines){const text=document.createElement('span');text.textContent=line;link.append(text);}
    if(open)link.onclick=event=>{event.preventDefault();open();};
    const timer=ephemeral?setTimeout(()=>card.remove(),TOAST_LIFETIME_MS):null;
    close.onclick=()=>{clearTimeout(timer);card.remove();};
    return card;
}
