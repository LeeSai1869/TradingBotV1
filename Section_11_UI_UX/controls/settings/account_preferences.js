// The server owns saved preferences. Browser storage is a cache and one-time
// migration source for this account's existing v2 chart saves only.
export class AccountPreferenceStorage {
    constructor(local,account,request=fetch){
        this.local=local;this.account=account;this.request=request;this.values=new Map();this.metadata=new Map();
        this.queue=Promise.resolve();this.loadError=null;
        this.marker='tradingbot.chart-settings.server-migrated.v1:'+account;
        this.workspaceKey='tradingbot.chart-workspace.v1:'+account;
    }
    key(symbol,timeframe){return 'tradingbot.chart-settings.v2:'+JSON.stringify([this.account,symbol,timeframe]);}
    address(key){
        if(key===this.workspaceKey)return {scope:'workspace',symbol:null,timeframe:null};
        const prefix='tradingbot.chart-settings.v2:';
        if(!key.startsWith(prefix))throw new Error('Invalid settings key');
        const value=JSON.parse(key.slice(prefix.length));
        if(!Array.isArray(value)||value.length!==3||value[0]!==this.account)throw new Error('Invalid settings account');
        const [,symbol,timeframe]=value;
        return {scope:symbol==null?'default':timeframe==null?'coin':'chart',symbol,timeframe};
    }
    cached(){
        const values=new Map();
        try{for(let i=0;i<this.local.length;i++){
            const key=this.local.key(i);
            try{this.address(key);const raw=this.local.getItem(key),v=JSON.parse(raw);
                if(v&&typeof v==='object'&&!Array.isArray(v))values.set(key,raw);
            }catch{}
        }}catch{}
        return values;
    }
    async load(){
        const legacy=this.cached();
        try{
            const response=await this.request('/api/chart_preferences',{cache:'no-store'});
            if(!response.ok)throw new Error('Could not load saved account settings.');
            const result=await response.json();
            if(!Array.isArray(result.preferences))throw new Error('Invalid saved settings response.');
            this.values.clear();this.metadata.clear();
            for(const row of result.preferences){
                const key=row.scope==='workspace'?this.workspaceKey:this.key(row.symbol,row.timeframe);
                this.address(key);this.values.set(key,JSON.stringify(row.value));this.metadata.set(key,{revision:row.revision||0,apply_to_all:row.apply_to_all===true});
            }
        }catch(error){this.loadError=error;this.values=legacy;return this;}
        let migrated=false;try{migrated=this.local.getItem(this.marker)==='true';}catch{}
        if(!migrated){
            for(const [key,value] of legacy)if(!this.values.has(key)){
                try{await this.setItem(key,value);}catch(error){this.loadError=error;}
            }
            if(!this.loadError)try{this.local.setItem(this.marker,'true');}catch{}
        }
        // Do not use stale local entries to resurrect a scope removed on
        // another client. Only the server result and explicit writes apply.
        return this;
    }
    getItem(key){return this.values.get(key)??null;}
    send(key,body){
        const address=this.address(key);
        if(this.loadError)return Promise.reject(new Error('Load saved account settings before saving changes. Reopen the chart to retry.'));
        const operation=this.queue.catch(()=>{}).then(async()=>{
            const bodyText=JSON.stringify({...address,...body});
            const response=await this.request('/api/chart_preferences',{
                method:'POST',headers:{'Content-Type':'application/json'},
                keepalive:new TextEncoder().encode(bodyText).length<60000,body:bodyText,
            });
            if(!response.ok)throw new Error('Settings could not be saved. Please retry.');
            // Finish the response before the next queued write. In particular,
            // do not retain keepalive requests across rapid settings changes.
            const result=await response.json();if(result.metadata)this.metadata.set(key,result.metadata);
        });
        this.queue=operation;return operation;
    }
    metadataFor(key){return this.metadata.get(key)||{revision:0,apply_to_all:false};}
    nextRevision(){return Math.max(0,...[...this.metadata.values()].map(v=>v.revision))+1;}
    setDefault(key,value){this.metadata.set(key,{revision:this.nextRevision(),apply_to_all:true});this.values.set(key,value);try{this.local.setItem(key,value);}catch{}return this.send(key,{value:JSON.parse(value),apply_to_all:true});}
    setItem(key,value){
        const parsed=JSON.parse(value);this.address(key);
        this.values.set(key,value);this.metadata.set(key,{revision:this.nextRevision(),apply_to_all:false});try{this.local.setItem(key,value);}catch{}
        return this.send(key,{value:parsed});
    }
    removeItem(key){
        this.address(key);this.values.delete(key);this.metadata.delete(key);try{this.local.removeItem(key);}catch{}
        return this.send(key,{remove:true});
    }
    workspace(){try{return JSON.parse(this.getItem(this.workspaceKey));}catch{return null;}}
    remember(symbol,timeframe){return this.setItem(this.workspaceKey,JSON.stringify({...this.workspace(),symbol,timeframe}));}
    setVisibility(state){const value=this.workspace();if(!value)return Promise.resolve();return this.setItem(this.workspaceKey,JSON.stringify({...value,removedFeatures:[...state.removed],hiddenFeatures:[...state.hidden],...(typeof state.hud==='boolean'?{hudVisible:state.hud}:{})}));}
    setRemovedFeatures(features){const value=this.workspace();if(!value)return Promise.resolve();return this.setItem(this.workspaceKey,JSON.stringify({...value,removedFeatures:[...features]}));}
}
