// Visibility during this account's chart session is independent of saved styles.
import {changeFeature} from './feature_legend.js';
export class SessionVisibility {
    constructor(storage=null,account=''){
        this.storage=storage;this.key='tradingbot.session-visibility.v1:'+account;this.hidden=new Set();this.removed=new Set();this.hud=null;
        try{const value=JSON.parse(storage?.getItem(this.key));if(Array.isArray(value?.hidden))this.hidden=new Set(value.hidden.filter(x=>typeof x==='string'));if(typeof value?.hud==='boolean')this.hud=value.hud;}catch{}
    }
    save(){try{this.storage?.setItem(this.key,JSON.stringify({hidden:[...this.hidden],hud:this.hud}));}catch{}}
    setHud(visible){this.hud=visible;this.save();}
    change(name,action){if(action==='remove')this.removed.add(name);if(action==='show')this.removed.delete(name);if(action==='hide')this.hidden.add(name);else this.hidden.delete(name);this.save();}
    applyRemoved(value){let next=structuredClone(value);for(const name of this.removed)next=changeFeature(next,name,'remove');return next;}
    apply(value){
        let next=this.applyRemoved(value);
        for(const name of this.hidden)next=changeFeature(next,name,'hide');
        if(this.hud!==null)next.hud={...next.hud,visible:this.hud};
        return next;
    }
}
