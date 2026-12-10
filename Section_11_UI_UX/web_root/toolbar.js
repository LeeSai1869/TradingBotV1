// Fit the complete toolbar on one line. Only toolbar controls are resized;
// chart text, dialogs and menus retain their normal size.
export function layoutToolbar(toolbar=document.getElementById('toolbar')) {
    if(!toolbar)return;
    const primary=document.getElementById('toolbar-primary');
    const secondary=document.getElementById('toolbar-secondary');
    if(!primary||!secondary)return;
    const strip=document.createElement('div');strip.className='toolbar-strip';
    toolbar.append(strip);strip.append(primary,secondary);
    let frame=0;
    const fit=()=>{
        frame=0;
        const style=getComputedStyle(toolbar);
        const available=toolbar.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
        if(available<=0)return;
        const scale=Math.min(1,available/Math.max(1,strip.scrollWidth));
        if(Math.abs(Number(strip.style.zoom||1)-scale)>.0001)strip.style.zoom=String(scale);
    };
    const schedule=()=>{if(!frame)frame=requestAnimationFrame(fit);};
    const arrange=()=>{
        for(const child of [...toolbar.children]){
            if(child!==strip)secondary.append(child);
        }
        schedule();
    };
    arrange();
    const observer=new MutationObserver(arrange);
    observer.observe(toolbar,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['class','hidden']});
    const resize=new ResizeObserver(schedule);resize.observe(toolbar);resize.observe(strip);
    window.addEventListener('pagehide',()=>{observer.disconnect();resize.disconnect();if(frame)cancelAnimationFrame(frame);},{once:true});
}
