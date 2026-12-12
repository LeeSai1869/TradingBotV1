"""Chart switches reset scale, use newest stored dates, and keep chrome clean."""
from pathlib import Path
import sys
import asyncio
from playwright.async_api import async_playwright
from browser_smoke import run,sign_in,settle,db


async def exercise(base,library):
    end=1781654400000;step=14400000
    rows=[dict(symbol='BTCUSDT',interval='4h',open_time=end-(1200-i)*step,
        close_time=end-(1199-i)*step-1,open=100+i*.02,high=103+i*.02,
        low=99+i*.02,close=101+i*.02,volume=20) for i in range(1200)]
    db.write_klines(rows)
    db.write_features([dict(symbol=r['symbol'],interval=r['interval'],open_time=r['open_time'],ema50=777.25) for r in rows])
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1500,'height':1000});errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        await page.route('https://unpkg.com/**',lambda route:route.fulfill(path=str(library),content_type='application/javascript'))
        await page.goto(base);await sign_in(page,'user')
        await page.wait_for_function('Composer?.mounted && !DataCache.loading && DataCache.bars.length>0');await settle(page)
        assert await page.locator('#btc-strategy-controls').count()==0
        assert await page.locator('#toolbar #chart-save-status,#toolbar #alerts-status').count()==0
        await page.evaluate("Canvas.chart.priceScale('right').applyOptions({autoScale:false});Canvas.chart.timeScale().applyOptions({barSpacing:48})")
        # Deliberately stall optional overlays. Stored candles/EMA must still render.
        gate=asyncio.Event();requested=asyncio.Event();analysis_requested=asyncio.Event()
        async def delay_overlay(route):
            requested.set();await gate.wait();await route.continue_()
        await page.route('**/api/chart_overlays?**',delay_overlay)
        async def delay_analysis(route):
            analysis_requested.set();await gate.wait();await route.continue_()
        await page.route('**/api/chart_analysis?**',delay_analysis)
        await page.evaluate("""() => {
            const original=DataCache._fetchPage;
            DataCache._fetchPage=function(...args){Composer.config.featureStyles.bull_fvg_zones={visible:true};return original.apply(this,args);};
        }""")
        await page.select_option('#interval','4h')
        await page.wait_for_function("!DataCache.loading && DataCache.timeframe==='4h' && DataCache.bars.length>0");await settle(page)
        assert await page.evaluate("Canvas.chart.priceScale('right').options().autoScale") is True
        assert await page.evaluate('Canvas.chart.timeScale().options().barSpacing')<15
        assert await page.evaluate('DataCache.latestBar.open_time')==rows[-1]['open_time']
        assert await page.evaluate('Canvas.chart.timeScale().getVisibleRange().to')==rows[-1]['open_time']//1000
        await asyncio.wait_for(requested.wait(),5)
        await asyncio.wait_for(analysis_requested.wait(),5)
        assert not gate.is_set()
        assert await page.evaluate('DataCache.latestBar.features.ema50') is not None
        gate.set()
        await page.wait_for_function('DataCache.fvgFrames.current != null')
        await page.wait_for_function("'momentum' in DataCache.latestBar")
        # Newly appended bars must be followed, never pinned to a previous date.
        db.write_klines([dict(rows[-1],open_time=end,close_time=end+step-1)])
        await page.evaluate('DataCache.refreshStored()');await settle(page)
        assert await page.evaluate('DataCache.latestBar.open_time')==end
        assert await page.evaluate('Canvas.chart.timeScale().getVisibleRange().to')==end//1000
        assert not errors,errors
        await browser.close()
        print('PASS stored chart renders while optional overlays are stalled; scale resets on timeframe switch, newest stored date advances, BTC research and persistent status chrome absent',flush=True)


if __name__=='__main__':run(Path(sys.argv[1]).resolve(),exercise)
