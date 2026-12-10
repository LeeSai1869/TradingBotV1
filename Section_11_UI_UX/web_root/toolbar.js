// Keep primary chart controls together and late-mounted feature actions in a
// second single-line strip. Existing controls retain their nodes and handlers.
export function layoutToolbar(toolbar=document.getElementById('toolbar')) {
    if(!toolbar)return;
    const primary=document.getElementById('toolbar-primary');
    const secondary=document.getElementById('toolbar-secondary');
    if(!primary||!secondary)return;
    const arrange=()=>{
        for(const child of [...toolbar.children]){
            if(child!==primary&&child!==secondary)secondary.append(child);
        }
    };
    arrange();
    const observer=new MutationObserver(arrange);
    observer.observe(toolbar,{childList:true});
    // Preserve the existing menu-dismissal behavior when either strip scrolls.
    for(const row of [primary,secondary])row.addEventListener('scroll',()=>toolbar.dispatchEvent(new Event('scroll')),{passive:true});
    window.addEventListener('pagehide',()=>observer.disconnect(),{once:true});
}
