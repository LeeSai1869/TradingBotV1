// ============================================================
// COMPOSER — registers every visual, panel, and control.
// Adding a feature = one import + one list entry.
// ============================================================

import * as pivotResearch from '../overlays/pivot_research/index.js';
import * as sessionBreaks from '../overlays/session_breaks/index.js';
import * as candles from "../overlays/candles/index.js";
import * as volumeProfile from "../overlays/volume_profile/index.js";
import * as opportunity from '../overlays/opportunity/index.js';
import * as chartLiquidity from '../overlays/chart_liquidity/index.js';
import * as liquidity from "../overlays/liquidity/index.js";
import * as zones from "../overlays/zones/index.js";
import * as structureTags from "../overlays/structure_tags/index.js";
import * as markers from "../overlays/markers/index.js";
import * as indicators from "../overlays/indicators/index.js";
import * as candleDetails from "../panels/candle_details/index.js";
import * as ema50 from "../overlays/ema50/index.js";

import * as dateNavigationControl from '../controls/date_navigation/index.js';

import * as drawingsControl from "../controls/drawings/index.js";

import * as symbolControl from "../controls/symbol/index.js";
import * as timeframeControl from "../controls/timeframe/index.js";
import * as reloadControl from "../controls/reload/index.js";
import * as autoscaleControl from "../controls/autoscale/index.js";
import * as latestControl from "../controls/latest/index.js";
import * as alertsControl from "../controls/alerts/index.js";
import * as workspaceControl from "../controls/workspace/index.js";
import * as settingsControl from "../controls/settings/index.js";

const VISUALS = [candles, sessionBreaks, pivotResearch, markers, structureTags, ema50, indicators, zones, volumeProfile, chartLiquidity, liquidity, opportunity, candleDetails];
const PANELS = [];

const Composer = {
    mounted: false,
    config: { display: {}, stored_refresh_ms: 5000, price_precision: {} },

    visuals: VISUALS,
    panels: PANELS,

    controls: {
        date_navigation: dateNavigationControl,
        symbol: symbolControl,
        timeframe: timeframeControl,
        reload: reloadControl,
        autoscale: autoscaleControl,
        latest: latestControl,
        settings: settingsControl,
        alerts: alertsControl,
        workspace: workspaceControl,
        drawings: drawingsControl,
    },

    async mountAll(chart) {
        if (this.mounted) return;
        const response = await fetch("/api/ui_config", { cache: "no-store" });
        if (response.ok) this.config = { ...this.config, ...await response.json() };

        for (const v of this.visuals) {
            try {
                if (v.mount) await v.mount(chart);
            } catch (e) {
                console.error(
                    `[composer] ${v.name} mount failed:`,
                    e
                );
            }
        }

        for (const p of this.panels) {
            try {
                if (p.mount) await p.mount(chart);
            } catch (e) {
                console.error(
                    `[composer] ${p.name} mount failed:`,
                    e
                );
            }
        }

        for (const c of Object.values(this.controls)) {
            try {
                if (c.mount) await c.mount(chart);
            } catch (e) {
                console.error(
                    "[composer] control mount failed:",
                    e
                );
            }
        }

        this.mounted = true;
    },

    updateLive(chart, data) {
        for (const v of this.visuals) {
            if (v.updateLive && this.config.display?.[v.name] !== false) {
                v.updateLive(chart, data.formingBar);
            }
        }
        this._seriesKey=`${data.symbol}:${data.timeframe}:${data._barsVersion}:${data._liveVersion||0}`;
    },

    updateLiquidity(chart, data) {
        liquidity.update(chart, {...data, bars: data.renderBars});
    },

    updateAll(chart, data, op = "reload", options = {}) {
        const timings=[],started=performance.now();
        const scope=`${data.symbol}:${data.timeframe}`;
        if(this._chartScope!==scope){
            // Lightweight Charts shares a time axis across every series, even
            // invisible ones. Clear the previous market before the preview:
            // skipping EMA updates must not retain its old timeframe's times.
            for(const visual of this.visuals)visual.clear?.(chart);
            this._chartScope=scope;this._seriesKey=null;
        }
        const key=`${data.symbol}:${data.timeframe}:${data._barsVersion}:${data._liveVersion||0}`;
        const unchanged=op==='stored-refresh'&&!options.resetViewport&&Number.isFinite(data._barsVersion)&&this._seriesKey===key;
        for (const v of this.visuals) {
            if (op === "prices" && !["candles", "indicators", "candle_details"].includes(v.name)) continue;
            const before=performance.now();
            try {
                if (v.update && !(unchanged&&['candles','ema50','indicators','markers'].includes(v.name))) {
                    v.update(chart, data, { ...options, op, visible: this.config.display?.[v.name] !== false });
                }
            } catch (e) {
                console.error(
                    `[composer] ${v.name} update failed:`,
                    e
                );
                if(['candles','ema50','indicators'].includes(v.name))throw e;
            } finally {timings.push({visual:v.name,ms:Math.round((performance.now()-before)*100)/100});}
        }

        for (const p of this.panels) {
            const before=performance.now();
            try {
                if (p.update) {
                    p.update(chart, data);
                }
            } catch (e) {
                console.error(
                    `[composer] ${p.name} update failed:`,
                    e
                );
            } finally {timings.push({visual:p.name,ms:Math.round((performance.now()-before)*100)/100});}
        }
        this._seriesKey=key;
        const records=window.ChartRenderTimings??=[];
        records.push({op,bars:data.bars?.length??0,ms:Math.round((performance.now()-started)*100)/100,visuals:timings});
        if(records.length>10)records.shift();
    },
};

window.Composer = Composer;
