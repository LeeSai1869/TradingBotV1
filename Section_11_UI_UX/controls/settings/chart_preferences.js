// Account-owned named scopes. Existing v2 chart saves remain readable.
export class ChartPreferences {
    constructor(storage,account,baseline){this.storage=storage;this.account=account;this.baseline=structuredClone(baseline);}
    key(symbol,timeframe){return 'tradingbot.chart-settings.v2:'+JSON.stringify([this.account,symbol,timeframe]);}
    resolve(symbol,timeframe){
        for(const [scope,s,t] of [['chart',symbol,timeframe],['coin',symbol,null],['default',null,null]]){
            try{const value=JSON.parse(this.storage.getItem(this.key(s,t)));if(value&&typeof value==='object'&&!Array.isArray(value))return {value,scope};}catch{}
        }
        return {value:structuredClone(this.baseline),scope:'default'};
    }
    read(symbol,timeframe){return this.resolve(symbol,timeframe).value;}
    address(symbol,timeframe,scope){
        if(!['chart','coin','default'].includes(scope))throw new Error('Unknown chart preference scope.');
        if(scope!=='default'&&!symbol||scope==='chart'&&!timeframe)throw new Error('Choose a chart before saving its preferences.');
        return scope==='default'?[null,null]:scope==='coin'?[symbol,null]:[symbol,timeframe];
    }
    write(symbol,timeframe,value,scope='chart'){
        return this.storage.setItem(this.key(...this.address(symbol,timeframe,scope)),JSON.stringify(value));
    }
    remove(symbol,timeframe,scope='chart'){return this.storage.removeItem(this.key(...this.address(symbol,timeframe,scope)));}
}
