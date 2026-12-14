// Each output owns its presentation. This catalog also drives the settings rows.
export const FEATURE_STYLES = {
    'Momentum Indicator': {connected:true,outputs:[
        ['momentum_buy','BUY','#26a69a','marker'],['momentum_sell','SELL','#ef5350','marker'],
    ]},
    'Support / Resistance': { connected: true, outputs: [
        ['support_zones','Support zones','#26a69a','zone'],['resistance_zones','Resistance zones','#ef5350','zone'],
        ['inst_support_zones','Institutional support','#38bdf8','zone'],['inst_resistance_zones','Institutional resistance','#f59e0b','zone'],
    ] },
    Confidence: {connected:true,outputs:[['confidence_buy','BUY confidence score','#26a69a','evidence'],['confidence_sell','SELL confidence score','#ef5350','evidence']]},
    Opportunity: {connected:true,outputs:[...['buy','sell'].flatMap(side=>[1,2,3].map(layer=>[`opportunity_${side}_${layer}`,`${side==='buy'?'Sell / resistance':'Buy / support'} area ${layer}`,side==='buy'?'#ef5350':'#26a69a','zone']))]},
    Liquidity: {connected:true,outputs:[
        ['liquidity_bids','Resting perpetual bids','#26a69a','profile'],
        ['liquidity_asks','Resting perpetual asks','#ef5350','profile'],
        ['liquidity_heatmap','Observed depth heatmap','#748298','profile'],
    ]},
    'Chart liquidity': {connected:true,outputs:[
        ...['prior','internal','external'].flatMap(group=>['high','low'].map(side=>[`chart_liquidity_${group}_${side}`,`${group==='prior'?'Prior-window':group==='internal'?'Internal':'External'} ${side}`,side==='high'?'#ef5350':'#26a69a','liquidityLevel'])),
    ]},
    'Order Blocks': {connected:true,outputs:[
        ...['1h','4h'].flatMap(tf=>['ob','breaker'].flatMap(kind=>['bull','bear'].map(side=>[`strict_${tf}_${side}_${kind}_zones`,`${tf.toUpperCase()} Strict ${side==='bull'?'bullish':'bearish'} ${kind==='ob'?'order blocks':'breakers'}`,side==='bull'?'#26a69a':'#ef5350','zone']))),
        ...['normal','strict'].flatMap(level=>['ob','breaker'].flatMap(kind=>['bull','bear'].map(side=>[`${level}_${side}_${kind}_zones`,`${level==='strict'?'Strict ':''}${side==='bull'?'Bullish':'Bearish'} ${kind==='ob'?'order blocks':'breakers'}`,side==='bull'?'#26a69a':'#ef5350','zone']))),
    ]},
    'Market Structure': {connected:true,outputs:[
        ['structure_range_zones','Established range band','#748298','zone'],
        ['protected_high','Protected high (PH)','#ef5350','structureTag'],
        ['protected_low','Protected low (PL)','#26a69a','structureTag'],
        ['latest_confirmed_pivot_high','Swing high (SH)','#f59e0b','structureTag'],
        ['latest_confirmed_pivot_low','Swing low (SL)','#38bdf8','structureTag'],
        ['structure_high_trendline','Confirmed-high trend line','#f59e0b','structureLine'],
        ['structure_low_trendline','Confirmed-low trend line','#38bdf8','structureLine'],
        ['candidate_high_tag','Candidate high (CH)','#e879f9','structureTag'],
        ['candidate_low_tag','Candidate low (CL)','#a78bfa','structureTag'],
    ] },
    FVG: { connected: true, outputs: [
        ['bull_fvg_zones','Bullish FVG','#26a69a','zone'],['bear_fvg_zones','Bearish FVG','#ef5350','zone'],
        ...['4h','1d','1w'].flatMap(tf=>[[`bull_fvg_${tf}_zones`,`${tf.toUpperCase()} bullish FVG`,'#26a69a','zone'],[`bear_fvg_${tf}_zones`,`${tf.toUpperCase()} bearish FVG`,'#ef5350','zone']]),
    ] },
    EMA: { connected: true, outputs: [
        ["ema7", "EMA 7", "#f5c542"], ["ema25", "EMA 25", "#e747ae"],
        ["ema50", "EMA 50", "#ad83f5"], ["ema100", "EMA 100", "#60ab64"],
        ["ema200", "EMA 200", "#4b7bff"], ["ema300", "EMA 300", "#f18a35"],
    ] },
    WMA: { connected: true, outputs: [["wma50", "WMA 50", "#38bdf8"]] },
    RSI: { connected: true, outputs: [["rsi", "RSI", "#ad83f5"]] },
    ADX: { connected: true, outputs: [
        ["adx", "ADX", "#f5c542"],
    ] },
    DI: { connected: true, outputs: [
        ["di_plus", "+DI", "#26a69a"],
        ["di_minus", "−DI", "#ef5350"], ["di_spread", "DI spread", "#4b7bff"],
        ["di_direction", "DI direction", "#ad83f5"],
        ["di_dominance", "DI dominance", "#f59e0b"],
    ] },
    ATR: { connected: true, outputs: [["atr", "ATR", "#f18a35"], ["atr_ma", "ATR average", "#4b7bff"]] },
    Volume: { connected: true, outputs: [["volume", "Volume", "#26a69a", "histogram"], ["volume_ma", "Volume average (SMA)", "#f5c542"], ["volume_usdt", "USDT turnover line (separate scale)", "#63a9ff"]] },
    'Volume Profile': { connected: true, outputs: [
        ['vp_poc','Point of control (POC)','#f5c542'],
        ['vp_va_high','Value area high (VAH)','#38bdf8'],['vp_va_low','Value area low (VAL)','#38bdf8'],
        ['vp_histogram','Volume by price','#748298','profile'],
        ['vp_hvn_nodes','High-volume nodes','#26a69a','profile'],
        ['vp_lvn_nodes','Low-volume nodes','#ef5350','profile'],
    ] },
    VWAP: { connected: true, outputs: [
        ["vwap", "VWAP", "#f5c542"], ["vwap_upper1", "Upper band 1", "#26a69a"],
        ["vwap_upper2", "Upper band 2", "#60ab64"], ["vwap_lower1", "Lower band 1", "#ef5350"],
        ["vwap_lower2", "Lower band 2", "#e747ae"],
    ] },
};

export function normalizeStyles(value = {}) {
    const result = {};
    for (const feature of Object.values(FEATURE_STYLES)) {
        for (const [key, , color, presentation] of feature.outputs) {
            const legacy=key==='vp_hvn_nodes'?(value?.vp_hvn_high?.visible?value.vp_hvn_high:value?.vp_hvn_low||value?.vp_hvn_high):key==='vp_lvn_nodes'?(value?.vp_lvn_high?.visible?value.vp_lvn_high:value?.vp_lvn_low||value?.vp_lvn_high):null;
            const input = value?.[key] || legacy || {};
            result[key] = {
                visible: typeof input.visible === "boolean" ? input.visible : ["ema50","momentum_buy","momentum_sell","confidence_buy","confidence_sell"].includes(key),
                color: /^#[0-9a-f]{6}$/i.test(input.color) ? input.color : color,
                width: [1,2,3,4].includes(input.width) ? input.width : 2,
                style: (presentation==='zone'?[0,1,2,3]:[0,1,2]).includes(input.style) ? input.style : 0,
            };
            if (key.startsWith('candidate_') && presentation === 'structureTag' && typeof input.visible !== 'boolean') {
                result[key].visible = ['structure_range_zones', 'protected_high', 'protected_low',
                    'latest_confirmed_pivot_high', 'latest_confirmed_pivot_low'].some(output => value?.[output]?.visible === true);
            }
            if (presentation === 'structureLine' && typeof input.visible !== 'boolean') {
                result[key].visible = value?.[key === 'structure_high_trendline' ? 'latest_confirmed_pivot_high' : 'latest_confirmed_pivot_low']?.visible === true;
            }
            if (key === 'volume_usdt' && typeof input.visible !== 'boolean') {
                result[key].visible = false;
            }
            if(key==='volume_ma'){
                result[key].source=input.source==='chart'?'chart':'stored';
                result[key].period=Number.isInteger(input.period)&&input.period>=1&&input.period<=500?input.period:20;
            }
            if (key === 'volume') {
                result[key].presentation = input.presentation === 'line' ? 'line' : 'histogram';
                result[key].downColor = /^#[0-9a-f]{6}$/i.test(input.downColor) ? input.downColor : '#ef5350';
            }
            if(presentation==='zone')result[key].scores=typeof input.scores==='boolean'?input.scores:true;
            if(['zone','profile'].includes(presentation))result[key].opacity=Number.isFinite(input.opacity)?Math.max(0,Math.min(100,input.opacity)):(presentation==='profile'?65:20);
            if(['inst_support_zones','inst_resistance_zones'].includes(key))result[key].higher=typeof input.higher==='boolean'?input.higher:true;
            if(['support_zones','resistance_zones','inst_support_zones','inst_resistance_zones'].includes(key))result[key].dualColor=/^#[0-9a-f]{6}$/i.test(input.dualColor)?input.dualColor:'#eab308';
            if(key.startsWith('opportunity_')){
                const oldColor=key.startsWith('opportunity_buy_')?'#26a69a':'#ef5350';
                if(input.opacity===undefined&&input.color===oldColor)result[key].color=color;
                result[key].labels=typeof input.labels==='boolean'?input.labels:true;
                result[key].compactVersion=1;
                result[key].reference=input.compactVersion===1&&typeof input.reference==='boolean'?input.reference:false;
                result[key].returns=typeof input.returns==='boolean'?input.returns:false;
                result[key].feeBps=Number.isFinite(input.feeBps)?Math.max(0,Math.min(100,input.feeBps)):4;
                result[key].slippageBps=Number.isFinite(input.slippageBps)?Math.max(0,Math.min(100,input.slippageBps)):2;
            }
            if(key==='liquidity_bids')result[key].details=typeof input.details==='boolean'?input.details:true;
            if(key==='vp_histogram'||key==='liquidity_bids'){
                result[key].lengthPercent=Number.isFinite(input.lengthPercent)?Math.max(10,Math.min(80,input.lengthPercent)):45;
            }
            if(key.startsWith('momentum_')) {
                result[key].shape=['arrowUp','arrowDown','circle','square'].includes(input.shape)?input.shape:(key==='momentum_buy'?'arrowUp':'arrowDown');
                result[key].label=typeof input.label==='boolean'?input.label:true;
            }
        }
    }
    return result;
}

export function migrateStyles(value) {
    if (value?.outputs) return normalizeStyles(value.outputs);
    const migrated = normalizeStyles();
    if (!value || !Array.isArray(value.periods)) return migrated;
    for (const [key] of FEATURE_STYLES.EMA.outputs) {
        migrated[key] = { visible: value.periods.includes(Number(key.slice(3))),
            color: value.color, width: value.width, style: value.style };
    }
    return normalizeStyles(migrated);
}
