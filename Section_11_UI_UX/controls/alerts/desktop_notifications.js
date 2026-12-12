// Native macOS permission is separate from the WebView's browser permission.
const native=()=>globalThis.window?.__TAURI__?.core?.invoke;
let desktopState=null,checked=0;
async function nativeDesktop(){
    if(!['127.0.0.1','localhost'].includes(globalThis.location?.hostname))return null;
    if(Date.now()-checked<5000)return desktopState?.available?desktopState:null;
    checked=Date.now();
    try{const response=await fetch('/api/desktop/status',{cache:'no-store'});desktopState=response.ok?await response.json():null;}
    catch{desktopState=null;}
    return desktopState?.available?desktopState:null;
}
async function desktopAction(path){
    const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    const result=await response.json();if(!response.ok)throw Error(result.error||'Desktop notification request failed');
    checked=0;return result;
}
export async function testDesktopNotification(){
    if(await nativeDesktop())return desktopAction('/api/desktop/test');
    const permission=await requestDesktopPermission();
    if(permission!=='granted')throw Error('Allow desktop notifications first.');
    return sendDesktopNotification({title:'Trading Indicator desktop test',lines:['Desktop test from this chart.']},{seq:Date.now()},()=>window.focus());
}
export async function desktopPermission(){
    const invoke=native();
    if(invoke)return await invoke('plugin:notification|is_permission_granted')?'granted':'default';
    const local=await nativeDesktop();if(local)return local.enabled?local.permission:'default';
    return globalThis.Notification?.permission||'unavailable';
}
export async function requestDesktopPermission(){
    const invoke=native();
    if(invoke){
        if(await invoke('plugin:notification|is_permission_granted'))return 'granted';
        return invoke('plugin:notification|request_permission');
    }
    if(await nativeDesktop()){const result=await desktopAction('/api/desktop/enable');return result.permission;}
    if(!globalThis.Notification)throw Error('Desktop notifications are unavailable in this browser.');
    return Notification.permission==='granted'?'granted':Notification.requestPermission();
}
export async function sendDesktopNotification(view,event,open,lifetime=20000){
    const permission=await desktopPermission();
    if(permission!=='granted')throw Error('Desktop notifications are not permitted. Click Enable desktop notifications in Alerts settings.');
    if(await nativeDesktop())return {queued_by:'background desktop worker'}; // Avoid duplicating its delivery.
    const options={title:view.title,body:view.lines.join('\n')};
    const invoke=native();
    if(invoke)return invoke('plugin:notification|notify',{options});
    const notice=new Notification(view.title,{body:options.body,tag:`stored-alert-${event.seq}`});
    notice.onclick=()=>{notice.close?.();open();};
    notice.onerror=()=>console.error('Desktop notification failed. Check system notification settings.');
    setTimeout(()=>notice.close?.(),lifetime);
}
