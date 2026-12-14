// Account-owned chart preferences. Runner policies remain owned by Core.
import { FEATURE_STYLES, migrateStyles } from "./feature_styles.js";
import {hiddenFeatures,changeFeature,renderLegend} from "./feature_legend.js";
import {normalizeHud} from "../workspace/preferences.js";
import {renderHudSettings} from "../workspace/settings.js";
import * as admin from "./admin_controls.js";
import {normalizeMomentum,SOUNDS} from '../../overlays/markers/preferences.js';
import {renderNotificationSettings,renderSoundSettings,renderCoinDelivery} from '../alerts/index.js';
import {renderAdcnMemory} from './adcn.js';
import {normalizeSessionBreaks,ZONES,SESSIONS,SESSION_FEATURE} from '../../overlays/session_breaks/preferences.js';
import {normalizeCandleStyle} from './candle_style.js';
import {SessionVisibility} from './session_visibility.js';
let sessionVisibility=new SessionVisibility();
import {levelSnapshot,LEVELS as LIQUIDITY_LEVELS} from '../../overlays/chart_liquidity/model.js';
import {ChartPreferences} from './chart_preferences.js';
import {AccountPreferenceStorage} from './account_preferences.js';
export const name = "settings";
let preferences,accountStorage,saveStatus,saveSequence=0,saveFailed=false,scope='';
export function rememberedChart(){return accountStorage?.workspace();}
function persistenceStatus(text){if(saveStatus){saveStatus.textContent=text==='Settings saved'?'':text;saveStatus.hidden=!saveStatus.textContent;}}
function autoSave(work){
    const sequence=++saveSequence;persistenceStatus('Saving settings…');
    Promise.resolve(work).then(()=>{if(sequence===saveSequence)persistenceStatus(saveFailed?'Settings not saved — retry with Save these settings.':accountStorage?.loadError?'Saved settings could not be loaded — reopen the chart to retry.':'Settings saved');},()=>{
        saveFailed=true;persistenceStatus('Settings not saved — retry with Save these settings.');
    });
}
function persistChart(){
    const {symbol,timeframe}=window.DataCache;if(!symbol||!timeframe)return;
    autoSave(preferences.write(symbol,timeframe,validated(saved),'chart'));
}
function restoreChart(){
    const {symbol,timeframe}=window.DataCache;
    if(!symbol||!timeframe)return;
    const next=JSON.stringify([symbol,timeframe]);if(next===scope)return;scope=next;
    if(dialog?.open)dialog.close();
    saved=validated(preferences.read(symbol,timeframe));apply();
    window.dispatchEvent(new Event('chart-settings-change'));
    autoSave(accountStorage.remember(symbol,timeframe));
}
const PERIODS = [7, 25, 50, 100, 200, 300];
const defaults = { candles: true, markers: true, ema: true };
let saved = { ...defaults }, draft, dialog, content, sidebar, tabs;
let featureTab = "Style";
let section = "general", item = "Chart", registry = null, registryError = "";
const selectedCoins = new Set();
const sections = {
    general: ["Chart", "Account"], inputs: ["Overview"],
    features: [ "Sessions & Daily Separator", "ADCN Memory", "EMA", "WMA", "RSI", "ADX", "DI", "ATR", "Volume", "Volume Profile", "VWAP", "Market Structure", "Support / Resistance", "FVG", "Order Blocks", "Liquidity", "Chart liquidity", "Confidence", "Opportunity", "Momentum Indicator"],
    notifications:["Delivery"], sounds:["Audio"], hud: ["Comparison"], candles: ["Display"], timeframes: ["Downloads"],
    coins: ["Approved", "Inactive", "Disapproved", "Ineligible", "Pending", "Staged"],
};
const titles = { general: "General", inputs: "Inputs", features: "Features",
    notifications:"Notifications", sounds:"Sounds", hud: "HUD", candles: "Candles", timeframes: "Timeframes", coins: "Coins" };

function validated(value) {
    const result = { ...defaults };
    if (!value || typeof value !== "object") value = {};
    for (const key of ["candles", "markers", "ema"]) {
        if (typeof value[key] === "boolean") result[key] = value[key];
    }
    result.outputs = migrateStyles(value);
    result.candleStyle=normalizeCandleStyle(value.candleStyle);
    result.sessionBreaks=normalizeSessionBreaks(value.sessionBreaks);
    result.hiddenFeatures=hiddenFeatures(value.hiddenFeatures,result.outputs,result.sessionBreaks.sessions);
    result.hud = normalizeHud(value.hud);
    result.momentumSounds=normalizeMomentum(value.momentumSounds);
    const lower=Number(value.rsiLevels?.lower??30), upper=Number(value.rsiLevels?.upper??70);
    result.rsiLevels = Number.isFinite(lower) && Number.isFinite(upper) && lower>=0 && upper<=100 && lower<upper?{lower,upper}:{lower:30,upper:70};
    return result;
}

function apply() {
    const view=sessionVisibility.apply(saved);
    const config = window.Composer.config;
    config.hud = view.hud;
    config.momentumSounds=view.momentumSounds;
    config.rsiLevels = view.rsiLevels;
    config.display = { ...config.display, candles: view.candles, markers: view.markers, ema50: view.ema };
    config.featureStyles = view.outputs;
    config.candleStyle=view.candleStyle;
    config.sessionBreaks=view.sessionBreaks;
    config.ema = { periods: PERIODS.filter(p => view.outputs[`ema${p}`].visible) };
    config.hiddenFeatures=view.hiddenFeatures;
    renderLegend(view,changeDisplayedFeature);
}

function changeDisplayedFeature(feature,action){
    sessionVisibility.change(feature,action);
    const next=action==='hide'||action==='show'&&!saved.hiddenFeatures?.[feature]?.length?saved:changeFeature(saved,feature,action);
    saved=next;apply();window.dispatchEvent(new Event('chart-settings-change'));
    autoSave(accountStorage.setVisibility(sessionVisibility));
    requestAnimationFrame(()=>{
        const row=[...document.querySelectorAll('.feature-legend-row,.indicator-pane-header')].find(node=>node.dataset.feature===feature);
        (row?.querySelector('[data-feature-toggle]')||document.querySelector('#feature-legend button'))?.focus();
    });
}

function el(tag, text, parent, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    if (parent) parent.append(node);
    return node;
}
function note(text) { el("p", text, content, "settings-note"); }
function toggle(label, key, parent = content) {
    const row = el("label", "", parent, "settings-row");
    el("span", label, row);
    const input = el("input", "", row);
    input.type = "checkbox"; input.role = "switch"; input.checked = draft[key];
    input.addEventListener("change", () => { draft[key] = input.checked; });
}
function reserved(label, explanation) {
    const row = el("div", "", content, "settings-row");
    el("span", label, row);
    const control = el("button", "Not connected yet", row);
    control.disabled = true;
    note(explanation);
}
function renderFeature() {
    if(item==='Sessions & Daily Separator'){
        const table=el('div','',content,'settings-style-table');
        const heading=el('div','',table,'settings-style-row settings-style-heading');
        for(const label of ['Display','Color','Width','Line style'])el('span',label,heading);
        for(const [id,definition] of Object.entries(SESSIONS)){
            const state=draft.sessionBreaks.sessions[id],row=el('div','',table,'settings-style-row');
            const name=el('label','',row,'settings-output-name');
            const check=el('input','',name);check.type='checkbox';check.checked=state.visible;
            check.setAttribute('aria-label',`${definition.label} Display`);
            check.onchange=()=>{state.visible=check.checked;};el('span',definition.label,name);
            const color=el('input','',row);color.type='color';color.value=state.color;
            color.setAttribute('aria-label',`${definition.label} Separator color`);color.oninput=()=>{state.color=color.value;};color.onchange=color.oninput;
            for(const [key,label,options] of [['width','Separator width',[[1,'1 px'],[2,'2 px'],[3,'3 px'],[4,'4 px']]],['style','Separator line style',[['solid','Solid'],['dotted','Dotted'],['dashed','Dashed']]]]){
                const input=el('select','',row);input.setAttribute('aria-label',`${definition.label} ${label}`);
                for(const [value,text] of options){const option=el('option',text,input);option.value=value;}
                input.value=state[key];input.onchange=()=>{state[key]=key==='width'?Number(input.value):input.value;};
            }
            name.title=id==='daily'?'New calendar day':`${definition.timezone} · ${definition.start/60}:00–${definition.end/60}:00 local time`;
        }
        const row=el('label','Daily separator timezone ',content,'settings-row'),zone=el('select','',row);zone.setAttribute('aria-label','Session timezone');
        for(const tz of ZONES){const option=el('option',tz,zone);option.value=tz;}zone.value=draft.sessionBreaks.timezone;zone.onchange=()=>draft.sessionBreaks.timezone=zone.value;
        note('Select the separators you want to display. Unchecking one preserves its color, width and line style.');
        note('Session opening and closing lines follow each city’s local time and daylight saving. Separators appear across all panes on intraday charts.');return;
    }

    if(item==='ADCN Memory'){void renderAdcnMemory(content);return;}
    if(featureTab==='Data'&&!['Liquidity','Confidence','Opportunity'].includes(item))featureTab='Display';
    if(item==='Confidence'&&featureTab==='Style')featureTab='Display';
    const feature = FEATURE_STYLES[item];
    const subnav = el("nav", "", content, "settings-subtabs");
    subnav.setAttribute("aria-label", `${item} options`);
    for (const title of (item==='Confidence'?["Display","Data"]:['Liquidity','Opportunity'].includes(item)?["Display", "Style", "Data"]:["Display", "Style"])) {
        const button = el("button", title, subnav);
        button.setAttribute("aria-pressed", String(featureTab === title));
        button.onclick = () => {
            featureTab = title; render();
            content.querySelector(`[aria-pressed="true"]`).focus();
        };
    }
    if(['Confidence','Opportunity'].includes(item)&&featureTab==='Data'){
        const bar=window.DataCache?.bars?.filter(b=>!b.provisional).at(-1);
        const anchor=bar?.signal_context;
        const packet=item==='Confidence'?(anchor?.confidence||bar?.confidence):(anchor?.opportunity||bar?.opportunity);
        if(anchor?.storage)note(`Decision snapshot: ${anchor.storage.status}${anchor.storage.provenance?' · '+anchor.storage.provenance:''}. Reference: ${anchor.reference_basis||'signal candle close'}.`);
        if(anchor?.storage?.display_costs_repriced)note('Saved geometry and confidence; returns are repriced using your current cost settings. The stored snapshot is unchanged.');
        if(anchor)note(`Anchored ${anchor.side} point: ${anchor.entry} · ${new Date(anchor.available_ms??anchor.open_time).toISOString()} · ${anchor.state}. Targets and scores are fixed at that point.`);
        note(`${item}: ${packet?.status||'awaiting closed features'}. These are conditional scores/scenarios, not probabilities or executed trades.`);
        if(!packet)return;
        const table=el('table','',content);
        if(item==='Confidence'){
            for(const [mode,groups] of [['continuation',packet.continuation?.groups||packet.groups||[]],['reversal',packet.reversal?.groups||[]]])for(const group of groups){
                const row=el('tr','',table);el('th',mode+' · '+group.name,row);
                el('td',`BUY ${group.buy_points.toFixed(1)} / SELL ${group.sell_points.toFixed(1)} · cap ${group.weight} · coverage ${Math.round(group.coverage*100)}%`,row);
            }
            note(packet.scope);
        }else{
            for(const [role,areas] of Object.entries(packet.areas||{})){
                let row=el('tr','',table);el('th',role==='resistance'?'Red sell / resistance areas':'Green buy / support areas',row);
                el('td',`Frozen anchor ${packet.entry} · ${areas.length} known areas`,row);
                for(const [index,area] of areas.entries()){
                    row=el('tr','',table);el('th',`Area ${index+1}`,row);
                    const outcome=area.outcomes?.[anchor?.side];
                    const amount=Number.isFinite(outcome?.net_low)&&Number.isFinite(outcome?.net_high)?`${outcome.net_low.toFixed(2)}% to ${outcome.net_high.toFixed(2)}%`:'unavailable';
                    const progress=anchor?.area_progress?.[role]?.[index];
                    el('td',`${area.low}–${area.high} · net from anchor ${amount} · ${progress?.crossed?'crossed':progress?.touched?'tested':'not yet tested'} · ${area.families.join(', ')} · geometry ${area.geometry_source?.source||'older snapshot'}${area.modeled?' (modeled)':''} · score ${area.confluence_families??area.families.length}F`,row);
                }
            }
            if(packet.inputs){
                note(`Source timeframe: ${packet.inputs.timeframe||'unspecified'} · ${packet.inputs.scope}. Inventory: ${packet.inputs.inventory_status}.`);
                note('Geometry priority: S/R, then FVG, then OB/breaker. Native zones retain their full bounds. Only a cluster of at least three distinct feature families can form a modeled 1-ATR fallback zone. The same 2-ATR clearance applies from the decision candle and between bands.');
                const details=el('details','',content);el('summary','Sources and area selection',details);
                for(const record of packet.audit||[])el('p',`${record.source}: ${record.low}–${record.high} · ${record.reason.replaceAll('_',' ')}${record.layer?` · layer ${record.layer}`:''}`,details);
                if(packet.audit_truncated)el('p','Additional source records omitted from this bounded report.',details);
            }
            note(packet.interpretation);
        }
        return;
    }
    if(item==='Liquidity'&&featureTab==='Data'){
        const snapshot=window.DataCache?.liquidity,latest=snapshot?.latest;
        const current=snapshot?.status==='live'&&latest&&Date.now()>=latest.available_ms&&Date.now()>=latest.book_received_ms&&Date.now()-latest.book_received_ms<=10000&&Date.now()-latest.available_ms<=10000?latest:null;
        el('h4','Live liquidity observations',content);
        note(`Recorder: ${!current&&snapshot?.status==='live'?'stale':snapshot?.status||'not loaded'}${snapshot?.reason?' — '+snapshot.reason:''}. Binance USDT perpetuals; candles remain spot.`);
        if(!current){note('Enable bids, asks or heatmap in Display, apply, then reopen Data. A stale or synchronizing recorder has no current readings.');return;}
        const rows=[['Observed at',new Date(current.book_received_ms).toISOString()],['Bid / ask coverage (bps)',`${current.coverage?.bid_bps?.toFixed(1)??'unknown'} / ${current.coverage?.ask_bps?.toFixed(1)??'unknown'}`],
            ['Spread (bps)',current.metrics?.spread_bps],['Open interest',current.context?.open_interest],['Funding rate',current.context?.funding_rate],
            ['Mark / index basis (bps)',current.analytics?.mark_index_basis_bps],['OI change 5m (%)',current.analytics?.open_interest_change_5m_pct],
            ['CVD since continuous recording (USDT)',current.analytics?.cvd_since_continuity_usdt],['Microstructure regime (heuristic)',current.analytics?.microstructure_regime],
            ['Bid persistence ≥30s (share)',current.analytics?.bid_persistent_30s_share],['Ask persistence ≥30s (share)',current.analytics?.ask_persistent_30s_share]];
        for(const seconds of [60,300]){
            const flow=current.analytics?.[seconds+'s'];
            rows.push([`${seconds}s flow coverage`,flow?`${Math.round(flow.coverage*100)}%${flow.complete?'':' · warming up / partial'}`:null],
                [`${seconds}s delta (USDT)`,flow?.delta_usdt],[`${seconds}s buy / sell absorption evidence`,flow?.complete?`${flow.buy_absorption_evidence?'yes':'no'} / ${flow.sell_absorption_evidence?'yes':'no'}`:null]);
        }
        const table=el('table','',content);
        for(const [label,value] of rows){const row=el('tr','',table);el('th',label,row);el('td',value===undefined||value===null?'Unavailable':typeof value==='number'?value.toLocaleString(undefined,{maximumFractionDigits:6}):String(value),row);}
        note('Values are the latest stored observation, not predictions. Sampled persistence is not individual-order lifetime. Missing depth and incomplete flow remain unavailable. Refresh reads the existing combined chart feed.');
        const refresh=el('button','Refresh liquidity readings',content);refresh.onclick=async()=>{try{await window.DataCache.refreshStored();render();}catch(error){note(error.message);}};
        return;
    }
    if(item==='Momentum Indicator') {
        toggle('Show Momentum Indicator','markers');
        note('BUY/SELL markers use current closed-candle decisions. Notifications and Sounds have separate Features pages and do not depend on marker visibility.');
    }
    if (item === "EMA") toggle("Show EMA", "ema");
    else if(item!=='Liquidity')note(`${item} reads the same combined stored bars as the chart. Missing values remain blank until calculated.`);
    if(item==='Chart liquidity'){
        note('Candle-inferred references from the latest closed candle on the selected timeframe. These are existing prior-window, internal and external high/low measurements—not observed orders, measured stop quantities or a persistent equal-high/low pool map. Rays begin when that candle closes. Off-scale levels do not force autoscale. Select a different timeframe to inspect its levels; no additional feed is started.');
        const data=window.DataCache,snapshot=levelSnapshot({...data,bars:data.renderBars},Object.fromEntries(LIQUIDITY_LEVELS.map(([key])=>[key,{...draft.outputs[key],visible:true}])));
        note(snapshot.status==='ready'?`Stored ${data.timeframe} references, known at ${new Date(snapshot.availableMs).toISOString()}: `+snapshot.levels.map(level=>`${level.label}: ${level.price}`).join(' · '):snapshot.status);
    }
    if(item==='Liquidity')note('Observed Binance USDT perpetual orders in USDT, shown against spot candles. The independent recorder must be running. Depth is cancellable and snapshot-limited; stale books are hidden. Hover bands for amounts. This is not a liquidation-position estimate. Collection starts now; no candle-derived history is substituted.');
    if(item==='Confidence')note('Directional evidence scores /100, not win probabilities. Missing evidence reduces coverage; below 75% coverage is insufficient. Continuation and reversal evidence are separate. Each side selects its setup from candle geometry and price context, not from a BUY/SELL bonus. Closed chart timeframe only; signals are unchanged.');
    if(item==='Opportunity')note('Up to three opportunity bands per side, not promised profit. Narrow source cores retain bounds; broad zones remain context. Isolated references get explicitly modeled, price-capped bands. Returns span the near and far edges. Amounts are relative to the fixed decision-candle price; legacy invalidation and reward/risk are auxiliary model estimates; fees/slippage are assumptions and funding is excluded. Missing targets remain absent.');
    if(item==='FVG')note('Gaps remain visible until their source candle invalidates them. 4H, 1D and 1W overlays appear on their own and lower timeframes, after the source candle closes. They require stored source candles/features; enabling the display does not activate downloads.');
    if(item==='Order Blocks')note('Zones retain their identity until invalidation. The 1H and 4H controls project strict bullish/bearish order blocks and breakers onto their own and lower timeframes, only after the source candle closes. Stored source features are required; enabling a display does not activate downloads or calculations. Strength is formation displacement in ATR units, not a probability. A return touch must occur after formation or breaker promotion.');
    if(['FVG','Support / Resistance'].includes(item))note('Score labels show the latest available calculated value, not a probability. FVG uses reaction score; support/resistance uses the zone score. Unavailable historical scores are marked explicitly. Enable the corresponding zone as well as its score label.');
    if(item==='Volume Profile')note('POC, VAH and VAL plot each candle’s calculated values, like VWAP. Filled node bars stay on the side, span their full price ranges, and have separate opacity controls.');
    if(item==='Volume'){
        const average=draft.outputs.volume_ma;
        const sourceRow=el('label','Average source ',content,'settings-row'),source=el('select','',sourceRow);source.setAttribute('aria-label','Volume average source');
        for(const [value,label] of [['stored','Stored feature (default SMA 20)'],['chart','Custom chart SMA']]){const option=el('option',label,source);option.value=value;}
        source.value=average.source;
        const periodRow=el('label','Average period (candles) ',content,'settings-row'),period=el('input','',periodRow);period.type='number';period.min=1;period.max=500;period.step=1;period.value=source.value==='chart'?average.period:20;period.disabled=source.value!=='chart';period.setAttribute('aria-label','Volume average period');
        source.onchange=()=>{average.source=source.value;period.disabled=source.value!=='chart';period.value=source.value==='chart'?average.period:20;};
        period.onchange=()=>{average.period=Number(period.value);};
        note('Bars show the amount traded in the coin, not a percentage. Yellow is the volume SMA and uses the same scale as the bars. Blue is a separate USDT turnover line on the left scale; disable that output if you want bars and their average only.');
        note('The stored default is a 20-candle SMA. A custom chart period affects display only; stored features and strategy calculations remain unchanged. USDT turnover uses stored quote volume where available, otherwise an OHLC-based estimate.');
    }
    const selection=el('div','',content,'settings-selection');
    for(const [label,visible] of [['Select all',true],['Deselect all',false]]) {
        const button=el('button',label,selection);
        button.onclick=()=>{
            for(const [key] of feature.outputs)draft.outputs[key].visible=visible;
            if(item==='EMA' && visible)draft.ema=true;
            if(item==='Momentum Indicator'&&visible)draft.markers=true;
            render();
        };
    }
    if(item==='RSI') {
        const row=el('div','',content,'settings-row');
        for(const key of ['lower','upper']) {
            const label=el('label',`${key==='lower'?'Lower':'Upper'} reference level `,row), input=el('input','',label);
            input.type='number';input.min=0;input.max=100;input.value=draft.rsiLevels[key];
            input.setAttribute('aria-label',`RSI ${key} reference level`);input.onchange=()=>{draft.rsiLevels[key]=Number(input.value);};
        }
    }
    if (featureTab === "Display") {
        if (item === 'Market Structure') {
            note('PH/PL show current protected prices; arrows indicate off-screen levels. Trend lines join confirmed swing origins. The band appears only for a valid established range, not every trend. Only the current pending candidate is shown; a new extreme replaces it.');
        }
        for (const [key, label,,presentation] of feature.outputs) {
            if(item==='Volume Profile'&&(key==='vp_poc'||key==='vp_histogram'))el('h4',presentation==='profile'?'Histogram bars':'Per-candle lines',content);
            const row = el("label", "", content, "settings-row");
            el("span", label, row);
            const check = el("input", "", row); check.type = "checkbox";
            check.checked = draft.outputs[key].visible;
            check.disabled = !feature.connected;
            check.onchange = () => { draft.outputs[key].visible = check.checked; };
        }
        if(['FVG','Support / Resistance','Order Blocks','Opportunity'].includes(item)){
            el('h4','Score labels',content);
            const selection=el('div','',content,'settings-selection');
            for(const [label,enabled] of [['Select all scores',true],['Deselect all scores',false]]){
                const button=el('button',label,selection);
                button.onclick=()=>{for(const [key] of feature.outputs)draft.outputs[key].scores=enabled;render();};
            }
            for(const [key,label] of feature.outputs){
                const row=el('label',`${label} show scores `,content,'settings-row');
                const input=el('input','',row);input.type='checkbox';input.checked=draft.outputs[key].scores;
                input.setAttribute('aria-label',`${label} show scores`);
                input.onchange=()=>{draft.outputs[key].scores=input.checked;};
            }
        }
        if(item==='Opportunity'){
            for(const [key,label] of [['labels','Show OZ labels'],['returns','Show return percentages'],['reference','Show anchored decision price']]){
                const row=el('label',label,content,'settings-row'),input=el('input','',row);input.type='checkbox';
                input.checked=draft.outputs.opportunity_buy_1[key];
                input.onchange=()=>{for(const [output] of feature.outputs)draft.outputs[output][key]=input.checked;};
            }
            note('OZ score labels use the saved distinct-family confluence count: 2F means two feature families, not a win probability. Enable Show OZ labels to display them. Score toggles are independent of return percentages.');
            note('Both sides freeze at the decision candle: three red sell/resistance areas above and three green buy/support areas below, when available. After BUY, above is opportunity and below is adverse; after SELL, below is opportunity and above is adverse. A closed break beyond an area advances its next-area indicator; prices and geometry do not move.');
        }
        if(item==='Support / Resistance'){
            for(const side of ['support','resistance']){
                const key=`inst_${side}_zones`,row=el('label',`Project institutional ${side} from all higher timeframes`,content,'settings-row');
                const input=el('input','',row);input.type='checkbox';input.checked=draft.outputs[key].higher;
                input.onchange=()=>{draft.outputs[key].higher=input.checked;};
            }
            note('Institutional overlays retain their original dynamic-zone origin. Scores accumulate recorded tests and need not change without another interaction. Gold means the zone has appeared on both sides of closed price. Origin extension is retrospective; scores are latest calculated values, not scores at birth. Projection reads stored features and does not enable downloads.');
        }
        if(item==='Liquidity'){
            const row=el('label','Show feed health and rolling flow',content,'settings-row');
            const input=el('input','',row);input.type='checkbox';input.checked=draft.outputs.liquidity_bids.details;
            input.onchange=()=>{draft.outputs.liquidity_bids.details=input.checked;};
        }
        note("Display choices use existing stored values; calculation periods and inputs stay unchanged.");
        return;
    }
    if(item==='Opportunity'){
        for(const [key,label] of [['feeBps','Fee per side (bps)'],['slippageBps','Slippage per side (bps)']]){
            const row=el('label',label,content,'settings-row'),input=el('input','',row);
            input.type='number';input.min=0;input.max=100;input.step=.1;input.value=draft.outputs.opportunity_buy_1[key];
            input.onchange=()=>{for(const [output] of feature.outputs)draft.outputs[output][key]=Number(input.value);};
        }
    }
    if(item==='Support / Resistance'){
        for(const side of ['support_zones','resistance_zones','inst_support_zones','inst_resistance_zones']){
            const row=el('label',`${side.replaceAll('_',' ')} dual-role color`,content,'settings-row');
            const input=el('input','',row);input.type='color';input.value=draft.outputs[side].dualColor;
            input.oninput=()=>{draft.outputs[side].dualColor=input.value;};
        }
    }
    if(item==='Volume Profile'||item==='Liquidity'){
        const profileKey=item==='Volume Profile'?'vp_histogram':'liquidity_bids';
        for(const [key,label,min,max] of [['lengthPercent','Profile bar length (% of chart)',10,80]]){
            const row=el('label',label+' ',content,'settings-row'),input=el('input','',row);
            input.type='number';input.min=min;input.max=max;input.step=1;input.value=draft.outputs[profileKey][key];input.setAttribute('aria-label',label);
            input.onchange=()=>{draft.outputs[profileKey][key]=Math.max(min,Math.min(max,Number(input.value)||min));};
        }
    }
    if (item === 'Volume') {
        const volume = draft.outputs.volume;
        const display = el('label', 'Volume display ', content, 'settings-row');
        const select = el('select', '', display);
        select.setAttribute('aria-label', 'Volume display');
        for (const [value, label] of [['histogram', 'Bars'], ['line', 'Line']]) {
            el('option', label, select).value = value;
        }
        select.value = volume.presentation;
        select.onchange = () => { volume.presentation = select.value; render(); };
        if (volume.presentation === 'histogram') {
            const label = el('label', 'Down volume color ', content, 'settings-row');
            const input = el('input', '', label);
            input.type = 'color';
            input.value = volume.downColor;
            input.oninput = () => { volume.downColor = input.value; };
        }
    }
    if(item==='Market Structure')el('p','PH/PL use the engine’s current protected levels; arrows indicate off-screen prices. Trend lines join confirmed swing origins once known. The established range band appears only when the engine publishes a valid STRUCTURE_RANGE.',content,'settings-note');
    const table = el("div", "", content, "settings-style-table");
    const heading = el("div", "", table, "settings-style-row settings-style-heading");
    for (const title of ["Output", "Color", item==='Momentum Indicator'?"Size":"Width", item==='Momentum Indicator'?"Shape":"Line style"]) el("span", title, heading);
    for (const [key, label, , presentation = "line"] of feature.outputs) {
        const state = draft.outputs[key];
        const row = el("div", "", table, "settings-style-row");
        const name = el("label", "", row, "settings-output-name");
        const check = el("input", "", name); check.type = "checkbox";
        check.checked = state.visible; check.disabled = !feature.connected;
        check.onchange = () => { state.visible = check.checked; };
        el("span", label, name);
        const color = el("input", "", row); color.type = "color";
        color.value = state.color; color.setAttribute("aria-label", `${label} color`);
        color.oninput = () => { state.color = color.value; };
        if(key==='liquidity_heatmap'){color.disabled=true;color.title='Heatmap uses the bid and ask colors above';}
        if (presentation === 'structureTag') { el('span', '—', row); el('span', '—', row); continue; }
        if(presentation==='marker') {
            const size=el('select','',row);size.setAttribute('aria-label',`${label} size`);
            for(const n of [1,2,3,4]){const o=el('option',String(n),size);o.value=n;}
            size.value=state.width;size.onchange=()=>{state.width=Number(size.value);};
            const shape=el('select','',row);shape.setAttribute('aria-label',`${label} shape`);
            for(const value of ['arrowUp','arrowDown','circle','square']){const o=el('option',value,shape);o.value=value;}
            shape.value=state.shape;shape.onchange=()=>{state.shape=shape.value;};
            const labelToggle=el('label','Show label ',content,'settings-row'), input=el('input','',labelToggle);
            input.type='checkbox';input.checked=state.label;input.setAttribute('aria-label',`${label} label`);input.onchange=()=>{state.label=input.checked;};
            continue;
        }
        if(presentation==='profile'){
            el('span',key==='liquidity_heatmap'?'Time × price':'Profile layout',row);el('span','—',row);continue;
        }
        for (const [field, title, options] of [
            ["width", "width", [[1,"1 px"],[2,"2 px"],[3,"3 px"],[4,"4 px"]]],
            ["style", "line style", presentation==='zone'?[[0,"Solid"],[1,"Dotted"],[2,"Dashed"],[3,"No border"]]:[[0,"Solid"],[1,"Dotted"],[2,"Dashed"]]],
        ]) {
            const select = el("select", "", row);
            select.setAttribute("aria-label", `${label} ${title}`);
            for (const [value, text] of options) { const option = el("option", text, select); option.value = value; }
            select.value = state[field];
            select.onchange = () => { state[field] = Number(select.value); };
            if (presentation === "histogram" && state.presentation !== "line") {
                select.disabled = true;
                select.title = "Switch Volume display to Line to edit width and line style.";
            }
        }
    }
    for(const [key,label,,presentation] of feature.outputs)if(['zone','profile'].includes(presentation)) {
        const caption=presentation==='profile'?`${label} bar opacity`:`${label} fill opacity`;
        const row=el('label',`${caption} (%) `,content,'settings-row');
        const input=el('input','',row);input.type='number';input.min=0;input.max=100;input.step=1;
        input.value=draft.outputs[key].opacity;input.setAttribute('aria-label',caption);
        input.onchange=()=>{draft.outputs[key].opacity=Math.max(0,Math.min(100,Number(input.value)||0));};
    }
    note("Each output keeps its own style. Unchecking an output preserves its color, width and line style.");
}

function render() {
    for (const tab of tabs.children) {
        tab.hidden = ["timeframes", "coins"].includes(tab.dataset.section) && !admin.isAdmin();
    }
    if (["timeframes", "coins"].includes(section) && !admin.isAdmin()) {
        section = "general"; item = "Account";
    }
    document.getElementById("settings-body").setAttribute("aria-labelledby", `settings-tab-${section}`);
    for (const tab of tabs.children) {
        const active = tab.dataset.section === section;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
    }
    sidebar.replaceChildren();
    for (const label of sections[section]) {
        const button = el("button", label, sidebar);
        button.classList.toggle("selected", item === label);
        button.setAttribute("aria-current", item === label ? "page" : "false");
        button.onclick = () => { item = label; render(); };
    }
    content.replaceChildren();
    el("div", `${titles[section]} / ${item}`, content, "settings-breadcrumb");
    el("h3", item === "Chart" ? "Chart preferences" : item, content);
    note(`Chart: ${window.DataCache.symbol} · ${window.DataCache.timeframe}`);
    if (section === "general" && item === "Account") {
        admin.account(content, render);
    } else if (section === "general") {
        toggle("Show BUY / SELL markers", "markers");
        note("Apply previews these settings on the current chart. Use Save these settings to keep them as your default, for this coin, or for this coin and timeframe. Exact chart saves override coin saves, which override defaults. Settings are saved in this browser.");
    } else if (section === "candles") {
        const nav=el('nav','',content,'settings-subtabs');
        for(const title of ['Display','Style']){const b=el('button',title,nav);b.setAttribute('aria-pressed',String(featureTab===title));b.onclick=()=>{featureTab=title;render();};}
        if(featureTab==='Display')toggle("Show candles and current-price line", "candles");
        else for(const [key,label] of Object.entries({upColor:'Bullish body',downColor:'Bearish body',wickUpColor:'Bullish wick',wickDownColor:'Bearish wick',borderUpColor:'Bullish border',borderDownColor:'Bearish border',wickVisible:'Show wicks',borderVisible:'Show borders'})){
            const row=el('label','',content,'settings-row');el('span',label,row);const input=el('input','',row);
            const check=typeof draft.candleStyle[key]==='boolean';input.type=check?'checkbox':'color';input.setAttribute('aria-label',label);
            if(check)input.checked=draft.candleStyle[key];else input.value=draft.candleStyle[key];
            input.onchange=()=>{draft.candleStyle[key]=check?input.checked:input.value;};
        }
        note("Candles and features come from the combined bar stream.");
    } else if(section==="notifications"){
        void renderNotificationSettings(content);
    } else if(section==="sounds"){
        void renderSoundSettings(content);
    } else if (section === "features") {
        renderFeature();
    } else if (section === "hud") {
        void renderHudSettings(content, draft);
    } else if (section === "timeframes") {
        admin.renderTimeframes(content, render);
    } else if (section === "coins") {
        note("Registry entries are permanent. Category changes and data deletion apply immediately and preserve these entries.");
        if (item === "Approved") note("Approved coins currently in the top 50.");
        if (item === "Inactive") note("Still approved, but manually paused, outside the eligible top 50, or beyond the active cap. Downloads and processing are paused.");
        if (item === "Ineligible") note("Rule-based exclusions from the existing registry, including memes and stablecoins.");
        if (registryError) {
            note(registryError);
            const retry = el("button", "Retry loading registry", content); retry.onclick = loadRegistry;
        } else if (!registry) note("Loading coin registry…");
        else {
            const rows = registry[item.toLowerCase()] || [];
            el("p", `${rows.length} coins`, content, "settings-note");
            const count = el("p", `${selectedCoins.size} selected`, content, "settings-note");
            const selection = el("button", rows.length && rows.every(coin => selectedCoins.has(coin.symbol)) ? "Deselect all" : "Select all", content);
            selection.disabled = !rows.length;
            selection.onclick = () => {
                const all = rows.every(coin => selectedCoins.has(coin.symbol));
                for (const coin of rows) {
                    if (all) selectedCoins.delete(coin.symbol); else selectedCoins.add(coin.symbol);
                }
                render();
            };
            if (!rows.length) note("No coins in this category.");
            for (const coin of rows) {
                const wrap=el("div","",content,"coin-delivery-row");
                const row = el("label", "", wrap, "settings-coin");
                const check = el("input", "", row); check.type = "checkbox";
                check.setAttribute("aria-label", `Select ${coin.symbol}`);
                check.checked = selectedCoins.has(coin.symbol);
                check.onchange = () => {
                    if (check.checked) selectedCoins.add(coin.symbol);
                    else selectedCoins.delete(coin.symbol);
                    render();
                };
                el("strong", coin.symbol, row);
                el("span", coin.reason || coin.note || (coin.rank ? `Rank ${coin.rank}` : ""), row);
                const delivery=el("div","",wrap,"notification-delivery");void renderCoinDelivery(delivery,coin.symbol);
            }
        }
        admin.coinActions(content, selectedCoins, loadRegistry);
    } else {
        reserved("Input parameters", "Calculation inputs will be connected to the existing input configuration, one group at a time.");
    }
}
async function loadRegistry() {
    if (!admin.isAdmin()) return;
    registryError = ""; registry = null; if (section === "coins") render();
    try {
        const response = await fetch("/api/settings/coins", { cache: "no-store" });
        if (!response.ok) throw new Error("Cannot load coin registry. Make sure the updated UI server is running.");
        registry = await response.json();
    } catch (error) { registryError = error.message; }
    if (dialog.open && section === "coins") render();
}

export async function mount() {
    await admin.load();
    // An unowned legacy v1 key must not become every account's defaults.
    saved = validated({
            outputs: migrateStyles(), candles: window.Composer.config.display?.candles !== false,
            markers: window.Composer.config.display?.markers !== false,
            ema: window.Composer.config.display?.ema50 !== false,
        });
    saveStatus=el('span','',document.body);saveStatus.id='chart-save-status';saveStatus.hidden=true;Object.assign(saveStatus.style,{position:'fixed',bottom:'28px',right:'12px',zIndex:60,pointerEvents:'none'});
    saveStatus.setAttribute('role','status');saveStatus.style.fontSize='11px';
    let browserStorage=null;try{browserStorage=window.localStorage;}catch{}
    accountStorage=await new AccountPreferenceStorage(browserStorage,window.AppSession.username).load();
    try{sessionVisibility=new SessionVisibility(window.sessionStorage,window.AppSession.username);}catch{}
    const workspace=accountStorage.workspace();
    sessionVisibility.removed=new Set(workspace?.removedFeatures||[]);
    if(Array.isArray(workspace?.hiddenFeatures))sessionVisibility.hidden=new Set(workspace.hiddenFeatures);
    if(typeof workspace?.hudVisible==='boolean')sessionVisibility.hud=workspace.hudVisible;
    preferences=new ChartPreferences(accountStorage,window.AppSession.username,saved);
    if(accountStorage.loadError)persistenceStatus('Saved settings could not be loaded — reopen the chart to retry.');
    restoreChart();window.DataCache.subscribe(restoreChart);
    apply();
    const gear = el("button", "", document.getElementById("toolbar"));
    const accountButton = el("button", window.AppSession.username, document.getElementById("toolbar"));
    accountButton.id = "account-button";
    gear.before(accountButton);
    accountButton.onclick = () => { section = "general"; item = "Account"; gear.click(); };
    gear.id = "settings-button"; gear.title = "Settings";
    gear.setAttribute("aria-label", "Open settings");
    gear.innerHTML = '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M9.5 3h5l.6 2.4 2 1.2 2.4-.7 2.5 4.2-1.8 1.8v2.3l1.8 1.7-2.5 4.2-2.4-.7-2 1.2-.6 2.4h-5l-.6-2.4-2-1.2-2.4.7L2 15.9l1.8-1.7v-2.3L2 10.1l2.5-4.2 2.4.7 2-1.2Z"/><circle cx="12" cy="13" r="3"/></svg>';
    dialog = el("dialog", "", document.body); dialog.id = "settings-dialog";
    dialog.setAttribute("aria-labelledby", "settings-title");
    const header = el("header", "", dialog);
    el("h2", "Settings", header).id = "settings-title";
    const close = el("button", "×", header); close.setAttribute("aria-label", "Close settings"); close.onclick = () => dialog.close();
    tabs = el("nav", "", dialog, "settings-tabs"); tabs.setAttribute("role", "tablist"); tabs.setAttribute("aria-label", "Settings sections");
    for (const key of Object.keys(sections)) {
        const tab = el("button", titles[key], tabs); tab.dataset.section = key; tab.id = `settings-tab-${key}`;
        tab.setAttribute("role", "tab"); tab.setAttribute("aria-controls", "settings-body");
        tab.onclick = () => {
            section = key; item = sections[key][0]; render();
            if (key === "coins" && admin.isAdmin() && !registry) void loadRegistry();
        };
    }
    tabs.onkeydown = event => {
        const keys = ["ArrowLeft", "ArrowRight", "Home", "End"];
        if (!keys.includes(event.key)) return;
        event.preventDefault();
        const buttons = [...tabs.children].filter(button => !button.hidden), current = buttons.indexOf(document.activeElement);
        const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
            : (current + (event.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length;
        buttons[next].focus(); buttons[next].click();
    };
    const body = el("div", "", dialog, "settings-body"); body.id = "settings-body"; body.setAttribute("role", "tabpanel");
    sidebar = el("nav", "", body, "settings-sidebar"); sidebar.setAttribute("aria-label", "Settings categories");
    content = el("section", "", body, "settings-content"); content.setAttribute("aria-live", "polite");
    const footer = el("footer", "", dialog);
    const message = el("span", "", footer); message.setAttribute("role", "status");
    const cancel = el("button", "Cancel", footer); cancel.onclick = () => dialog.close();
    const scopeLabel=el('label','Save for ',footer),saveScope=el('select','',scopeLabel);saveScope.setAttribute('aria-label','Save settings for');
    for(const [value,text] of [['chart','This coin + timeframe'],['coin','This coin (all timeframes)'],['default','Default for all charts']]){const option=el('option',text,saveScope);option.value=value;}
    const applyButton=el('button','Apply',footer,'settings-apply');applyButton.title='Apply to this chart without saving';
    const save=el('button','Save these settings',footer,'settings-save');
    saveScope.title='Default for all charts applies across existing charts. Later explicit coin or chart saves can customize individual charts.';
    async function commitDraft(persist){
        const average=draft.outputs.volume_ma;
        if(average.source==='chart'&&(!Number.isInteger(average.period)||average.period<1||average.period>500)){message.textContent='Volume average period must be a whole number from 1 to 500.';return;}
        if (!(draft.rsiLevels.lower>=0 && draft.rsiLevels.upper<=100 && draft.rsiLevels.lower<draft.rsiLevels.upper)) {
            message.textContent='RSI levels must be between 0 and 100, with lower below upper.';return;
        }
        const next=validated(draft);
        if(section==='hud')sessionVisibility.setHud(next.hud.visible);
        // Applying this display page is an explicit request to show its lines,
        // including when an earlier eye/close action hid the whole group.
        if(section==='features'&&item===SESSION_FEATURE&&Object.values(next.sessionBreaks.sessions).some(state=>state.visible))sessionVisibility.change(SESSION_FEATURE,'show');
        for(const [name,feature] of Object.entries(FEATURE_STYLES))if(feature.outputs.some(([key])=>next.outputs[key]?.visible))sessionVisibility.removed.delete(name);
        autoSave(accountStorage.setVisibility(sessionVisibility));
        const {symbol,timeframe}=window.DataCache;
        if(persist)try{save.disabled=true;message.textContent='Saving settings…';await preferences.write(symbol,timeframe,next,saveScope.value);saveFailed=false;persistenceStatus('Settings saved');}
        catch{message.textContent='Could not save account settings. Please retry.';return;}
        finally{save.disabled=false;}
        if(symbol!==window.DataCache.symbol||timeframe!==window.DataCache.timeframe)return;
        saved=next;apply();window.dispatchEvent(new Event('chart-settings-change'));dialog.close();
    }
    applyButton.onclick=()=>commitDraft(false);save.onclick=()=>commitDraft(true);
    const inherit=el('button','Remove saved settings',footer);inherit.title='Remove the selected saved scope and load inherited settings';
    inherit.onclick=async()=>{
        try{await preferences.remove(window.DataCache.symbol,window.DataCache.timeframe,saveScope.value);}
        catch{message.textContent='Could not remove account settings. Please retry.';return;}
        scope='';restoreChart();window.dispatchEvent(new Event('chart-settings-change'));
    };
    gear.onclick = () => {
        draft = sessionVisibility.applyRemoved(saved);if(typeof sessionVisibility.hud==='boolean')draft.hud.visible=sessionVisibility.hud; selectedCoins.clear(); saveScope.value=preferences.resolve(window.DataCache.symbol,window.DataCache.timeframe).scope; message.textContent = `${window.DataCache.symbol} · ${window.DataCache.timeframe} · Loaded: ${preferences.resolve(window.DataCache.symbol,window.DataCache.timeframe).scope} settings`; render(); dialog.showModal();
        tabs.querySelector('[aria-selected="true"]').focus();
        if (section === "coins" && admin.isAdmin()) void loadRegistry();
        void admin.load().then(() => {
            if (dialog.open && (section === "coins" || section === "timeframes" || item === "Account")) render();
        }).catch(() => {});
    };
    window.addEventListener('open-feature-settings', event=>{
        if(!FEATURE_STYLES[event.detail]&&event.detail!==SESSION_FEATURE)return;
        section='features';item=event.detail;featureTab=item==='Volume'?'Display':'Style';gear.click();
    });
    window.addEventListener('feature-legend-action',event=>changeDisplayedFeature(event.detail.feature,event.detail.action));
    window.addEventListener('feature-visibility-change',event=>{
        const feature=FEATURE_STYLES[event.detail.feature];if(!feature)return;
        sessionVisibility.change(event.detail.feature,event.detail.visible===true?'show':'hide');
        autoSave(accountStorage.setVisibility(sessionVisibility));
        if(event.detail.visible===true){for(const [key] of feature.outputs)saved.outputs[key].visible=true;delete saved.hiddenFeatures[event.detail.feature];}
        apply();window.dispatchEvent(new Event('chart-settings-change'));
        persistChart();
    });
    window.addEventListener("hud-size-change", event => {
        saved.hud = normalizeHud({...saved.hud,size:event.detail});
        apply();
        persistChart();
    });
    window.addEventListener("hud-visibility-change", event => {
        sessionVisibility.setHud(event.detail===true);
        autoSave(accountStorage.setVisibility(sessionVisibility));
        apply(); window.dispatchEvent(new Event("chart-settings-change"));
    });
    window.addEventListener("open-hud-settings", () => {section="hud";item="Comparison";gear.click();});
    dialog.addEventListener("close", () => gear.focus());
}
