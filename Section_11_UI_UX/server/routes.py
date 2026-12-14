"""HTTP dispatch for /api/* endpoints."""
from __future__ import annotations
import json
import sqlite3
import time
from urllib.parse import urlparse, parse_qs

from Section_1_Global_Core.memory_storage.Storage import db
from Section_1_Global_Core import data_policy

from . import chart_staging, queries, hud, drawing_routes, volume_profile, liquidity, price_change, local_workspaces, chart_preference_routes, desktop_native
from . import live_candle, admin_routes, alert_routes, mobile_routes, event_routes
from .settings_catalog import read_coin_catalog

HERE = None
UI_CONFIG = None


def clean(v):
    if v is None:
        return None
    return v.split("?", 1)[0]


def _int(qs, name, default=None):
    v = qs.get(name, [None])[0]
    if v is None:
        return default
    try:
        return int(v)
    except ValueError:
        return default


def _fvg_frame(symbol,interval,version=None,**options):
    try:return db.read_fvg_frame(symbol,interval,version,**options)
    except (sqlite3.Error,OSError):
        # An optional source must not prevent the main candles from loading.
        # Retain any known coverage and retry in the next existing chart poll.
        return {'unchanged':True,'status':'stored FVG source unavailable'}


def _sr_frame(symbol,interval):
    try:
        active=data_policy.enabled(symbol,interval)
        frame=db.read_sr_snapshot(symbol,interval)
        if frame is None:return None if active else dict(status='inactive',active=False,current=False,zones={})
        return {**{k:v for k,v in frame.items() if k!='ob_zones'},'active':active,'zones':{k:z for k,z in frame['zones'].items() if z.get('institutional')}}
    except (sqlite3.Error,OSError):return None


def handle_get(path, raw_qs, server):
    if server is not None:
        code,value=desktop_native.handle_get(path,server)
        if code is not None:return code,value
    status,payload=chart_preference_routes.handle_get(path,raw_qs,server)
    if status is not None:return status,payload
    if path == '/api/range_volume_profile':
        from . import range_profile
        try:
            args=parse_qs(raw_qs)
            symbol=drawing_routes.symbol(args.get('symbol',[''])[0])
            return 200,range_profile.snapshot(symbol,args.get('interval',[''])[0],int(args.get('start',[''])[0]),int(args.get('end',[''])[0]),int(args.get('bins',['48'])[0]),float(args.get('value_area',['70'])[0]))
        except (ValueError,TypeError) as error:return 400,{'error':str(error)}
    status,payload=event_routes.handle_get(path,raw_qs)
    if status is not None:return status,payload
    status, payload = drawing_routes.handle_get(path, raw_qs, server)
    if status is not None:
        return status, payload
    status, payload = hud.handle_get(path, raw_qs)
    if status is not None:
        return status, payload
    status,payload=mobile_routes.handle_get(path,server)
    if status is not None:return status,payload
    status, payload = alert_routes.handle_get(path, raw_qs, server)
    if status is not None:
        return status, payload
    status, payload = admin_routes.handle_get(path, server)
    if status is not None:
        return status, payload
    qs = parse_qs(raw_qs)
    for k in list(qs.keys()):
        qs[k] = [clean(x) for x in qs[k]]

    if path == "/api/chart_price":
        symbol = qs.get("symbol", [""])[0]
        interval = qs.get("interval", [""])[0]
        if not symbol or interval not in data_policy.INTERVALS:
            return 400, {"error": "Valid symbol and interval required"}
        if server is not None and data_policy.enabled(symbol,interval):
            from Section_1_Global_Core import view_priority
            try:view_priority.touch(admin_routes.user(server)['username'],symbol,interval)
            except OSError:pass # A scheduling hint cannot make chart reads fail.
        with data_policy.snapshot_guard():
            epochs = data_policy.read()['epochs']
            epoch = f"{epochs.get(f'symbol:{symbol}', 0)}:{epochs.get(f'interval:{interval}', 0)}"
            return 200, {"symbol": symbol, "interval": interval, "storage_epoch": epoch,
                         "bars": db.read_chart_prices(symbol, interval, 240)}

    if path in ("/api/bars", "/api/chart_overlays", "/api/chart_analysis"):
        started=time.monotonic()
        overlays_only=path=="/api/chart_overlays"
        analysis_only=path=="/api/chart_analysis"
        defer_overlays=analysis_only or (qs.get("defer_overlays",["0"])[0]=="1" and not overlays_only)
        symbol = qs.get("symbol", [None])[0]
        interval = qs.get("interval", [None])[0]
        try:
            limit = int(qs.get("limit", ["1000"])[0])
            before = int(qs["before"][0]) if "before" in qs else None
            after = int(qs["after"][0]) if "after" in qs else None
            if after is not None and (after<0 or before is not None):raise ValueError("Invalid forward cursor")
            analysis_reference=int(qs['analysis_reference'][0]) if 'analysis_reference' in qs else None
            if analysis_reference is not None and analysis_reference<0:raise ValueError('Invalid reference')
            fee_bps=float(qs.get('fee_bps',['4'])[0]);slippage_bps=float(qs.get('slippage_bps',['2'])[0])
            if not 0<=fee_bps<=100 or not 0<=slippage_bps<=100:raise ValueError('Invalid costs')
        except ValueError:
            return 400, {"error": "limit/before must be integers; per-side costs must be 0–100 bps"}
        if not symbol or not interval or not 1 <= limit <= 1000:
            return 400, {"error": "symbol, interval and limit between 1 and 1000 required"}
        if overlays_only and (before is not None or after is not None):return 400,{'error':'Overlay endpoint serves the current chart only'}
        ob_frames=qs.get('ob_frames',[''])[0].split(',') if qs.get('ob_frames',[''])[0] else []
        if any(tf not in ('1h','4h') for tf in ob_frames) or len(ob_frames)>2:return 400,{'error':'Unsupported order-block source frames'}
        if ob_frames and interval not in data_policy.INTERVALS:return 400,{'error':'Unsupported target timeframe'}
        ob_frames=[tf for tf in dict.fromkeys(ob_frames) if data_policy.INTERVALS.index(tf)>=data_policy.INTERVALS.index(interval)]
        frames=qs.get('fvg_frames',[''])[0].split(',') if qs.get('fvg_frames',[''])[0] else []
        if any(tf not in ('4h','1d','1w') for tf in frames) or len(frames)>3:return 400,{'error':'Unsupported FVG source frames'}
        if frames:
            if interval not in data_policy.INTERVALS:return 400,{'error':'Unsupported target timeframe'}
            frames=[tf for tf in frames if data_policy.INTERVALS.index(tf)>data_policy.INTERVALS.index(interval)]
        sr_frames=qs.get('sr_frames',[''])[0].split(',') if qs.get('sr_frames',[''])[0] else []
        if any(tf not in data_policy.INTERVALS for tf in sr_frames) or len(sr_frames)>14:return 400,{'error':'Unsupported institutional source frames'}
        if sr_frames:
            if interval not in data_policy.INTERVALS:return 400,{'error':'Unsupported target timeframe'}
            sr_frames=[tf for tf in dict.fromkeys(sr_frames) if data_policy.INTERVALS.index(tf)>data_policy.INTERVALS.index(interval)]
        try:known=json.loads(qs.get('fvg_versions',['{}'])[0])
        except ValueError:return 400,{'error':'Invalid FVG versions'}
        if not isinstance(known,dict):return 400,{'error':'Invalid FVG versions'}
        with data_policy.snapshot_guard():
            epochs = data_policy.read()['epochs']
            ema_mode='background' if qs.get('defer_emas',['0'])[0]=='1' else True
            identity=(symbol,interval,limit,before,after,fee_bps,slippage_bps,analysis_reference,tuple(sorted(epochs.items())))
            staged=chart_staging.take(qs.get('analysis_token',[''])[0],identity) if analysis_only else None
            if staged is not None:
                stored=db.analyse_state_page(symbol,interval,staged['bars'],limit,fee_bps=fee_bps,slippage_bps=slippage_bps,analysis_reference=analysis_reference,next_before=staged['next_before'],history_pending=staged['history_pending'])
            elif overlays_only:
                stored={'bars':db.read_chart_prices(symbol,interval,1)}
            elif after is not None:
                stored=db.read_state_page_after(symbol,interval,limit,after=after,fee_bps=fee_bps,slippage_bps=slippage_bps,resolve_emas=ema_mode)
            else:
                stored=db.read_state_page(symbol,interval,limit,before=before,fee_bps=fee_bps,slippage_bps=slippage_bps,analysis_reference=analysis_reference,resolve_emas=ema_mode,include_analysis=analysis_only or qs.get('defer_analysis',['0'])[0]!='1',stage_analysis=not analysis_only and qs.get('defer_analysis',['0'])[0]=='1')
            token=chart_staging.stage(identity,stored)
            if token:stored['analysis_token']=token
            packet={"symbol":symbol,"interval":interval,
                    "storage_epoch":f"{epochs.get(f'symbol:{symbol}',0)}:{epochs.get(f'interval:{interval}',0)}",**stored}
            core_ms=(time.monotonic()-started)*1000
            active = data_policy.enabled(symbol, interval)
            if ob_frames and not defer_overlays:
                end=packet['bars'][-1]['client']['close_time']+1 if packet['bars'] else None
                packet['ob_frames']={}
                for tf in ob_frames:
                    try:packet['ob_frames'][tf]=db.read_ob_frame(symbol,tf,before=end)
                    except (sqlite3.Error,OSError,ValueError,KeyError,TypeError):packet['ob_frames'][tf]={'status':'stored order-block source unavailable','bars':[],'snapshot':None}

            if before is None and after is None and not overlays_only and not analysis_only:
                packet['feature_progress']=db.read_feature_progress(symbol,interval,packet['bars'][-1]['open_time'] if packet['bars'] else None,history_pending=packet.get('history_pending',False))
                packet['feature_progress']['active']=active
            if before is None and after is None and not defer_overlays and qs.get('sr_zones',['0'])[0]=='1':
                packet['sr_snapshot']=db.read_sr_snapshot(symbol,interval)
            if before is None and after is None and not defer_overlays and sr_frames:
                packet['sr_frames']={tf:_sr_frame(symbol,tf) for tf in sr_frames}
            if before is None and after is None and not defer_overlays and frames:
                packet['fvg_frames']={tf:_fvg_frame(symbol,tf,known.get(tf)) for tf in frames}
            if before is None and after is None and not defer_overlays and qs.get('fvg_current',['0'])[0]=='1':
                packet.setdefault('fvg_frames',{})['current']=_fvg_frame(symbol,interval,known.get('current'),include_bars=False)
            if before is None and after is None and not defer_overlays and qs.get('liquidity',['0'])[0]=='1':
                packet['liquidity']=liquidity.snapshot(symbol)
            if before is None and after is None and not defer_overlays and qs.get('volume_profile',['0'])[0]=='1':
                packet['volume_profile']=volume_profile.snapshot(symbol,interval,packet['bars'][-1] if packet['bars'] else None,packet['storage_epoch'])
        if qs.get("compact", ["0"])[0] == "1":
            for bar in packet["bars"]:
                if bar.get("adcn") is not None:bar["adcn"].pop("analysis_snapshot",None)
                if bar["features"] is not None:
                    bar["features"] = {key: value for key, value in bar["features"].items() if value is not None}
        if before is None and after is None and not overlays_only and not analysis_only and qs.get("live", ["0"])[0] == "1":
            packet["live"] = live_candle.get_snapshot(symbol, interval) if active else {
                "bar": None, "status": "inactive", "as_of": None, "error": None}
        if analysis_only:
            for bar in packet['bars']:
                for key in list(bar):
                    if key not in ('symbol','interval','open_time','time','client','momentum','confidence','opportunity','signal_context'):del bar[key]
        packet['timings']={'core_ms':round(core_ms,1),'total_ms':round((time.monotonic()-started)*1000,1)}
        return 200, packet

    # ---- complete chart window ----
    # One browser request returns every range-bound dataset required
    # to render the same chart window.
    if path == "/api/chart_window":
        symbol = qs.get("symbol", [None])[0]
        interval = qs.get("interval", [None])[0]
        start = _int(qs, "start")
        end = _int(qs, "end")

        if not symbol or not interval or start is None or end is None:
            return 400, {
                "error": "symbol, interval, start, end required"
            }

        # One Central Core read produces the complete canonical state
        # for this chart window. Klines own the timeline; features and
        # ADCN are already aligned by (symbol, interval, open_time).
        state = db.read_state_range(symbol, interval, start, end)

        klines = []
        features = []
        flags_history = []

        for bar in state:
            client = bar["client"]

            klines.append({
                "time": int(bar["open_time"]) // 1000,
                "open": client["open"],
                "high": client["high"],
                "low": client["low"],
                "close": client["close"],
                "volume": client["volume"],
            })

            feature = bar["features"]
            if feature is not None:
                features.append({
                    "time": int(bar["open_time"]) // 1000,
                    "ema50": feature.get("ema50"),
                    "ema200": feature.get("ema200"),
                })

            adcn = bar["adcn"]
            if (
                adcn is not None
                and adcn.get("signal_type") in ("BUY", "SELL")
            ):
                flags_history.append({
                    "symbol": bar["symbol"],
                    "tf": bar["interval"],
                    "bar_time": int(bar["open_time"]),
                    "signal_type": adcn["signal_type"],
                    "final_score": float(adcn.get("final_score") or 0.0),
                })

        return 200, {
            "symbol": symbol,
            "interval": interval,
            "start": start,
            "end": end,
            "klines": klines,
            "features": features,
            "flags_history": flags_history,
        }

    if path == "/api/flags_current":
        symbol = qs.get("symbol", [None])[0]
        interval = qs.get("interval", [None])[0]
        if not symbol or not interval:
            return 400, {"error": "symbol and interval required"}
        return 200, queries.get_flags_current(symbol, interval)

    if path == "/api/price_change":
        period = qs.get("period", ["24h"])[0]
        if period not in price_change.PERIODS:
            return 400, {"error": "Choose 1h, 4h, 24h, or 7d."}
        return 200, price_change.snapshot(queries.get_symbols(), period)

    # ---- symbols ----
    if path == "/api/symbols":
        return 200, {"symbols": queries.get_symbols()}

    if path == "/api/settings/coins":
        identity = admin_routes.user(server)
        if identity["role"] != "admin":
            return (401 if identity["role"] == "guest" else 403), {"error": "Administrator access required"}
        try:
            return 200, read_coin_catalog()
        except (OSError, ValueError, KeyError, TypeError):
            return 503, {"error": "Coin registry is unavailable"}

    if path == "/api/symbol_meta":
        symbol = qs.get("symbol", [None])[0]
        if not symbol:
            return 400, {"error": "symbol required"}
        # Compatibility endpoint; price formatting now comes from stored
        # bars/config in the UI. Never contact an exchange for chart metadata.
        precision = read_ui_config().get("price_precision", {}).get(symbol, 2)
        return 200, {"precision": precision, "tickSize": 10 ** -precision}

    # ---- live candle ----
    if path == "/api/chart_live":
        symbol = qs.get('symbol', [''])[0]
        interval = qs.get('interval', [''])[0]
        if not symbol or interval not in data_policy.INTERVALS:
            return 400, {'error': 'symbol and supported interval required'}
        # No chart history, indicator reconstruction or schema writes here.
        active = data_policy.enabled(symbol, interval)
        live = live_candle.get_snapshot(symbol, interval) if active else {
            'bar': None, 'status': 'inactive', 'as_of': None, 'error': None}
        return 200, {'symbol': symbol, 'interval': interval, 'live': live}

    if path == "/api/live_candle":
        symbol = qs.get("symbol", [None])[0]
        interval = qs.get("interval", [None])[0]
        if not symbol or not interval:
            return 400, {"error": "symbol and interval required"}
        return 410, {"error": "Use /api/bars?live=1 for combined stored and provisional bars"}

    # ---- ui config ----
    if path == "/api/ui_config":
        return 200, read_ui_config()

    return None, None


def handle_post(path, body, server):
    code,value=desktop_native.handle_post(path,body,server)
    if code is not None:return code,value
    status,payload=chart_preference_routes.handle_post(path,body,server)
    if status is not None:return status,payload
    status,payload=local_workspaces.handle_post(path,body,server)
    if status is not None:return status,payload
    status, payload = drawing_routes.handle_post(path, body, server)
    if status is not None:
        return status, payload
    status,payload=mobile_routes.handle_post(path,body,server)
    if status is not None:return status,payload
    status, payload = alert_routes.handle_post(path, body, server)
    if status is not None:
        return status, payload
    status, payload = admin_routes.handle_post(path, body, server)
    if status is not None:
        return status, payload
    if path == "/api/ui_config":
        try:
            payload = json.loads(body)
        except Exception as e:
            return 400, {"error": str(e)}
        write_ui_config(payload)
        return 200, {"ok": True}
    return None, None


def read_ui_config():
    global UI_CONFIG
    if UI_CONFIG is None or not UI_CONFIG.exists():
        return {"timeframes": {"all": [], "favorites": []}}
    with open(UI_CONFIG, "r", encoding="utf-8") as f:
        return json.load(f)


def write_ui_config(payload):
    existing = read_ui_config()
    existing["timeframes"] = payload.get("timeframes", existing.get("timeframes", {}))
    tmp = UI_CONFIG.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2)
    tmp.replace(UI_CONFIG)
