// Browser-local chart styles. The old global preference is a read-only migration baseline.
export class ChartPreferences {
    constructor(storage,account,baseline){this.storage=storage;this.account=account;this.baseline=structuredClone(baseline);}
    key(symbol,timeframe){return 'tradingbot.chart-settings.v2:'+JSON.stringify([this.account,symbol,timeframe]);}
    read(symbol,timeframe){
        try{const value=JSON.parse(this.storage.getItem(this.key(symbol,timeframe)));if(value&&typeof value==='object'&&!Array.isArray(value))return value;}catch{}
        return structuredClone(this.baseline);
    }
    write(symbol,timeframe,value){
        if(!symbol||!timeframe)throw new Error('Choose a chart before saving its preferences.');
        this.storage.setItem(this.key(symbol,timeframe),JSON.stringify(value));
    }
}
