// VISUAL: price candles from the unified stored-bar stream.

export const name = "candles";

let series = null;
let currentPriceLine = null;
let currentPriceRay = null;
let latestPlottedTime = null;
let plottedPoints = [];

const samePoint = (a,b) => a?.time===b?.time &&
    ["open","high","low","close"].every(key=>a?.[key]===b?.[key]);

function syncPoints(points, reset) {
    // Feature repairs change row metadata, not OHLC. Keep the native candle
    // series intact; rebuilding it also rebuilds its time-axis/autoscale state.
    const tail = plottedPoints.length - 1;
    const incremental = !reset && tail >= 0 && points.length >= plottedPoints.length &&
        plottedPoints.every((point,index)=>index===tail || samePoint(point,points[index])) &&
        points[tail]?.time===plottedPoints[tail].time;
    if (incremental) {
        if (!samePoint(plottedPoints[tail],points[tail])) series.update(points[tail]);
        for(let index=tail+1;index<points.length;index++) series.update(points[index]);
    } else if (reset || points.length!==plottedPoints.length ||
               !points.every((point,index)=>samePoint(point,plottedPoints[index]))) {
        series.setData(points);
    }
    plottedPoints=points;
}

// A native price line spans the entire pane. Draw the live-price ray ourselves
// so it begins at the newest candle, with a dotted reference in history.
class CurrentPriceRay {
    attached({ chart, series, requestUpdate }) {
        this.chart = chart;
        this.series = series;
        this.requestUpdate = requestUpdate;
    }

    detached() {
        this.chart = this.series = this.requestUpdate = null;
    }

    setBar(bar, stale) {
        this.bar = bar;
        this.stale = stale;
        this.requestUpdate?.();
    }

    paneViews() { return [this]; }
    renderer() { return this; }
    zOrder() { return "normal"; }

    draw(target) {
        if (!this.bar || !this.series?.options().visible) return;
        const y = this.series.priceToCoordinate(this.bar.client.close);
        const scale=this.chart.timeScale();
        const quoteX=scale.timeToCoordinate(this.bar.time);
        // A quote can lead committed candles. It still owns the current price,
        // but its timestamp need not exist on the stored chart's time axis.
        const x=quoteX??(latestPlottedTime!=null?scale.timeToCoordinate(latestPlottedTime):null);
        if (y === null || !Number.isFinite(y)) return;
        target.useMediaCoordinateSpace(({ context, mediaSize }) => {
            const visible = Number.isFinite(x) && x >= 0 && x <= mediaSize.width;
            context.save();
            context.strokeStyle = this.bar.client.close >= this.bar.client.open
                ? this.series.options().upColor : this.series.options().downColor;
            context.lineWidth = 1;
            context.setLineDash(visible && !this.stale ? [] : [2, 3]);
            context.beginPath();
            context.moveTo(visible ? x : 0, y);
            context.lineTo(mediaSize.width, y);
            context.stroke();
            context.restore();
        });
    }
}

let priceFormat = {
    type: "price",
    precision: 2,
    minMove: 0.01,
};

export function mount(chart) {
    latestPlottedTime=null;
    series = chart.addSeries(
        LightweightCharts.CandlestickSeries,
        {
            upColor: "#26a69a",
            downColor: "#ef5350",
            borderVisible: false,
            wickUpColor: "#26a69a",
            wickDownColor: "#ef5350",
            priceFormat,
            priceLineVisible: false,
            lastValueVisible: false,
        }
    );
    currentPriceRay = new CurrentPriceRay();
    series.attachPrimitive(currentPriceRay);
}

function _toPoints(bars) {
    return (bars || []).map(bar => ({
        ...bar.client,
        time: bar.time,
    }));
}

function updateCurrentPrice(bar, stale = false) {
    currentPriceRay.setBar(bar, stale);
    if (!bar) {
        if (currentPriceLine) series.removePriceLine(currentPriceLine);
        currentPriceLine = null;
        return;
    }
    const options = {
        price: bar.client.close,
        title:'',
        color: bar.client.close >= bar.client.open ? series.options().upColor : series.options().downColor,
        lineWidth: 1,
        lineStyle: LightweightCharts.LineStyle.Dotted,
        lineVisible: false,
        axisLabelVisible: true,
    };
    if (currentPriceLine) currentPriceLine.applyOptions(options);
    else currentPriceLine = series.createPriceLine(options);
}

// Full historical packet replacement.
// Used for initial load, symbol change, timeframe change and explicit reload.
export function update(chart, data, options = {}) {
    if (!series) return;

    series.applyOptions({ ...window.Composer?.config.candleStyle, visible: options.visible !== false });
    syncPoints(_toPoints(data.bars), options.resetViewport || options.op === "reload");
    latestPlottedTime=data.bars?.at(-1)?.time??null;
    updateCurrentPrice(data.liveQuote||data.bars?.findLast(bar=>!bar.provisional),
        !!data.liveQuote && data.liveStatus !== "live");

    // Only an explicit reload establishes autoscale. Prefetch preserves
    // the user's vertical scale; the "A" control can reset it manually.
    if (
        options.resetViewport &&
        chart &&
        chart.priceScale
    ) {
        chart
            .priceScale("right")
            .applyOptions({ autoScale: true });
    }
}

// A forming-price tick updates one point, without rebuilding history/EMA/markers.
export function updateLive(chart, bar) {
    if (!series || !bar) return;
    const point={ ...bar.client, time: bar.time };
    series.update(point);
    if(plottedPoints.at(-1)?.time===point.time) plottedPoints[plottedPoints.length-1]=point;
    else plottedPoints.push(point);
    latestPlottedTime=bar.time;
    currentPriceRay.requestUpdate?.();
}

export function setPriceFormat(fmt) {
    if (!series) return;

    priceFormat = fmt;
    series.applyOptions({ priceFormat });
}

export function getSeries() {
    return series;
}

export function updateQuote(chart,bar,stale){if(series)updateCurrentPrice(bar,stale);}

export function clear(){if(series){series.setData([]);plottedPoints=[];latestPlottedTime=null;updateCurrentPrice(null);}}
