// Native macOS permission is separate from the WebView's browser permission.
const native=()=>globalThis.window?.__TAURI__?.core?.invoke;
export async function desktopPermission(){
    const invoke=native();
    if(invoke)return await invoke('plugin:notification|is_permission_granted')?'granted':'default';
    return globalThis.Notification?.permission||'unavailable';
}
export async function requestDesktopPermission(){
    const invoke=native();
    if(invoke){
        if(await invoke('plugin:notification|is_permission_granted'))return 'granted';
        return invoke('plugin:notification|request_permission');
    }
    if(!globalThis.Notification)throw Error('Desktop notifications are unavailable in this browser.');
    return Notification.permission==='granted'?'granted':Notification.requestPermission();
}
export async function sendDesktopNotification(view,event,open,lifetime=20000){
    const permission=await desktopPermission();
    if(permission!=='granted')throw Error('Desktop notifications are not permitted. Click Enable desktop notifications in Alerts settings.');
    const options={title:view.title,body:view.lines.join('\n')};
    const invoke=native();
    if(invoke)return invoke('plugin:notification|notify',{options});
    const notice=new Notification(view.title,{body:options.body,tag:`stored-alert-${event.seq}`});
    notice.onclick=()=>{notice.close?.();open();};
    notice.onerror=()=>console.error('Desktop notification failed. Check system notification settings.');
    setTimeout(()=>notice.close?.(),lifetime);
}
